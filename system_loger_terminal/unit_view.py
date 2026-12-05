"""Read-only unit status and journal, adapted from the GUI's Unit Info actions."""
import curses
import json
import queue
import threading
from . import Remote
from .clipboard import copy_lines
from .journal import clean, parse_entry
from .LogHighlight import classify_line

def read_details(unit, journal, namespace='Default'):
    if not journal:
        result = Remote.run(None, ["systemctl", "--no-pager", "--full", "status", "--", unit], timeout=20)
        # Inactive/failed units may return nonzero while providing valid status.
        output = result.stdout + ("\n" + result.stderr if result.stderr else "")
        return [(clean(line), classify_line(line)) for line in output.splitlines()], f"Exit code: {result.returncode}"
    rows = []
    cmd = ["journalctl", "--no-pager", "--all", "--output=json", "--unit=" + unit]
    if namespace != "Default":
        cmd.append("--namespace=" + namespace)
    with Remote.stream(None, cmd, timeout=120) as (lines, state):
        for line in lines:
            try:
                entry = parse_entry(json.loads(line))
                rows.append((entry.line, entry.priority))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                continue
    return rows, clean(state.get("stderr", "")) or f"{len(rows):,} entries"

def show(win, palette, put, fill, syntax, cell_width, unit, namespace='Default'):
    """Open current unit status; F2 switches to all retained unit messages."""
    journal = False
    rows = []
    note = ""
    results = queue.Queue()
    busy = False
    top = offset = 0

    def load():
        nonlocal busy, note, rows, top, offset
        busy = True
        note = "Reading unit journal..." if journal else "Reading unit status..."
        rows, top, offset = [], 0, 0
        mode = journal
        def worker():
            try:
                results.put(read_details(unit, mode, namespace))
            except Exception as exc:
                results.put(([(clean(str(exc)), "error")], "Read failed"))
        threading.Thread(target=worker, daemon=True).start()

    load()
    try:
        while True:
            if busy:
                try:
                    rows, note = results.get_nowait()
                except queue.Empty:
                    pass
                else:
                    busy = False
                    if journal:
                        top = len(rows)
            h, w = win.getmaxyx()
            page = max(1, h-3)
            top = max(0, min(top, max(0, len(rows)-page)))
            win.erase()
            fill(win, 0, palette["bar"])
            put(win, 0, 0, ("Unit Journal" if journal else "Unit Info") + " | " + unit + " | LOCAL | Namespace: " + namespace, palette["bar"])
            for y, (line, level) in enumerate(rows[top:top+page], 1):
                base = palette.get(level, 0)
                put(win, y, 0, line, base, offset)
                for a, b, style in syntax(line):
                    left = cell_width(line[:a])
                    right = left + cell_width(line[a:b])
                    if right > offset and left < offset+w-1:
                        put(win, y, max(0, left-offset), line[a:b], palette.get(style, base), max(0, offset-left))
            put(win, h-2, 0, f"{note} | {top+1 if rows else 0}/{len(rows)}", curses.A_BOLD)
            fill(win, h-1, palette["menu"])
            put(win, h-1, 0, "F2 " + ("Unit Status" if journal else "Unit Journal") + "  F5 Copy all  F9 Refresh  Esc Back", palette["menu"])
            win.refresh()
            win.timeout(200 if busy else -1)
            key = win.getch()
            win.timeout(-1)
            if key in (27, ord("q"), curses.KEY_F10):
                return
            if key == curses.KEY_F2 and not busy:
                journal = not journal
                load()
            elif key in (curses.KEY_F9, ord("r")) and not busy:
                load()
            elif key in (curses.KEY_F5, ord("c")) and rows:
                note = copy_lines(line for line, _ in rows)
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
                    _, _, _, _, buttons = curses.getmouse()
                    if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                        top -= 3
                    elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                        top += 3
                except curses.error:
                    pass
    finally:
        win.timeout(-1)
