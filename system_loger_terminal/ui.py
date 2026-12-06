"""Minimal htop-style journal viewer."""
import curses
import datetime
import re
import time
import bisect
import socket
import queue
import threading
import unicodedata
from . import __version__, colors, status_view, unit_view, help_view, unit_picker
from .journal import read_journal, counts, count_journal, BOOT_WIDTH
from .namespaces import discover_namespaces
from .clipboard import copy_lines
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

HEADER = "Boot".ljust(BOOT_WIDTH) + "Date / Time          Level   Unit / Process: Message"

def clip(text, start, width):
    """Clip by terminal columns, including wide Unicode characters."""
    if text.isascii():
        return text[start:start+width]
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

def draw_top_button(win, x, shortcut, label, palette, active=False):
    """Single-row button with gray bracket edges and MC-style shortcut."""
    text = "[ " + shortcut + (" " + label if label else "") + " ]"
    attr = palette.get("namespace_active", curses.A_REVERSE) if active else palette.get("top_button", curses.A_BOLD)
    edge = attr if active else palette.get("top_border", 0)
    key = attr if active else palette.get("function_key", curses.A_BOLD)
    put(win, 1, x, text, attr)
    put(win, 1, x, "[", edge)
    put(win, 1, x+len(text)-1, "]", edge)
    put(win, 1, x+2, shortcut, key)
    return min(win.getmaxyx()[1]-1, x+len(text))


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
    if text.isascii():
        return len(text)
    return sum(0 if unicodedata.combining(c) else
               2 if unicodedata.east_asian_width(c) in ("W", "F") else 1
               for c in text)

@lru_cache(maxsize=512)
def column_spans(line):
    """Compute syntax span terminal coordinates once per recently seen line."""
    if line.isascii():
        return tuple((a, b, tag, a, b) for a, b, tag in syntax(line)
                     if not (a < BOOT_WIDTH or (a < BOOT_WIDTH+27 and b > BOOT_WIDTH+21)))
    positions = [0]
    for c in line:
        positions.append(positions[-1] + cell_width(c))
    return tuple((a, b, tag, positions[a], positions[b])
                 for a, b, tag in syntax(line) if not (a < BOOT_WIDTH or (a < BOOT_WIDTH+27 and b > BOOT_WIDTH+21)))

def paint_entry(win, y, row, palette, selected, offset, matches=(), flash=4, marked=False):
    line = row.line
    if marked:
        # A distinct full-width mark; selection never changes the source text.
        attr = palette.get("marked", curses.A_REVERSE | curses.A_BOLD)
        if selected:
            attr |= curses.A_UNDERLINE
        fill(win, y, attr)
        put(win, y, 0, line, attr, offset)
        return
    selection = palette.get("selected", curses.A_REVERSE) if selected else 0
    base = palette.get(row.priority, 0)
    if selected:
        fill(win, y, selection)
    # Urgent levels keep their distinct color; background marks only the level column.
    if row.priority < 3:
        put(win, y, 0, line, palette.get("zero"+str(row.priority), base) | selection, offset)
        left = BOOT_WIDTH+21
        if left+6 > offset:
            put(win, y, max(0, left-offset), line[left:left+6], base | (curses.A_UNDERLINE if selected else 0), max(0, offset-left))
    else:
        put(win, y, 0, line, base | selection, offset)
    # Keep the authoritative severity column distinct from text hints.
    # Highlight only visible spans; cache recent rows to avoid repeated regex work.
    width = win.getmaxyx()[1]-1
    for start, end, tag, left, right in column_spans(line):
        if right <= offset or left >= offset+width:
            continue
        attr = palette.get(tag, base) | selection
        put(win, y, max(0, left-offset), line[start:end], attr, max(0, offset-left))

    # Boot identity has its own green foreground, separate from severity.
    if offset < BOOT_WIDTH:
        put(win, y, 0, line[:BOOT_WIDTH], palette.get("success", 0) | selection, offset)

    # Search marks take precedence over syntax coloring, only on matched text.
    for start, end in matches:
        left = cell_width(line[:start])
        right = left + cell_width(line[start:end])
        if right > offset and left < offset+width:
            attr = palette.get("search"+str(flash), curses.A_NORMAL if flash == 4 else curses.A_REVERSE if flash >= 2 else curses.A_NORMAL) | curses.A_BOLD
            if flash == 4 and selected:
                attr |= selection
            put(win, y, max(0, left-offset), line[start:end], attr, max(0, offset-left))

def jump(rows, index, key):
    target = key.lower()
    step = 1 if key.islower() else -1
    for i in range(index + step, len(rows) if step > 0 else -1, step):
        p = rows[i].priority
        if (target == "e" and p <= 3) or (target == "w" and p == 4) or (target == "n" and p == 5):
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
    # Native terminal text selection is the default, not application capture.
    mouse_enabled = False
    try:
        curses.mousemask(0)
        curses.mouseinterval(0)
    except curses.error:
        pass
    rows, selected, top, offset = [], 0, 0, 0
    notice = ""
    status_context = ""
    total_entries = None
    count_pending = False
    count_generation = 0
    count_worker = None
    count_request = None
    count_results = queue.Queue()
    totals = (0,) * 6
    line_mode = 6  # All lines for the selected boot.
    level_mode = 0  # All priorities.
    exact_mode = False  # F3 threshold and F4 exact are mutually exclusive.
    time_mode = (0, "", "", "All")
    namespace = "Default"
    units = ()
    boot = "0"
    follow = False
    next_refresh = 0.0
    follow_checked = ''
    query = ""
    pattern = None
    hits = {}
    hit_rows = []
    flash_until = 0.0
    search_note = ""
    editing = False
    draft = ""
    cursor = 0
    search_error = ""
    marked = set()
    range_anchor = None
    range_base = set()
    copy_note = ""

    def request_count(count, priority, active_time, active_namespace, loaded, active_units, active_boot):
        nonlocal count_generation, total_entries, count_pending, count_request
        count_generation += 1
        total_entries = None
        count_request = None
        count_pending = False
        if count is None or loaded < count:
            # No line limit was reached, so the loaded records are the total.
            total_entries = loaded
        else:
            count_request = (count_generation, priority, active_time[1], active_time[2], active_namespace, active_units, active_boot)
            count_pending = True

    def poll_count():
        nonlocal count_worker, count_request, total_entries, count_pending
        while True:
            try:
                generation, total = count_results.get_nowait()
            except queue.Empty:
                break
            if generation == count_generation:
                total_entries = total
                count_pending = False
        # At most one scan at a time; replace queued requests with newest filters.
        if count_request is not None and (count_worker is None or not count_worker.is_alive()):
            generation, priority, since, until, ns, active_units, active_boot = count_request
            count_request = None
            def worker():
                try:
                    total = count_journal(priority, since, until, ns, active_units, active_boot)
                except Exception:
                    total = None
                count_results.put((generation, total))
            count_worker = threading.Thread(target=worker, daemon=True)
            count_worker.start()

    def index_search():
        nonlocal hits, hit_rows
        hits = {}
        if pattern is not None:
            for index, row in enumerate(rows):
                found = [(m.start(), m.end()) for m in pattern.finditer(row.line) if m.end() > m.start()]
                if found:
                    hits[index] = found
        hit_rows = sorted(hits)

    def go_match(index):
        nonlocal selected, offset, flash_until
        selected = index
        start = hits[index][0][0]
        column = cell_width(rows[index].line[:start])
        if column < offset or column >= offset + win.getmaxyx()[1]-2:
            offset = max(0, column-8)
        flash_until = time.monotonic()+3.0


    def refresh(requested=None, requested_level=None, requested_exact=None, requested_time=None, quiet=False, requested_namespace=None, requested_units=None, requested_boot=None):
        nonlocal rows, selected, top, notice, totals, line_mode, offset, level_mode, exact_mode, time_mode, range_anchor, copy_note, namespace, follow_checked, status_context, units, boot
        mode = line_mode if requested is None else requested
        label, count, first = LINE_OPTIONS[mode]
        level = level_mode if requested_level is None else requested_level
        exact = exact_mode if requested_exact is None else requested_exact
        if level == 0:
            exact = False
        level_label, priority = (EXACT_LEVEL_OPTIONS if exact else LEVEL_OPTIONS)[level]
        active_time = time_mode if requested_time is None else requested_time
        active_namespace = namespace if requested_namespace is None else requested_namespace
        active_units = units if requested_units is None else requested_units
        active_boot = boot if requested_boot is None else requested_boot
        if not quiet:
            win.erase()
            put(win, 0, 0, "Reading journal: " + label + " | " + level_label + "...")
            win.refresh()
        try:
            new_rows, notice = read_journal(count, first, priority, active_time[1], active_time[2], active_namespace, active_units, active_boot)
            status_context = ""
            line_mode = mode
            level_mode = level
            exact_mode = exact
            time_mode = active_time
            namespace = active_namespace
            units = active_units
            boot = active_boot
            if not quiet:
                request_count(count, priority, active_time, active_namespace, len(new_rows), active_units, active_boot)
            elif count is None:
                request_count(count, priority, active_time, active_namespace, len(new_rows), active_units, active_boot)
            if quiet:
                follow_checked = datetime.datetime.now().strftime('%H:%M:%S')
                if new_rows == rows:
                    selected = max(0, len(rows)-1)
                    return
            else:
                syntax.cache_clear()
                column_spans.cache_clear()
            rows = new_rows
            marked.clear()
            range_anchor = None
            range_base.clear()
            copy_note = ""
            totals = counts(rows)
            selected = 0 if first else max(0, len(rows)-1)
            top = selected
            if not quiet:
                offset = 0
            index_search()
        except Exception as exc:
            notice = str(exc).replace("\n", " ")
            if quiet:
                follow_checked = "ERROR " + datetime.datetime.now().strftime("%H:%M:%S")
    def select_namespace(dropdown=False):
        nonlocal follow
        names = ["Default", "*"] + discover_namespaces()
        if namespace not in names:
            names.append(namespace)
        current = names.index(namespace)
        h, w = win.getmaxyx()
        if not dropdown or h < 8 or w < 25:
            chosen = choice_menu(win, current, palette,
                                 tuple((name,) for name in names), "Namespace",
                                 ord("s"), "Default: standard journal | *: all namespaces")
        else:
            # A dropdown attached to the first filter, leaving the journal visible.
            visible = min(len(names), h-5)
            width = min(w, max(24, max(len(name) for name in names)+8))
            draw_top_button(win, 0, "Tab", f"Namespace: {namespace} v", palette, active=True)
            win.refresh()
            popup = curses.newwin(visible+2, width, 2, 0)
            popup.bkgdset(" ", palette.get("namespace_item", 0))
            popup.keypad(True)
            choice = current
            first = 0
            chosen = None
            while True:
                first = max(0, min(first, max(0, len(names)-visible)))
                if choice < first:
                    first = choice
                elif choice >= first+visible:
                    first = choice-visible+1
                popup.erase()
                popup.attrset(palette.get("namespace", curses.A_BOLD))
                popup.box()
                popup.attrset(0)
                for y, index in enumerate(range(first, min(len(names), first+visible)), 1):
                    label = ("* " if index == current else "  ") + names[index]
                    attr = (palette.get("namespace_active", curses.A_REVERSE | curses.A_BOLD)
                            if index == choice else palette.get("namespace", curses.A_BOLD)
                            if index == current else palette.get("namespace_item", 0))
                    popup.hline(y, 1, " ", width-2, attr)
                    put(popup, y, 2, label[:max(1, width-4)], attr)
                popup.refresh()
                key = popup.getch()
                if key in (27, 9, ord("s"), curses.KEY_F1, curses.KEY_RESIZE):
                    break
                if key in (10, 13, curses.KEY_ENTER):
                    chosen = choice
                    break
                if key == curses.KEY_UP:
                    choice = (choice-1) % len(names)
                elif key == curses.KEY_DOWN:
                    choice = (choice+1) % len(names)
                elif key == curses.KEY_HOME:
                    choice = 0
                elif key == curses.KEY_END:
                    choice = len(names)-1
                elif key == curses.KEY_MOUSE:
                    try:
                        _, mx, my, _, buttons = curses.getmouse()
                    except curses.error:
                        continue
                    if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                        choice = max(0, choice-1)
                    elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                        choice = min(len(names)-1, choice+1)
                    elif buttons & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
                        if 0 < mx < width-1 and 3 <= my < 3+visible:
                            chosen = first+my-3
                        break
            del popup
            win.touchwin()
        if chosen is not None and names[chosen] != namespace:
            follow = False
            refresh(requested_namespace=names[chosen])

    refresh()
    previous_frame = None
    cursor_only = False
    while True:
        poll_count()
        now = time.monotonic()
        if follow and now >= next_refresh:
            refresh(quiet=True)
            next_refresh = time.monotonic()+5.0
        now = time.monotonic()
        flashing = now < flash_until
        flash = (0, 1, 2, 3, 2, 1)[min(5, int(max(0.0, now-(flash_until-3.0))*4) % 6)] if flashing else 4
        h, w = win.getmaxyx()
        split_status = w < 105
        status_rows = 2 if split_status else 1
        search_rows = int(editing or bool(query) or bool(search_note) or bool(copy_note) or bool(notice))
        footer_y = h-1-search_rows
        page = max(1, footer_y-3-status_rows)
        selected = max(0, min(selected, len(rows)-1))
        top = max(0, min(top, max(0, len(rows)-page)))
        if selected < top:
            top = selected
        elif selected >= top + page:
            top = selected-page+1
        # Only an ordinary arrow move can use the two-row redraw fast path.
        # Menus, resizing, scrolling, search animation and reloads redraw normally.
        layout = (h, w, top, offset, footer_y, status_rows, follow, flash, len(rows))
        partial = (cursor_only and not flashing and not follow and
                   previous_frame is not None and previous_frame[0] == layout and
                   h >= 7 + int(split_status) + search_rows and w >= 25)
        cursor_only = False
        if not partial:
            win.erase()
        button_regions = []
        namespace_end = 0
        status_buttons = []
        if h < 7 + int(split_status) + search_rows or w < 25:
            put(win, 0, 0, "Resize terminal (q quits)")
        else:
            fill(win, 0, palette["bar"])
            put(win, 0, 0, f"System Loger Terminal {__version__} | LOCAL: {socket.gethostname()} | Follow: {'ON 5s ' + follow_checked if follow else 'OFF'} | Mouse: {'ON' if mouse_enabled else 'OFF'}", palette["bar"])
            namespace_end = draw_top_button(win, 0, "Tab", f"Namespace: {namespace} v", palette)
            x = namespace_end
            shortcuts = (("S", "System Status"), ("Y", "User Status"), ("U", "Unit"), ("B", "Boot: "+boot), ("G", "Graph"))
            if w-x < 100:
                shortcuts = (("S", "System"), ("Y", "User"), ("U", "Unit"), ("B", "Boot: "+boot), ("G", "Graph"))
            if w-x < 58:
                shortcuts = (("S", ""), ("Y", ""), ("U", ""), ("B", boot), ("G", ""))
            for shortcut, label in shortcuts:
                x += 1
                size = len(shortcut) + (len(label)+1 if label else 0) + 4
                if x+size > w-1:
                    break
                end = draw_top_button(win, x, shortcut, label, palette)
                status_buttons.append((x, end, ord(shortcut)))
                x = end
            def header_part(value, style=None):
                nonlocal x
                put(win, 1, x, value, palette.get(style, 0) if style else 0)
                x += len(value)
            if status_context:
                header_part(" | Status Context: ", "context_label")
                header_part(status_context, "context_value")
                header_part(" | Entries: ", "timestamp")
                header_part(f"{len(rows):,}", "number")
                header_part(" | F9", "warning")
                header_part(" Restore filters", "timestamp")
            else:
                if units:
                    header_part(" | Unit: ", "timestamp")
                    header_part(units[0] if len(units)==1 else f"{len(units)} selected", "context_value")
                header_part(" | ")
                header_part(LINE_OPTIONS[line_mode][0], "context_value")
                header_part(f" | {'Filter Level' if exact_mode else 'Level'}: ", "timestamp")
                header_part(LEVEL_OPTIONS[level_mode][0], "context_label")
                header_part(" | Entries: ", "timestamp")
                header_part(f"{len(rows):,}", "number")
                header_part(" | Time: ", "timestamp")
                header_part(time_mode[3], "context_label")
            fill(win, 2, palette["bar"])
            put(win, 2, 0, HEADER, palette["bar"], offset)
            if partial:
                indices = sorted({previous_frame[1], selected})
            else:
                indices = range(top, min(len(rows), top+page))
            for index in indices:
                if top <= index < top+page and 0 <= index < len(rows):
                    y = index-top+3
                    if partial:
                        fill(win, y, 0)
                    paint_entry(win, y, rows[index], palette, index == selected, offset, hits.get(index, ()), flash, index in marked)
            mode_label = "CONTEXT" if status_context else LINE_OPTIONS[line_mode][0].split()[0].upper()
            total_text = "..." if count_pending else "?" if total_entries is None else f"{max(total_entries, len(rows)):,}"
            if follow and not count_pending and total_entries is not None and LINE_OPTIONS[line_mode][1] is not None:
                total_text = "~" + total_text
            suffix = "" if status_context else f" ({total_text})"
            status = f"{mode_label} Line {selected+1 if rows else 0:,} / {len(rows):,}{suffix} | "
            if marked:
                status = f"Marked: {len(marked):,} | " + status
            status_y = footer_y-status_rows
            if partial:
                for y in range(status_y, footer_y):
                    fill(win, y, 0)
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
            hint = "  |  Use keys: e/E Error, w/W Warn, n/N Notice (Next/Prev)"
            if w-x-1 < len(hint):
                hint = "  |  e/E Error  w/W Warn  n/N Notice"
            put(win, status_y, x, hint, palette.get("timestamp", 0))
            footer_attr = palette.get("function_label", palette["menu"])
            fill(win, footer_y, footer_attr)
            labels = ("Menu", "Lines", "Level", "Filter", "Copy", "Time", "Regex",
                      "Follow" if not follow else "Stop", "Refresh", "Quit", "Reset")
            # MC-style slots span the terminal width; hit regions match the slots.
            slots = len(labels)
            for index, label in enumerate(labels, 1):
                start_x = (index-1)*(w-1)//slots
                end_x = index*(w-1)//slots
                size = end_x-start_x
                if size <= 0:
                    continue
                shortcut = "Esc" if index == slots else "F" + str(index)
                keycode = 27 if index == slots else getattr(curses, "KEY_F"+str(index))
                attr = palette.get("function_alt", footer_attr) if index % 2 == 0 else footer_attr
                if shortcut == "Esc" and size >= 9:
                    label = "/ Reset"
                    caption = shortcut+" "+label if size >= 11 else shortcut+"/Reset"
                else:
                    caption = shortcut+" "+label
                put(win, footer_y, start_x, caption.ljust(size)[:size], attr)
                put(win, footer_y, start_x, shortcut[:size], palette["function_key"])
                button_regions.append((start_x, end_x, keycode))
            if search_rows:
                y = h-1
                if editing:
                    prefix = "Regex: "
                    # Preserve space for the cursor even when the query is long.
                    available = max(1, w-len(prefix)-2)
                    start = max(0, cursor-available)
                    put(win, y, 0, prefix, curses.A_BOLD)
                    shown = draft[start:start+available]
                    put(win, y, len(prefix), shown, curses.A_REVERSE)
                    hint_x = len(prefix)+len(shown)+2
                    put(win, y, hint_x, search_error or "Enter Search | Esc Cancel | Ctrl+U Clear",
                        palette.get("error", 0) if search_error else 0)
                    try:
                        win.move(y, min(w-2, len(prefix)+cursor-start))
                    except curses.error:
                        pass
                else:
                    current_hit = bisect.bisect_left(hit_rows, selected)+1 if selected in hits else 0
                    text = copy_note or search_note or (f"Regex: {query} | Match {current_hit}/{len(hit_rows)} | f Next | F Prev | Esc Clear" if query else notice)
                    put(win, y, 0, text, palette.get("search_off", 0))
        try:
            curses.curs_set(1 if editing else 0)
        except curses.error:
            pass
        win.refresh()
        previous_frame = (layout, selected)
        delay = max(1, int((next_refresh-time.monotonic())*1000)) if follow else -1
        if count_pending:
            delay = 500 if delay < 0 else min(delay, 500)
        win.timeout(min(250, delay) if flashing and delay >= 0 else 250 if flashing else delay)
        key = win.getch()
        win.timeout(-1)  # Menus always wait for input.
        if key == -1:
            continue
        if key == curses.KEY_MOUSE:
            try:
                _, mx, my, _, buttons = curses.getmouse()
            except curses.error:
                continue
            left = buttons & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED)
            if left and my == 1 and 0 <= mx < namespace_end:
                key = 9
            elif left and my == 1 and any(lo <= mx < hi for lo, hi, k in status_buttons):
                key = next(k for lo, hi, k in status_buttons if lo <= mx < hi)
                if editing:
                    editing = False
                    search_error = ""
            elif left and my == footer_y:
                key = next((k for lo, hi, k in button_regions if lo <= mx < hi), -1)
                if key == -1:
                    continue
            elif not editing:
                if not (left or buttons & (getattr(curses, "BUTTON4_PRESSED", 0) | getattr(curses, "BUTTON5_PRESSED", 0))):
                    continue
                follow = False
                range_anchor = None
                range_base.clear()
                if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                    selected -= 3
                elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                    selected += 3
                elif left and 3 <= my < footer_y-status_rows and top+my-3 < len(rows):
                    selected = top+my-3
                    if selected in marked:
                        marked.remove(selected)
                    else:
                        marked.add(selected)
                    copy_note = ""
                continue
            else:
                continue
        if editing:
            if key in (27, curses.KEY_F7):
                editing = False
                search_error = ""
            elif key in (10, 13, curses.KEY_ENTER):
                value = draft.strip()
                try:
                    compiled = re.compile(value, 0 if any(c.isupper() for c in value) else re.IGNORECASE) if value else None
                except re.error as exc:
                    search_error = "Invalid regex: " + str(exc)
                    continue
                query, pattern, search_note = value, compiled, ""
                editing = False
                flash_until = 0.0
                index_search()
                if hit_rows:
                    go_match(hit_rows[0])
            elif key == curses.KEY_F10:
                return
            elif key in (9, curses.KEY_F1, curses.KEY_F2, curses.KEY_F3, curses.KEY_F4, curses.KEY_F5, curses.KEY_F6, curses.KEY_F8, curses.KEY_F9):
                editing = False
                curses.ungetch(key)
            elif key == curses.KEY_LEFT:
                cursor = max(0, cursor-1)
            elif key == curses.KEY_RIGHT:
                cursor = min(len(draft), cursor+1)
            elif key == curses.KEY_HOME:
                cursor = 0
            elif key == curses.KEY_END:
                cursor = len(draft)
            elif key in (8, 127, curses.KEY_BACKSPACE):
                if cursor:
                    draft = draft[:cursor-1] + draft[cursor:]
                    cursor -= 1
                search_error = ""
            elif key == curses.KEY_DC:
                draft = draft[:cursor] + draft[cursor+1:]
                search_error = ""
            elif key == 21:
                draft, cursor, search_error = "", 0, ""
            elif 32 <= key <= 126 and len(draft) < 160:
                draft = draft[:cursor] + chr(key) + draft[cursor:]
                cursor += 1
                search_error = ""
            continue
        if key in (ord("q"), curses.KEY_F10):
            return
        # ncurses exposes shifted arrows via extended terminfo names on xterm.
        try:
            name = curses.keyname(key)
        except curses.error:
            name = b""
        shift_up = key == getattr(curses, "KEY_SR", -999) or name in (b"kUP", b"KEY_SUP")
        shift_down = key == getattr(curses, "KEY_SF", -999) or name in (b"kDN", b"KEY_SDOWN")
        if shift_up or shift_down:
            follow = False
            copy_note = ""
            if rows:
                if range_anchor is None:
                    range_anchor = selected
                    range_base = set(marked)
                selected = max(0, min(len(rows)-1, selected + (-1 if shift_up else 1)))
                marked.clear()
                marked.update(range_base)
                marked.update(range(min(range_anchor, selected), max(range_anchor, selected)+1))
            continue
        range_anchor = None
        range_base.clear()
        if key in (10, 13, curses.KEY_ENTER):
            follow = False
            if rows and rows[selected].unit:
                unit_view.show(win, palette, put, fill, syntax, cell_width, rows[selected].unit, namespace)
            else:
                copy_note = "No systemd unit associated with this journal entry"
            continue
        if key == ord("m"):
            try:
                available, _ = curses.mousemask(0 if mouse_enabled else curses.ALL_MOUSE_EVENTS)
                mouse_enabled = bool(available)
            except curses.error:
                mouse_enabled = False
            copy_note = "Mouse ON | Shift+drag for terminal text" if mouse_enabled else "Mouse OFF | normal terminal selection | m enables mouse"
            continue
        if key == ord(" "):
            follow = False
            copy_note = ""
            if rows:
                if selected in marked:
                    marked.remove(selected)
                else:
                    marked.add(selected)
            continue
        if key in (curses.KEY_F5, ord("c")):
            follow = False
            indices = sorted(marked) if marked else ([selected] if rows else [])
            if indices:
                copy_note = copy_lines(rows[i].line for i in indices) + f" | {len(indices):,} line(s)"
            else:
                copy_note = "No journal lines to copy"
            continue
        if key in (curses.KEY_F2, curses.KEY_F3, curses.KEY_F4, curses.KEY_F6,
                   curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE,
                   curses.KEY_HOME, curses.KEY_MOUSE, *map(ord, "eEwWnN")):
            follow = False
        if key in (9, ord("s")):
            select_namespace(dropdown=True)
        elif key in (curses.KEY_F1, ord("S"), ord("Y"), ord("U"), ord("G"), ord("B")):
            follow = False
            if key == ord("S"):
                chosen = 0
            elif key == ord("Y"):
                chosen = 1
            elif key == ord("U"):
                chosen = 5
            elif key == ord("G"):
                chosen = 4
            elif key == ord("B"):
                chosen = 6
            else:
                options = (("System Status",), ("User Status",), ("Namespace",), ("Help",), ("Graph",), ("Unit",), ("Boot",), ("Back",))
                chosen = choice_menu(win, 0, palette, options, "F1 - Menu",
                                     curses.KEY_F1, "Enter Open | Esc Back")
            if chosen in (0, 1, 4):
                position = status_view.show(win, palette, put, fill, choice_menu, time_input, namespace,
                                 rows, selected, paint_entry,
                                 lambda unit: unit_view.show(win, palette, put, fill, syntax, cell_width, unit, namespace),
                                 user_mode=(chosen == 1), graph_mode=(chosen == 4), units=units, boot=boot)
                if position is not None:
                    context_rows, index, new_offset, context_title = position
                    cursor_value = context_rows[index].cursor
                    existing = next((i for i, entry in enumerate(rows)
                                     if cursor_value and entry.cursor == cursor_value), None)
                    if existing is not None:
                        selected = existing
                    else:
                        rows = list(context_rows)
                        selected = index
                        status_context = context_title
                        totals = counts(rows)
                        marked.clear()
                        range_base.clear()
                        range_anchor = None
                        notice = ""
                        copy_note = ""
                        search_note = ""
                        index_search()
                    offset = new_offset
                    top = max(0, selected-3)
                    if rows:
                        marked.add(selected)
                    follow = False
            elif chosen == 2:
                select_namespace()
            elif chosen == 3:
                help_view.show(win, palette, put, fill)
            elif chosen == 5:
                result = unit_picker.show(win, palette, put, fill, namespace, units)
                if result is not None:
                    refresh(requested_units=result)
            elif chosen == 6:
                options = (("All", "All"), ("0 - Current boot", "0"),
                           ("-1 - Previous boot", "-1"), ("-2", "-2"), ("-3", "-3"))
                current = next(i for i, item in enumerate(options) if item[1] == boot)
                picked = choice_menu(win, current, palette, options, "Boot filter", ord("B"),
                                     "Select retained boot | All clears boot filter")
                if picked is not None:
                    refresh(requested_boot=options[picked][1])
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
        elif key in (curses.KEY_F7, 6):
            follow = False
            copy_note = ""
            editing, draft, cursor = True, query, len(query)
            search_error = ""
        elif key in (ord("f"), ord("F")) and hit_rows:
            follow = False
            search_note = ""
            if key == ord("f"):
                pos = bisect.bisect_right(hit_rows, selected) % len(hit_rows)
            else:
                pos = (bisect.bisect_left(hit_rows, selected)-1) % len(hit_rows)
            go_match(hit_rows[pos])
        elif key == 27:
            if marked or copy_note:
                marked.clear()
                copy_note = ""
            elif query or pattern is not None or search_note:
                query, pattern, search_note = "", None, ""
                flash_until = 0.0
                index_search()
            elif units:
                follow = False
                refresh(requested_units=())
        elif key == curses.KEY_F8:
            if follow:
                follow = False
            elif boot.startswith("-"):
                search_note = "Follow is unavailable for previous boots"
            elif LINE_OPTIONS[line_mode][2] or time_mode[2]:
                search_note = "Follow requires Last N or All, without a fixed end time"
            else:
                follow = True
                marked.clear()
                copy_note = ""
                search_note = ""
                follow_checked = ""
                next_refresh = 0.0
        elif key in (curses.KEY_F9, ord("r")):
            refresh(quiet=follow)
            if follow:
                next_refresh = time.monotonic()+5.0
        elif key == curses.KEY_UP:
            selected -= 1
            cursor_only = True
        elif key == curses.KEY_DOWN:
            selected += 1
            cursor_only = True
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
        elif key in map(ord, "eEwWnN"):
            selected = jump(rows, selected, chr(key))
