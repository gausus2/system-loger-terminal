"""Minimal htop-style journal viewer."""
import curses
import socket
import unicodedata
from . import __version__, colors
from .journal import read_journal, counts
from .LnavColors import spans
from functools import lru_cache

LINE_OPTIONS = (
    ("First 10", 10, True), ("First 100", 100, True),
    ("First 1000", 1000, True), ("Last 10", 10, False),
    ("Last 100", 100, False), ("Last 1000", 1000, False),
    ("All", None, False),
)

LEVEL_OPTIONS = (
    ("All", None), ("EMERG", "emerg"), ("ALERT", "alert"),
    ("CRIT", "crit"), ("ERROR", "err"), ("WARN", "warning"),
    ("NOTICE", "notice"), ("INFO", "info..info"), ("DEBUG", "debug..debug"),
)

EXACT_LEVEL_OPTIONS = tuple(
    (label, None if priority is None else
     priority if ".." in priority else priority + ".." + priority)
    for label, priority in LEVEL_OPTIONS
)

HEADER = "Date / Time          Level   Unit / Process: Message"
HELP = [
    "Up / Down: select line       Left / Right: horizontal scroll",
    "Page Up / Down: page         Home / End: first / last",
    "e / E: next / previous error (EMERG through ERROR)",
    "w / W: next / previous warning",
    "i / I: next / previous notice",
    "Mouse wheel: scroll     Left click: select line",
    "F2: choose First / Last / All entries",
    "F3: priority threshold; INFO/DEBUG exact only",
    "F4: filter one exact level (All clears level filter)",
    "F5 or r: reload selected line range",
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

def fill(win, y, attr):
    """Paint an entire row, even beyond the end of the message."""
    h, w = win.getmaxyx()
    try:
        win.hline(y, 0, " ", w, attr)
    except curses.error:
        pass

@lru_cache(maxsize=256)
def syntax(line):
    return spans(line)

def cell_width(text):
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in text)

def paint_entry(win, y, row, palette, selected, offset):
    line = row.line
    selection = palette.get("selected", curses.A_REVERSE) if selected else 0
    base = palette.get(row.priority, 0)
    if selected:
        fill(win, y, selection)
    # Urgent levels keep their distinct color; background marks only the level column.
    if row.priority < 3:
        put(win, y, 0, line, palette.get("zero"+str(row.priority), base) | selection, offset)
        left = 21
        if left+6 > offset:
            put(win, y, max(0, left-offset), line[left:left+6], base | (curses.A_UNDERLINE if selected else 0), max(0, offset-left))
    else:
        put(win, y, 0, line, base | selection, offset)
    # Keep the authoritative severity column distinct from text hints.
    # Highlight only visible spans; cache recent rows to avoid repeated regex work.
    width = win.getmaxyx()[1]-1
    for start, end, tag in syntax(line):
        if start < 27 and end > 21:
            continue
        left = cell_width(line[:start])
        right = left + cell_width(line[start:end])
        if right <= offset or left >= offset+width:
            continue
        attr = palette.get(tag, base) | selection
        put(win, y, max(0, left-offset), line[start:end], attr, max(0, offset-left))

def jump(rows, index, key):
    target = key.lower()
    step = 1 if key.islower() else -1
    for i in range(index + step, len(rows) if step > 0 else -1, step):
        p = rows[i].priority
        if (target == "e" and p <= 3) or (target == "w" and p == 4) or (target == "i" and p == 5):
            return i
    return index

def choice_menu(win, current, palette, options, title, cancel_key, hint):
    """Shared selection menu; Escape leaves the journal unchanged."""
    choice = current
    while True:
        h, w = win.getmaxyx()
        win.erase()
        fill(win, 0, palette["bar"])
        put(win, 0, 0, title, palette["bar"])
        visible = max(1, h-3)
        start = max(0, min(choice-visible+1, len(options)-visible))
        for y, index in enumerate(range(start, min(len(options), start+visible)), 1):
            attr = palette["selected"] if index == choice else 0
            if index == choice:
                fill(win, y, attr)
            if cancel_key in (curses.KEY_F3, curses.KEY_F4) and index > 0:
                level_attr = palette.get(index-1, 0)
                attr = level_attr | (curses.A_UNDERLINE if index == choice else 0)
            put(win, y, 2, ("* " if index == current else "  ") + options[index][0], attr)
        put(win, h-2, 0, hint, palette.get("warning", 0))
        put(win, h-1, 0, "Enter Select | Esc Cancel", palette["menu"])
        win.refresh()
        key = win.getch()
        if key in (27, cancel_key, ord("q")):
            return None
        if key in (10, 13, curses.KEY_ENTER):
            return choice
        if key == curses.KEY_UP:
            choice = max(0, choice-1)
        elif key == curses.KEY_DOWN:
            choice = min(len(options)-1, choice+1)
        elif key == curses.KEY_HOME:
            choice = 0
        elif key == curses.KEY_END:
            choice = len(options)-1
        elif key == curses.KEY_MOUSE:
            try:
                _, mx, my, _, buttons = curses.getmouse()
                if buttons & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
                    index = start+my-1
                    if 1 <= my <= visible and 0 <= index < len(options):
                        return index
            except curses.error:
                pass

def run(win):
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    win.keypad(True)
    palette = colors.init()
    try:
        curses.mousemask(curses.ALL_MOUSE_EVENTS)
        curses.mouseinterval(0)
    except curses.error:
        pass
    rows, selected, top, offset = [], 0, 0, 0
    notice = ""
    totals = (0,) * 6
    line_mode = 5  # Last 1000, as in earlier versions.
    level_mode = 0  # All priorities.
    exact_mode = False  # F3 threshold and F4 exact are mutually exclusive.

    def refresh(requested=None, requested_level=None, requested_exact=None):
        nonlocal rows, selected, top, notice, totals, line_mode, offset, level_mode, exact_mode
        mode = line_mode if requested is None else requested
        label, count, first = LINE_OPTIONS[mode]
        level = level_mode if requested_level is None else requested_level
        exact = exact_mode if requested_exact is None else requested_exact
        if level == 0:
            exact = False
        level_label, priority = (EXACT_LEVEL_OPTIONS if exact else LEVEL_OPTIONS)[level]
        win.erase()
        put(win, 0, 0, "Reading journal: " + label + " | " + level_label + "...")
        win.refresh()
        try:
            new_rows, notice = read_journal(count, first, priority)
            line_mode = mode
            level_mode = level
            exact_mode = exact
            syntax.cache_clear()
            rows = new_rows
            totals = counts(rows)
            selected = 0 if first else max(0, len(rows)-1)
            top = selected
            offset = 0
        except Exception as exc:
            notice = str(exc).replace("\n", " ")
    refresh()
    while True:
        h, w = win.getmaxyx()
        split_status = w < 105
        status_rows = 2 if split_status else 1
        page = max(1, h-4-status_rows)
        selected = max(0, min(selected, len(rows)-1))
        top = max(0, min(top, max(0, len(rows)-page)))
        if selected < top:
            top = selected
        elif selected >= top + page:
            top = selected-page+1
        win.erase()
        if h < 7 + int(split_status) or w < 25:
            put(win, 0, 0, "Resize terminal (q quits)")
        else:
            fill(win, 0, palette["bar"])
            put(win, 0, 0, f"System Loger Terminal {__version__} | LOCAL: {socket.gethostname()}", palette["bar"])
            put(win, 1, 0, f"System | Default | {LINE_OPTIONS[line_mode][0]} | {'Filter Level' if exact_mode else 'Level'}: {LEVEL_OPTIONS[level_mode][0]} | Entries: {len(rows):,}")
            fill(win, 2, palette["bar"])
            put(win, 2, 0, HEADER, palette["bar"], offset)
            for y, row in enumerate(rows[top:top+page], 3):
                paint_entry(win, y, row, palette, top+y-3 == selected, offset)
            status = f"Line {selected+1 if rows else 0:,}/{len(rows):,} | "
            if notice:
                fill(win, 1, 0)
                put(win, 1, 0, notice, curses.A_BOLD)
            status_y = h-1-status_rows
            put(win, status_y, 0, status, curses.A_BOLD)
            x = len(status)
            for p, label in enumerate(("EMERG", "ALERT", "CRIT", "ERROR", "WARN", "NOTICE")):
                if split_status and p == 3:
                    status_y += 1
                    x = 0
                value = f"{label}: {totals[p]:,}"
                attr = palette.get("zero"+str(p), palette.get(p, 0)) if totals[p] == 0 else palette.get(p, 0)
                put(win, status_y, x, value, attr | curses.A_BOLD)
                x += len(value)
                if p < 5 and not (split_status and p == 2):
                    put(win, status_y, x, " | ")
                    x += 3
            fill(win, h-1, palette["menu"])
            x = 0
            for shortcut, label in (("F1","Help"), ("F2","Lines"), ("F3","Level"), ("F4","Filter Level"), ("F5","Refresh"), ("F10","Quit"),
                                    ("e/E","Error"), ("w/W","Warn"), ("i/I","Notice")):
                put(win, h-1, x, shortcut, palette["key"])
                x += len(shortcut)
                put(win, h-1, x, " "+label+" ", palette["menu"])
                x += len(label)+2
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
        elif key == curses.KEY_F2:
            requested = choice_menu(win, line_mode, palette, LINE_OPTIONS,
                                    "F2 - Lines", curses.KEY_F2, "All: may use substantial RAM")
            if requested is not None and requested != line_mode:
                refresh(requested)
        elif key == curses.KEY_F3:
            requested = choice_menu(win, level_mode if not exact_mode else 0, palette, LEVEL_OPTIONS,
                                    "F3 - Level", curses.KEY_F3, "INFO/DEBUG exact; other levels cumulative")
            if requested is not None and (requested != level_mode or exact_mode):
                refresh(requested_level=requested, requested_exact=False)
        elif key == curses.KEY_F4:
            requested = choice_menu(win, level_mode if exact_mode else 0, palette, EXACT_LEVEL_OPTIONS,
                                    "F4 - Filter Level", curses.KEY_F4, "Only selected level | All clears filter")
            if requested is not None and (requested != level_mode or not exact_mode):
                refresh(requested_level=requested, requested_exact=True)
        elif key in (curses.KEY_F5, ord("r")):
            refresh()
        elif key == curses.KEY_MOUSE:
            try:
                _, mx, my, _, buttons = curses.getmouse()
                if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                    selected -= 3
                elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                    selected += 3
                elif buttons & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
                    if h >= 7 and 3 <= my < h-1-status_rows and top+my-3 < len(rows):
                        selected = top+my-3
            except curses.error:
                pass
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
