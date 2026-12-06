"""Terminal system status report; no GUI dependencies."""
import curses
import datetime
import queue
import re
import threading
from . import SystemStatus
from .clipboard import copy_lines
from .footer import draw_shortcuts
from .journal import clean

PERIOD_OPTIONS = tuple((label, value) for label, value in SystemStatus.PERIODS.items()) + (("Custom...", None),)

def report_lines(data, period):
    counts, repeated, senders, occurrences, timeline, skipped, notice, failed = data
    levels = SystemStatus.LEVELS
    rows = []
    def line(text="", level=None):
        rows.append((clean(text), level))
    line(f"{period} | {sum(counts.values()):,} entries")
    line()
    line("JOURNAL PRIORITIES")
    for p, name in enumerate(levels):
        line(f"{name:8} {counts[p]:>10,}", p)
    line()
    line("JOURNAL TIMELINE (local time)")
    start, end, step, bins, _, boots = timeline
    # One character per time bin, scaled independently for each severity.
    def graph(values):
        peak = max(values, default=0)
        chars = " .:-=+*#%@"
        return "".join(chars[0 if not v else max(1, round(v*9/max(1,peak)))] for v in values), peak
    errors = [sum(v for (p, _, _), v in b.items() if p <= 3) for b in bins]
    warnings = [sum(v for (p, _, _), v in b.items() if p == 4) for b in bins]
    for name, values, p in (("Errors  ", errors, 3), ("Warnings", warnings, 4)):
        chart, peak = graph(values)
        line(f"{name} |{chart}| peak {peak:,}", p)
    marks = [" "] * len(bins)
    for stamp in boots:
        marks[min(len(bins)-1, max(0, int((stamp-start)/step)))] = "|"
    line("Boot    |" + "".join(marks) + "|", "success")
    fmt = "%Y-%m-%d %H:%M:%S"
    line(datetime.datetime.fromtimestamp(start).strftime(fmt) + " - " +
         datetime.datetime.fromtimestamp(end).strftime(fmt) + f" | bin {step}s")
    for stamp in boots:
        line("Boot (approx.): " + datetime.datetime.fromtimestamp(stamp).strftime(fmt), "success")
    line()
    line("CURRENT FAILED SYSTEM UNITS")
    for entry in (failed or "No failed units reported.").splitlines():
        line(entry, 3 if failed else None)
    line()
    line("TOP 20 SOURCES BY SEVERITY AND COUNT")
    for (p, sender), count in senders.most_common(20):
        line(f"{count:>8,}  {levels[p]:6}  {sender}", p)
    line()
    line("TOP 30 REPEATED ERROR / WARNING MESSAGES (local time)")
    for (p, sender, msg), count in repeated.most_common(30):
        line(f"{count:>8,}  {levels[p]:6}  {sender}: {msg.replace(chr(10), ' / ')}", p)
        line(" " * 18 + SystemStatus.format_occurrence(occurrences.get((p, sender, msg))), p)
    line()
    line("Counts describe accessible journal entries, not unique faults or a health verdict.")
    if skipped:
        line(f"Skipped unreadable records: {skipped}", 4)
    for entry in notice.splitlines():
        line(entry, 4)
    return rows

def show(win, palette, put, fill, choice_menu, time_input, namespace='Default'):
    """Read-only report view; scan on a worker while the terminal stays responsive."""
    period_index = 2
    period = PERIOD_OPTIONS[period_index][0]
    custom = None
    result = queue.Queue()
    busy = False
    rows = []
    top = offset = 0
    note = ""

    def start_scan():
        nonlocal busy, note, rows, top, offset
        if busy:
            return
        busy = True
        note = "Scanning " + period + "..."
        rows, top, offset = [], 0, 0
        selected_period, selected_custom = period, custom
        def worker():
            try:
                data = SystemStatus.scan(None, selected_period, namespace, selected_custom)
                result.put((data, None))
            except Exception as exc:
                result.put((None, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    start_scan()
    try:
        while True:
            if busy:
                try:
                    data, error = result.get_nowait()
                except queue.Empty:
                    pass
                else:
                    busy = False
                    if error:
                        rows = [(clean(error), 3)]
                        note = "Scan failed"
                    else:
                        rows = report_lines(data, period)
                        note = "Ready"
            h, w = win.getmaxyx()
            page = max(1, h-3)
            top = max(0, min(top, max(0, len(rows)-page)))
            win.erase()
            fill(win, 0, palette["bar"])
            put(win, 0, 0, "System Status | LOCAL | Namespace: " + namespace + " | " + period, palette["bar"])
            for y, (line, level) in enumerate(rows[top:top+page], 1):
                attr = palette.get(level, 0)
                if line.startswith(("JOURNAL ", "CURRENT FAILED ", "TOP 20 ", "TOP 30 ")):
                    attr |= curses.A_BOLD
                put(win, y, 0, line, attr, offset)
            put(win, h-2, 0, f"{note} | {top+1 if rows else 0}/{len(rows)}", curses.A_BOLD)
            draw_shortcuts(win, h-1, palette, put, fill,
                           [("F2", "Period"), ("F5", "Copy all"), ("F9", "Scan"), ("Esc", "Back")])
            win.refresh()
            win.timeout(200 if busy else -1)
            key = win.getch()
            win.timeout(-1)
            if key in (27, ord("q"), curses.KEY_F1):
                return
            if key == curses.KEY_F2 and not busy:
                chosen = choice_menu(win, period_index, palette, PERIOD_OPTIONS,
                                     "System Status - Period", curses.KEY_F2, "Select scan period")
                if chosen is not None:
                    label = PERIOD_OPTIONS[chosen][0]
                    if label == "Custom...":
                        value = time_input(win, palette, "Custom time", "5min / 2h / 3d or YYYY-MM-DD HH:MM:SS", custom or "")
                        if not value:
                            continue
                        if re.fullmatch(r"[+-]?\d+\s*(?:min|m|h|d|s|w)", value):
                            value = "-" + value.lstrip("+-").replace(" ", "")
                        custom = value
                        period = "Since " + value
                    else:
                        period, custom = label, None
                    period_index = chosen
                    start_scan()
            elif key in (curses.KEY_F9, ord("r")):
                start_scan()
            elif key in (curses.KEY_F5, ord("c")) and rows:
                note = copy_lines(text for text, _ in rows)
            elif key == curses.KEY_UP:
                top -= 1
            elif key == curses.KEY_DOWN:
                top += 1
            elif key == curses.KEY_PPAGE:
                top -= page
            elif key == curses.KEY_NPAGE:
                top += page
            elif key == curses.KEY_HOME:
                top = 0
            elif key == curses.KEY_END:
                top = len(rows)-page
            elif key == curses.KEY_LEFT:
                offset = max(0, offset-8)
            elif key == curses.KEY_RIGHT:
                offset += 8
            elif key == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, buttons = curses.getmouse()
                    if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                        top -= 3
                    elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                        top += 3
                except curses.error:
                    pass
    finally:
        win.timeout(-1)
