"""Read-only journal backend, independent of curses."""
import datetime
import json
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from .Remote import stream, run
from .WarpJournal import effective_priority, message_text
from .JournalUnitTypes import display_sender, manager_unit_label, unit_type, COMMON_TYPES

LEVELS = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")

BOOT_WIDTH = 7

def boot_labels(namespace="Default"):
    """Map actual journal boot IDs to journalctl's relative boot numbers."""
    cmd = ["journalctl", "--list-boots", "--no-pager", "--quiet"]
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    try:
        result = run(None, cmd, timeout=10)
        if result.returncode:
            return {}
        labels = {}
        for line in result.stdout.splitlines():
            match = re.match(r"^\s*(-?\d+)\s+([0-9a-fA-F]{32})\b", line)
            if match:
                labels[match.group(2).lower()] = "B" + match.group(1)
        return labels
    except (OSError, RuntimeError, ValueError, TimeoutError):
        return {}
    except Exception:
        return {}

def clean(value):
    # Never send journal control characters directly to the terminal.
    return "".join(c if c.isprintable() else " " for c in str(value))

@dataclass(frozen=True)
class Entry:
    stamp: str
    priority: int
    sender: str
    message: str
    unit: str = None
    cursor: str = None
    boot_label: str = "B?"

    @property
    def line(self):
        return f"{self.boot_label:<{BOOT_WIDTH}}{self.stamp:19}  {LEVELS[self.priority]:6}  {self.sender}: {self.message}"

def parse_entry(item, labels=None):
    stamp = datetime.datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"])/1e6).strftime("%Y-%m-%d %H:%M:%S")
    # Match the GUI's metadata-based unit selection; never guess from MESSAGE.
    unit = manager_unit_label(item) or item.get("_SYSTEMD_UNIT")
    if unit_type(unit) not in COMMON_TYPES or not re.fullmatch(r"[A-Za-z0-9_:@.\-]+", unit or "") or unit.startswith("-"):
        unit = None
    return Entry(stamp, effective_priority(item), clean(display_sender(item)),
                 clean(message_text(item.get("MESSAGE", "")).replace("\n", " ⏎ ")), unit, item.get("__CURSOR"),
                 (labels or {}).get(str(item.get("_BOOT_ID", "")).lower(), "B?"))

def read_journal(count=1000, first=False, priority=None, since='', until='', namespace='Default', units=(), boot='All'):
    cmd = ["journalctl", "--system", "--no-pager", "--output=json"]
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    if since:
        cmd.append("--since=" + since)
    if until:
        cmd.append("--until=" + until)
    if priority is not None:
        cmd.append("--priority=" + priority)
    cmd.extend("--unit=" + name for name in units)
    if boot != "All":
        cmd.append("--boot=" + boot)
    if count is not None:
        cmd.append("--lines=" + ("+" if first else "") + str(count))
    labels = boot_labels(namespace)
    rows = []
    skipped = 0
    with stream(None, cmd, timeout=300 if count is None else 30) as (lines, state):
        for line in lines:
            try:
                rows.append(parse_entry(json.loads(line), labels))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                skipped += 1
    notice = state.get("stderr", "")
    if skipped:
        notice += f" | Skipped {skipped} invalid records"
    return rows, clean(notice)

def counts(rows):
    tally = Counter(row.priority for row in rows)
    return tuple(tally[p] for p in range(6))

def read_context(cursor, namespace='Default', radius=100, user_mode=False, user_uid=None, boot='All'):
    """Bounded journal context around an exact entry, in chronological order."""
    cmd = ["journalctl", "--no-pager", "--all", "--output=json"]
    if not user_mode:
        cmd.append("--system")
    if user_mode and user_uid is not None:
        cmd.append("_UID=" + str(user_uid))
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    if boot != "All":
        cmd.append("--boot=" + boot)
    labels = boot_labels(namespace)
    def collect(reverse):
        # Reverse output takes an unsigned limit; forward output needs +N.
        limit = str(radius+1)
        args = cmd + ["--cursor=" + cursor, "--lines=" + (limit if reverse else "+" + limit)]
        if reverse:
            args.append("--reverse")
        entries = []
        with stream(None, args, timeout=20) as (lines, state):
            for line in lines:
                try:
                    entries.append(parse_entry(json.loads(line), labels))
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                    continue
        return entries
    before = collect(True)
    after = collect(False)
    # Cursor seeking can land on a nearby record after journal rotation.
    if not any(row.cursor == cursor for row in after + before):
        raise RuntimeError("Original entry no longer available in journal")
    combined = []
    seen = set()
    for row in list(reversed(before)) + after:
        if row.cursor and row.cursor in seen:
            continue
        if row.cursor:
            seen.add(row.cursor)
        combined.append(row)
    index = next(i for i, row in enumerate(combined) if row.cursor == cursor)
    return combined, index

def count_journal(priority=None, since='', until='', namespace='Default', units=(), boot='All'):
    """Count matching journal records without loading message payloads into RAM."""
    cmd = ["journalctl", "--system", "--no-pager", "--output=json",
           "--output-fields=__CURSOR", "--quiet"]
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    if since:
        cmd.append("--since=" + since)
    if until:
        cmd.append("--until=" + until)
    if priority is not None:
        cmd.append("--priority=" + priority)
    cmd.extend("--unit=" + name for name in units)
    if boot != "All":
        cmd.append("--boot=" + boot)
    with stream(None, cmd, timeout=120) as (lines, state):
        total = sum(1 for line in lines if line.startswith("{"))
    return total
