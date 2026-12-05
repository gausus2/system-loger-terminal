"""Minimal htop-style journal viewer."""
import curses
import socket
import unicodedata
from . import __version__, colors
from .journal import read_journal, counts

HEADER = "Date / Time          Level   Unit / Process: Message"
HELP = [
    "Up / Down: select line       Left / Right: horizontal scroll",
    "Page Up / Down: page         Home / End: first / last",
    "e / E: next / previous error (EMERG through ERROR)",
    "w / W: next / previous warning",
    "i / I: next / previous notice",
    "F5 or r: reload last 1000 entries",
    "F10 or q: quit",
    "Press any key to return",
]

def clip(text, start, width):
    """Clip by terminal columns, including wide Unicode characters."""
    out = []
    pos = 0
    used = 0
    for c in text:
        size = 0 if unicodedata.combining(c) else (2 if unicodedata.east_asian_width(c) in ("W", "F") else 1)
        if pos < start:
            pos += size
            if pos > start and used < width:
                out.append(" ")
                used += 1
            continue
        if used + size > width:
            break
        if size or out:
            out.append(c)
        used += size
        pos += size
    return "".join(out)

def put(win, y, x, text, attr=0, offset=0):
    h, w = win.getmaxyx()
    if not (0 <= y < h and 0 <= x < w-1):
        return
    try:
        win.addstr(y, x, clip(text, offset, w-x-1), attr)
    except curses.error:
        pass

def jump(rows, index, key):
    target = key.lower()
    step = 1 if key.islower() else -1
    for i in range(index + step, len(rows) if step > 0 else -1, step):
        p = rows[i].priority
        if (target == "e" and p <= 3) or (target == "w" and p == 4) or (target == "i" and p == 5):
            return i
    return index

def run(win):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    win.keypad(True)
    palette = colors.init()
    rows, selected, top, offset = [], 0, 0, 0
    notice = ""
    errors = warnings = 0

    def refresh():
        nonlocal rows, selected, top, notice, errors, warnings
        win.erase()
        put(win, 0, 0, "Reading journal...")
        win.refresh()
        try:
            new_rows, notice = read_journal()
            rows = new_rows
            errors, warnings = counts(rows)
            selected = max(0, len(rows)-1)
            top = selected
        except Exception as exc:
            notice = str(exc).replace("\n", " ")
    refresh()
    while True:
        h, w = win.getmaxyx()
        page = max(1, h-5)
        selected = max(0, min(selected, len(rows)-1))
        top = max(0, min(top, max(0, len(rows)-page)))
        if selected < top:
            top = selected
        elif selected >= top + page:
            top = selected-page+1
        win.erase()
        if h < 7 or w < 25:
            put(win, 0, 0, "Resize terminal (q quits)")
        else:
            put(win, 0, 0, f"System Loger Terminal {__version__} | LOCAL: {socket.gethostname()}", curses.A_BOLD)
            put(win, 1, 0, f"System | Default | Last 1000 | Entries: {len(rows):,}")
            put(win, 2, 0, HEADER, curses.A_REVERSE, offset)
            for y, row in enumerate(rows[top:top+page], 3):
                attr = palette.get(row.priority, 0)
                if top+y-3 == selected:
                    attr |= curses.A_REVERSE
                put(win, y, 0, row.line, attr, offset)
            status = f"Line {selected+1 if rows else 0:,}/{len(rows):,} | Errors: {errors:,} | Warnings: {warnings:,}"
            put(win, h-2, 0, notice or status, curses.A_BOLD)
            put(win, h-1, 0, "F1 Help  F5 Refresh  F10 Quit  e/E Error  w/W Warn  i/I Notice", curses.A_REVERSE)
        win.refresh()
        key = win.getch()
        if key in (ord("q"), curses.KEY_F10):
            return
        if key == curses.KEY_F1:
            win.erase()
            for y, line in enumerate(HELP):
                put(win, y, 0, line)
            win.refresh()
            win.getch()
        elif key in (curses.KEY_F5, ord("r")):
            refresh()
        elif key == curses.KEY_UP:
            selected -= 1
        elif key == curses.KEY_DOWN:
            selected += 1
        elif key == curses.KEY_PPAGE:
            selected -= page
        elif key == curses.KEY_NPAGE:
            selected += page
        elif key == curses.KEY_HOME:
            selected = 0
        elif key == curses.KEY_END:
            selected = len(rows)-1
        elif key == curses.KEY_LEFT:
            offset = max(0, offset-8)
        elif key == curses.KEY_RIGHT:
            offset += 8
        elif key in map(ord, "eEwWiI"):
            selected = jump(rows, selected, chr(key))
