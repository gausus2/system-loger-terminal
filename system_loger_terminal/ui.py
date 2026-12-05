"""Minimal htop-style journal viewer."""
import curses
import datetime
import re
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

TIME_OPTIONS = (
    ("All", ""), ("Last 5 minutes", "-5min"), ("Last 15 minutes", "-15min"),
    ("Last 30 minutes", "-30min"), ("Last 1 hour", "-1h"),
    ("Last 3 hours", "-3h"), ("Last 6 hours", "-6h"),
    ("Last 12 hours", "-12h"), ("Last 24 hours", "-24h"),
    ("Last 2 days", "-2d"), ("Last 7 days", "-7d"), ("Last 30 days", "-30d"),
    ("Custom...", ""), ("Between...", ""),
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
    "F6: Since / Between time selection",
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

def time_input(win, palette, title, hint, initial=""):
    """Editable single-line input; Escape cancels without changing filters."""
    value = initial
    cursor = len(value)
    try:
        curses.curs_set(1)
    except curses.error:
        pass
    try:
        while True:
            h, w = win.getmaxyx()
            win.erase()
            fill(win, 0, palette["bar"])
            put(win, 0, 0, title, palette["bar"])
            put(win, 1, 0, hint)
            offset = max(0, cursor-max(1, w-4))
            put(win, 3, 2, value, curses.A_REVERSE, offset)
            put(win, h-1, 0, "Enter Accept | Esc Cancel | Ctrl+U Clear", palette["menu"])
            if h > 4 and w > 4:
                try:
                    win.move(3, min(w-2, 2+cursor-offset))
                except curses.error:
                    pass
            win.refresh()
            key = win.getch()
            if key == 27:
                return None
            if key in (10, 13, curses.KEY_ENTER):
                return value.strip()
            if key == curses.KEY_LEFT:
                cursor = max(0, cursor-1)
            elif key == curses.KEY_RIGHT:
                cursor = min(len(value), cursor+1)
            elif key == curses.KEY_HOME:
                cursor = 0
            elif key == curses.KEY_END:
                cursor = len(value)
            elif key in (8, 127, curses.KEY_BACKSPACE):
                if cursor:
                    value = value[:cursor-1] + value[cursor:]
                    cursor -= 1
            elif key == curses.KEY_DC:
                value = value[:cursor] + value[cursor+1:]
            elif key == 21:
                value, cursor = "", 0
            elif 32 <= key <= 126 and len(value) < 160:
                value = value[:cursor] + chr(key) + value[cursor:]
                cursor += 1
    finally:
        try:
            curses.curs_set(0)
        except curses.error:
            pass

def select_time(win, palette, current):
    choice = choice_menu(win, current[0], palette, TIME_OPTIONS,
                         "F6 - Time", curses.KEY_F6, "Since / Between (local time)")
    if choice is None:
        return None
    label, since = TIME_OPTIONS[choice]
    if label == "Custom...":
        value = time_input(win, palette, "Custom time", "5min / 2h / 3d or YYYY-MM-DD HH:MM:SS",
                           current[1] if current[0] == choice else "")
        if not value:
            return None
        if re.fullmatch(r"\d+\s*(?:min|m|h|d|s|w)", value):
            value = "-" + value.replace(" ", "")
        return choice, value, "", "Since " + value
    if label == "Between...":
        now = datetime.datetime.now()
        fmt = "%Y-%m-%d %H:%M:%S"
        start = current[1] if current[0] == choice else (now-datetime.timedelta(hours=1)).strftime(fmt)
        end = current[2] if current[0] == choice else now.strftime(fmt)
        while True:
            start = time_input(win, palette, "Between - From", "YYYY-MM-DD HH:MM:SS (local time)", start)
            if start is None:
                return None
            end = time_input(win, palette, "Between - To", "YYYY-MM-DD HH:MM:SS (local time)", end)
            if end is None:
                return None
            try:
                a, b = datetime.datetime.fromisoformat(start), datetime.datetime.fromisoformat(end)
                if a.tzinfo or b.tzinfo or a > b:
                    raise ValueError
            except ValueError:
                win.erase()
                put(win, 0, 0, "Invalid local dates or From > To. Press any key to retry.", palette.get("error", 0))
                win.refresh()
                if win.getch() == 27:
                    return None
                continue
            start, end = a.strftime(fmt), b.strftime(fmt)
            return choice, start, end, start + " - " + end
    return choice, since, "", label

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
    time_mode = (0, "", "", "All")

    def refresh(requested=None, requested_level=None, requested_exact=None, requested_time=None):
        nonlocal rows, selected, top, notice, totals, line_mode, offset, level_mode, exact_mode, time_mode
        mode = line_mode if requested is None else requested
        label, count, first = LINE_OPTIONS[mode]
        level = level_mode if requested_level is None else requested_level
        exact = exact_mode if requested_exact is None else requested_exact
        if level == 0:
            exact = False
        level_label, priority = (EXACT_LEVEL_OPTIONS if exact else LEVEL_OPTIONS)[level]
        active_time = time_mode if requested_time is None else requested_time
        win.erase()
        put(win, 0, 0, "Reading journal: " + label + " | " + level_label + "...")
        win.refresh()
        try:
            new_rows, notice = read_journal(count, first, priority, active_time[1], active_time[2])
            line_mode = mode
            level_mode = level
            exact_mode = exact
            time_mode = active_time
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
            put(win, 1, 0, f"System | Default | {LINE_OPTIONS[line_mode][0]} | {'Filter Level' if exact_mode else 'Level'}: {LEVEL_OPTIONS[level_mode][0]} | Entries: {len(rows):,} | Time: {time_mode[3]}")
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
            for shortcut, label in (("F1","Help"), ("F2","Lines"), ("F3","Level"), ("F4","Filter Level"), ("F5","Refresh"), ("F6","Time"), ("F10","Quit"),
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
        elif key == curses.KEY_F6:
            requested = select_time(win, palette, time_mode)
            if requested is not None and requested != time_mode:
                refresh(requested_time=requested)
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
