"""Read-only journal statistics adapted from System Loger stable-0.1.33 (GPL-3.0)."""
import datetime
import json
import re
from collections import Counter
from . import Remote, JournalTimeline
from .WarpJournal import effective_priority, message_text
from .JournalUnitTypes import display_sender

PERIODS = {"Last 10 minutes": "-10min", "Last hour": "-1h", "Last 24 hours": "-24h", "Last 7 days": "-7d", "Current boot": None, "All retained": None}
LEVELS = ("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE", "INFO", "DEBUG")

def format_occurrence(bounds):
    """Show a single timestamp or the first/last occurrence in viewer local time."""
    if not bounds:
        return "Time unavailable"
    first, last = (datetime.datetime.fromtimestamp(value / 1e6).strftime("%Y-%m-%d %H:%M:%S") for value in bounds)
    return first if first == last else f"First: {first} | Last: {last}"


def scan(connection, period, namespace, custom_since=None, user_mode=False, user_uid=None, units=(), boot='All'):
    cmd = ["journalctl", "--no-pager", "--all", "--output=json",
           "--output-fields=PRIORITY,MESSAGE,SYSLOG_IDENTIFIER,_SYSTEMD_UNIT,_SYSTEMD_USER_UNIT,_COMM,SYSLOG_PID,_PID,UNIT,OBJECT_SYSTEMD_UNIT,_TRANSPORT,_BOOT_ID"]
    if not user_mode:
        cmd.append("--system")
        cmd.extend("--unit=" + name for name in units)
    since = custom_since if custom_since is not None else PERIODS[period]
    if since:
        cmd.append("--since=" + since)
    if boot != "All":
        cmd.append("--boot=" + boot)
    elif period == "Current boot":
        cmd.append("--boot=0")
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    if user_mode and user_uid is not None:
        cmd.append("_UID=" + str(user_uid))
    counts = Counter()
    repeated = Counter()
    senders = Counter()
    occurrences = {}
    first_targets = {}
    events = Counter()
    graph_targets = {}
    canonical = {}
    first_stamp = last_stamp = None
    boots = {}
    skipped = 0
    with Remote.stream(connection, cmd, timeout=120) as (lines, state):
        for line in lines:
            try:
                item = json.loads(line)
                level = effective_priority(item)
                counts[level] += 1
                try:
                    stamp = int(item['__REALTIME_TIMESTAMP'])
                    seconds = stamp / 1e6
                    datetime.datetime.fromtimestamp(seconds)
                    first_stamp = seconds if first_stamp is None else min(first_stamp, seconds)
                    last_stamp = seconds if last_stamp is None else max(last_stamp, seconds)
                except (KeyError, ValueError, TypeError, OverflowError, OSError):
                    stamp = None
                # One estimated boot start per boot ID, using the earliest
                # monotonic record available in this scan.
                if stamp is not None:
                    try:
                        boot_id = item["_BOOT_ID"]
                        mono = int(item["__MONOTONIC_TIMESTAMP"])
                        if isinstance(boot_id, str) and boot_id and mono >= 0:
                            previous = boots.get(boot_id)
                            if previous is None or mono < previous[0]:
                                boots[boot_id] = (mono, (stamp - mono) / 1e6, stamp, item.get("__CURSOR"))
                    except (KeyError, ValueError, TypeError):
                        pass
                if stamp is not None and isinstance(item.get('__CURSOR'), str):
                    keys = [('priority', level)]
                    if level <= 4:
                        source = display_sender(item)
                        message = message_text(item.get('MESSAGE', ''))
                        keys.extend([('source', level, source), ('message', level, source, message)])
                    for target in keys:
                        previous = first_targets.get(target)
                        if previous is None or stamp < previous[0]:
                            first_targets[target] = (stamp, item['__CURSOR'])
                if level <= 4:
                    sender = display_sender(item)
                    msg = message_text(item.get("MESSAGE", ""))
                    key = (level, sender, msg)
                    key = canonical.setdefault(key, key)
                    repeated[key] += 1
                    senders[(level, sender)] += 1
                    if stamp is None:
                        continue
                    event_key = (int(seconds), key)
                    events[event_key] += 1
                    cursor = item.get("__CURSOR")
                    if isinstance(cursor, str) and cursor:
                        group_key = (event_key[0], 3 if level <= 3 else 4)
                        previous = graph_targets.get(group_key)
                        if previous is None or stamp < previous[0]:
                            graph_targets[group_key] = (stamp, cursor)
                    first, last = occurrences.get(key, (stamp, stamp))
                    occurrences[key] = (min(first, stamp), max(last, stamp))
            except (ValueError, TypeError, KeyError):
                skipped += 1
    if user_mode:
        failed_text = "Not checked: select the account running System Loger or the SSH login account."
        if user_uid is not None:
            try:
                identity = Remote.run(connection, ["id", "-u"], timeout=10)
                if identity.returncode == 0 and identity.stdout.strip() == str(user_uid):
                    failed = Remote.run(connection, ["systemctl", "--user", "--failed", "--no-pager", "--plain", "--no-legend"], timeout=15)
                    failed_text = failed.stdout.strip() if failed.returncode == 0 else (failed.stderr.strip() or "User manager unavailable")
            except (OSError, RuntimeError, TimeoutError) as exc:
                failed_text = "User manager unavailable: " + str(exc)
            except Exception as exc:
                failed_text = "User manager check unavailable: " + str(exc)
    else:
        failed = Remote.run(connection, ["systemctl", "--failed", "--no-pager", "--plain", "--no-legend"], timeout=15)
        failed_text = failed.stdout.strip() if failed.returncode == 0 else (failed.stderr.strip() or "Failed-unit check unavailable")
    timeline = JournalTimeline.build(((stamp, *key, count) for (stamp, key), count in events.items()), first_stamp, last_stamp, since, [boot[1] for boot in boots.values()])
    start, end, step, bins, _, _ = timeline
    for (second, group), target in graph_targets.items():
        i = min(len(bins)-1, max(0, int((second-start)/step)))
        key = ("graph", i, group)
        if key not in first_targets or target[0] < first_targets[key][0]:
            first_targets[key] = target
    for _, boot_time, stamp, cursor in boots.values():
        if cursor and start <= boot_time <= end:
            i = min(len(bins)-1, max(0, int((boot_time-start)/step)))
            key = ("graph", i, "boot")
            if key not in first_targets or stamp < first_targets[key][0]:
                first_targets[key] = (stamp, cursor)
    return counts, repeated, senders, occurrences, timeline, skipped, state["stderr"], failed_text, first_targets

