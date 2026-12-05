"""Read-only journal backend, independent of curses."""
import datetime
import json
import unicodedata
from collections import Counter
from dataclasses import dataclass
from .Remote import stream
from .WarpJournal import effective_priority, message_text
from .JournalUnitTypes import display_sender

LEVELS = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")

def clean(value):
    # Never send journal control characters directly to the terminal.
    return "".join(c if c.isprintable() else " " for c in str(value))

@dataclass(frozen=True)
class Entry:
    stamp: str
    priority: int
    sender: str
    message: str

    @property
    def line(self):
        return f"{self.stamp:19}  {LEVELS[self.priority]:6}  {self.sender}: {self.message}"

def parse_entry(item):
    stamp = datetime.datetime.fromtimestamp(int(item["__REALTIME_TIMESTAMP"])/1e6).strftime("%Y-%m-%d %H:%M:%S")
    return Entry(stamp, effective_priority(item), clean(display_sender(item)),
                 clean(message_text(item.get("MESSAGE", "")).replace("\n", " ⏎ ")))

def read_journal(count=1000, first=False, priority=None, since='', until=''):
    cmd = ["journalctl", "--system", "--no-pager", "--output=json"]
    if since:
        cmd.append("--since=" + since)
    if until:
        cmd.append("--until=" + until)
    if priority is not None:
        cmd.append("--priority=" + priority)
    if count is not None:
        cmd.append("--lines=" + ("+" if first else "") + str(count))
    rows = []
    skipped = 0
    with stream(None, cmd, timeout=300 if count is None else 30) as (lines, state):
        for line in lines:
            try:
                rows.append(parse_entry(json.loads(line)))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                skipped += 1
    notice = state.get("stderr", "")
    if skipped:
        notice += f" | Skipped {skipped} invalid records"
    return rows, clean(notice)

def counts(rows):
    tally = Counter(row.priority for row in rows)
    return tuple(tally[p] for p in range(6))
