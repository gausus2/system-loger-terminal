"""Terminal system status report; no GUI dependencies."""
import curses
import datetime
import queue
import re
import threading
from . import SystemStatus
from .clipboard import copy_lines
from .footer import draw_shortcuts
from .journal import clean, read_context, BOOT_WIDTH
from .users import discover_users
from . import graph_view
from .LnavColors import spans
from functools import lru_cache
import unicodedata

@lru_cache(maxsize=512)
def report_spans(text, sender_end=None):
    """Cache terminal coordinates of the journal syntax spans."""
    positions = None
    if not text.isascii():
        positions = [0]
        for char in text:
            positions.append(positions[-1] + (0 if unicodedata.combining(char) else
                             2 if unicodedata.east_asian_width(char) in ("W", "F") else 1))
    return tuple((a, b, tag, a if positions is None else positions[a],
                  b if positions is None else positions[b]) for a, b, tag in spans(text, (0, sender_end) if sender_end is not None else None))


PERIOD_OPTIONS = tuple((label, value) for label, value in SystemStatus.PERIODS.items()) + (("Custom...", None),)

def report_lines(data, period, user_mode=False, user_label='All users'):
    counts, repeated, senders, occurrences, timeline, skipped, notice, failed, targets = data
    levels = SystemStatus.LEVELS
    rows = []
    def line(text="", level=None, target=None):
        rows.append((clean(text), level, targets.get(target)))
    line(f"{period} | {sum(counts.values()):,} entries")
    line()
    line("JOURNAL PRIORITIES")
    for p, name in enumerate(levels):
        line(f"{name:8} {counts[p]:>10,}", p, ("priority", p))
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
    if user_mode:
        line("USER: " + user_label + " (journal UID filter)")
        line()
    line("CURRENT FAILED USER UNITS" if user_mode else "CURRENT FAILED SYSTEM UNITS")
    for entry in (failed or "No failed units reported.").splitlines():
        line(entry, 3 if failed else None)
    line()
    line("TOP 20 SOURCES BY SEVERITY AND COUNT")
    for (p, sender), count in senders.most_common(20):
        line(f"{count:>8,}  {levels[p]:6}  {sender}", p, ("source", p, sender))
    line()
    line("TOP 30 REPEATED MESSAGES: EMERG / ALERT / CRIT / ERROR / WARN (local time)")
    # Severity first, then frequency, then newest last occurrence.
    ranked = sorted(repeated.items(), key=lambda item: (
        item[0][0], -item[1], -occurrences.get(item[0], (0, 0))[1]))
    for (p, sender, msg), count in ranked[:30]:
        line(f"{count:>8,}  {levels[p]:6}  {sender}: {msg.replace(chr(10), ' / ')}", p, ("message", p, sender, msg))
        line(" " * 18 + SystemStatus.format_occurrence(occurrences.get((p, sender, msg))), p, ("message", p, sender, msg))
    line()
    line("Counts describe accessible journal entries, not unique faults or a health verdict.")
    if skipped:
        line(f"Skipped unreadable records: {skipped}", 4)
    for entry in notice.splitlines():
        line(entry, 4)
    return rows

def show(win, palette, put, fill, choice_menu, time_input, namespace='Default',
         initial_rows=(), initial_selected=0, paint_entry=None, unit_info=None, user_mode=False, graph_mode=False, units=(), boot='All'):
    """Split report and journal context; return the selected context on exit."""
    period_index = 2
    period = PERIOD_OPTIONS[period_index][0]
    custom = None
    result = queue.Queue()
    context_result = queue.Queue()
    busy = False
    loading_context = False
    rows = []
    selected = top = offset = 0
    title = "User Status" if user_mode else "System Status"
    graph_data = None
    graph_index = 0
    graph_group = None
    graph_hits = []
    user_uid = None
    user_label = "All users"
    journal_rows = () if user_mode else initial_rows
    journal_selected = 0 if user_mode else initial_selected
    journal_top = journal_offset = 0
    target_cursor = None
    focus = "status"
    note = ""
    journal_note = "Enter on report row to jump" if user_mode else "Current journal | Enter on report row to jump"
    request_id = 0
    # Enable clicks in this split view only; restore main journal mouse mode on exit.
    mouse_enabled = False
    previous_mouse = None
    try:
        available, previous_mouse = curses.mousemask(curses.ALL_MOUSE_EVENTS)
        mouse_enabled = bool(available)
    except curses.error:
        pass

    def exit_position():
        if not target_cursor or not journal_rows:
            return None
        index = max(0, min(journal_selected, len(journal_rows)-1))
        return journal_rows, index, journal_offset, title

    def start_scan():
        nonlocal busy, note, rows, top, offset, selected, graph_data, graph_index
        if busy:
            return
        busy = True
        graph_data = None
        graph_index = 0
        note = "Scanning " + period + "..."
        rows, top, offset, selected = [], 0, 0, 0
        selected_period, selected_custom, selected_uid = period, custom, user_uid
        selected_units = units if graph_mode and not user_mode else ()
        def worker():
            try:
                data = SystemStatus.scan(None, selected_period, namespace, selected_custom, user_mode, selected_uid, selected_units, boot)
                result.put((data, None))
            except Exception as exc:
                result.put((None, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def jump_to(index):
        nonlocal journal_rows, journal_selected, journal_top, journal_offset
        nonlocal target_cursor, journal_note, loading_context, request_id
        if not (0 <= index < len(rows)) or not rows[index][2]:
            note_text = "Select a priority, source or repeated message with entries"
            journal_note = note_text
            return
        jump_target(rows[index][2])

    def jump_target(target):
        nonlocal journal_rows, journal_selected, journal_top, journal_offset
        nonlocal target_cursor, journal_note, loading_context, request_id
        stamp, cursor = target
        request_id += 1
        generation = request_id
        # Reuse the main journal or previous context when the exact entry is present.
        for candidates in (journal_rows,) if user_mode else (journal_rows, initial_rows):
            found = next((i for i, row in enumerate(candidates) if row.cursor == cursor), None)
            if found is not None:
                journal_rows, journal_selected = candidates, found
                journal_top = max(0, found-3)
                journal_offset = 0
                target_cursor = cursor
                loading_context = False
                journal_note = "First occurrence | " + datetime.datetime.fromtimestamp(stamp/1e6).strftime("%Y-%m-%d %H:%M:%S")
                return
        loading_context = True
        selected_uid = user_uid
        journal_note = "Loading journal context..."
        def worker():
            try:
                entries, index = read_context(cursor, namespace, user_mode=user_mode, user_uid=selected_uid, boot=boot)
                context_result.put((generation, entries, index, cursor, stamp, None))
            except Exception as exc:
                context_result.put((generation, None, None, cursor, stamp, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def jump_graph(first, last, group, mouse=False):
        nonlocal graph_index, graph_group, journal_note
        found = (graph_view.click_target if mouse else graph_view.target)(graph_data, first, last, group)
        if found is None:
            graph_index, graph_group = first, group
            journal_note = "No matching cursor in this interval (F9 Scan to refresh)"
        else:
            target, graph_index, graph_group = found
            jump_target(target)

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
                        rows = [(clean(error), 3, None)]
                        note = "Scan failed"
                    else:
                        graph_data = data
                        graph_index = 0
                        rows = report_lines(data, period, user_mode, user_label)
                        note = "Ready"
            while True:
                try:
                    generation, entries, index, cursor, stamp, error = context_result.get_nowait()
                except queue.Empty:
                    break
                if generation != request_id:
                    continue
                loading_context = False
                if error:
                    journal_note = "Jump failed: " + clean(error)
                else:
                    journal_rows, journal_selected = entries, index
                    journal_top, journal_offset = max(0, index-3), 0
                    target_cursor = cursor
                    journal_note = "First occurrence | " + datetime.datetime.fromtimestamp(stamp/1e6).strftime("%Y-%m-%d %H:%M:%S")
            h, w = win.getmaxyx()
            win.erase()
            if h < 12 or w < 30:
                put(win, 0, 0, "Resize terminal for split view | Esc Back")
                win.refresh()
                key = win.getch()
                if key in (27, ord("q"), curses.KEY_F1):
                    return exit_position()
                continue
            split = (h-2)//2
            page = split-1
            journal_page = h-2-(split+2)
            selected = max(0, min(selected, len(rows)-1))
            top = max(0, min(top, max(0, len(rows)-page)))
            if selected < top:
                top = selected
            elif selected >= top+page:
                top = selected-page+1
            journal_selected = max(0, min(journal_selected, len(journal_rows)-1))
            journal_top = max(0, min(journal_top, max(0, len(journal_rows)-journal_page)))
            if journal_selected < journal_top:
                journal_top = journal_selected
            elif journal_selected >= journal_top+journal_page:
                journal_top = journal_selected-journal_page+1
            status_bar = palette.get("namespace_active", palette["bar"]) if focus == "status" else palette["bar"]
            fill(win, 0, status_bar)
            unit_label = (" | Unit: " + (units[0] if len(units) == 1 else f"{len(units)} selected")) if graph_mode and units and not user_mode else ""
            put(win, 0, 0, ("[>] " if focus == "status" else "    ") + (title + " Graph" if graph_mode else title) + " | " + namespace + " | " + (user_label + " | " if user_mode else "") + period + " | Boot: " + boot + " | " + note + unit_label, status_bar)
            if graph_mode:
                graph_hits = graph_view.draw(win, palette, put, split, graph_data, graph_index, graph_group, focus == "status")
            else:
                for y, (line, level, target) in enumerate(rows[top:top+page], 1):
                    index = top+y-1
                    selection = curses.A_REVERSE if selected == index else 0
                    prefix = "> " if target else "  "
                    text = prefix + line
                    urgent = isinstance(level, int) and level < 3
                    base = palette.get("zero"+str(level), 0) if urgent else palette.get(level, 0)
                    attr = base | selection
                    if line.startswith(("JOURNAL ", "CURRENT FAILED ", "TOP 20 ", "TOP 30 ")):
                        attr |= curses.A_BOLD
                    if selection:
                        fill(win, y, selection)
                    # Protect the priority label and count from generic syntax rules.
                    summary = re.fullmatch(r"(EMERG|ALERT|CRIT|ERROR|WARN|NOTICE|INFO|DEBUG)\s+([\d,]+)", line)
                    match = re.match(r"^\s*\d[\d,]*\s+(EMERG|ALERT|CRIT|ERROR|WARN|NOTICE|INFO|DEBUG)\s+", line)
                    if summary and urgent:
                        attr = palette.get(level, base) | (curses.A_UNDERLINE if selection else 0)
                    put(win, y, 0, text, attr, offset)
                    if match:
                        if urgent:
                            left = len(prefix) + match.start(1)
                            right = len(prefix) + match.end(1)
                            if right > offset:
                                put(win, y, max(0, left-offset), text[left:right],
                                    palette.get(level, base) | (curses.A_UNDERLINE if selection else 0),
                                    max(0, offset-left))
                        start = len(prefix) + match.end()
                        body = text[start:]
                        sender_end = body.find(": ")
                        if sender_end < 0:
                            sender_end = len(body)
                    elif not summary:
                        start = len(prefix)
                        body = line
                        sender_end = None
                    else:
                        continue
                    for a, b, tag, left, right in report_spans(body, sender_end):
                        left += start
                        right += start
                        if right <= offset or left >= offset+w-1:
                            continue
                        put(win, y, max(0, left-offset), body[a:b],
                            palette.get(tag, base) | selection, max(0, offset-left))
            journal_bar = palette.get("namespace_active", palette["bar"]) if focus == "journal" else palette["bar"]
            fill(win, split, journal_bar)
            put(win, split, 0, ("[>] " if focus == "journal" else "    ") + "Journal | " + journal_note, journal_bar)
            put(win, split+1, 0, "Boot".ljust(BOOT_WIDTH) + "Date / Time          Level   Unit / Process: Message", curses.A_BOLD, journal_offset)
            for y, entry in enumerate(journal_rows[journal_top:journal_top+journal_page], split+2):
                index = journal_top+y-(split+2)
                selected_row = index == journal_selected
                marked = bool(target_cursor and entry.cursor == target_cursor)
                if paint_entry:
                    paint_entry(win, y, entry, palette, selected_row, journal_offset, marked=marked)
                else:
                    put(win, y, 0, entry.line, palette.get(entry.priority, 0), journal_offset)
            put(win, h-2, 0, f"Focus: {focus} | Mouse: {'ON' if mouse_enabled else 'OFF'} | Status {selected+1 if rows else 0}/{len(rows)} | Journal {journal_selected+1 if journal_rows else 0}/{len(journal_rows)}", curses.A_BOLD)
            draw_shortcuts(win, h-1, palette, put, fill,
                           [("F2", "Period")] + ([("F3", "User")] if user_mode else []) + [("F5", "Copy"), ("F9", "Scan"), ("G", "Report" if graph_mode else "Graph"), ("Tab", "Focus"), ("Enter", "Jump" if user_mode else "Jump/Unit"), ("m", "Mouse"), ("Esc", "Back")])
            win.refresh()
            win.timeout(200 if busy or loading_context else -1)
            key = win.getch()
            win.timeout(-1)
            if key in (27, ord("q"), curses.KEY_F1):
                return exit_position()
            if key == ord("G"):
                # Filtered graph and namespace-wide report need different scans.
                if busy and units and not user_mode:
                    continue
                graph_mode = not graph_mode
                focus = "status"
                if units and not user_mode:
                    start_scan()
            elif key == ord("m"):
                try:
                    available, _ = curses.mousemask(0 if mouse_enabled else curses.ALL_MOUSE_EVENTS)
                    mouse_enabled = bool(available)
                except curses.error:
                    pass
            elif key == 9:
                focus = "journal" if focus == "status" else "status"
            elif key in (10, 13, curses.KEY_ENTER):
                if focus == "status":
                    if graph_mode:
                        jump_graph(graph_index, graph_index+1, graph_group)
                    else:
                        jump_to(selected)
                elif not user_mode and unit_info and journal_rows and journal_rows[journal_selected].unit:
                    unit_info(journal_rows[journal_selected].unit)
                else:
                    journal_note = "User unit actions not available" if user_mode else "No systemd unit associated with this entry"
            elif key == curses.KEY_F2 and not busy:
                chosen = choice_menu(win, period_index, palette, PERIOD_OPTIONS,
                                     title + " - Period", curses.KEY_F2, "Select scan period")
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
            elif key == curses.KEY_F3 and user_mode and not busy:
                accounts = discover_users(None, namespace)
                options = [("All users", None)] + [(f"{name} ({uid})", uid) for uid, name in accounts.items()]
                current = next((i for i, (_, uid) in enumerate(options) if uid == user_uid), 0)
                chosen = choice_menu(win, current, palette, options, "User Status - User",
                                     curses.KEY_F3, "Select journal UID")
                if chosen is not None:
                    user_label, user_uid = options[chosen]
                    request_id += 1
                    loading_context = False
                    journal_rows = ()
                    journal_selected = journal_top = journal_offset = 0
                    target_cursor = None
                    journal_note = "Enter on report row to jump"
                    start_scan()
            elif key in (curses.KEY_F9, ord("r")):
                start_scan()
            elif key in (curses.KEY_F5, ord("c")):
                if focus == "status" and rows:
                    note = copy_lines(text for text, _, _ in rows)
                elif journal_rows:
                    journal_note = copy_lines([journal_rows[journal_selected].line])
            elif graph_mode and focus == "status" and key in (curses.KEY_LEFT, curses.KEY_RIGHT, curses.KEY_UP, curses.KEY_DOWN, curses.KEY_HOME, curses.KEY_END):
                if graph_data is not None:
                    n = len(graph_data[4][3])
                    if key in (curses.KEY_UP, curses.KEY_DOWN):
                        groups = (None, 3, 4, "boot")
                        graph_group = groups[(groups.index(graph_group)+(1 if key == curses.KEY_DOWN else -1))%len(groups)]
                    else:
                        graph_index = {curses.KEY_LEFT: max(0, graph_index-1), curses.KEY_RIGHT: min(n-1, graph_index+1), curses.KEY_HOME: 0, curses.KEY_END: n-1}[key]
            elif key in (curses.KEY_UP, curses.KEY_DOWN, curses.KEY_PPAGE, curses.KEY_NPAGE,
                         curses.KEY_HOME, curses.KEY_END):
                if focus == "status":
                    selected = {curses.KEY_UP: selected-1, curses.KEY_DOWN: selected+1,
                                curses.KEY_PPAGE: selected-page, curses.KEY_NPAGE: selected+page,
                                curses.KEY_HOME: 0, curses.KEY_END: len(rows)-1}[key]
                else:
                    journal_selected = {curses.KEY_UP: journal_selected-1, curses.KEY_DOWN: journal_selected+1,
                                        curses.KEY_PPAGE: journal_selected-journal_page, curses.KEY_NPAGE: journal_selected+journal_page,
                                        curses.KEY_HOME: 0, curses.KEY_END: len(journal_rows)-1}[key]
            elif key in (curses.KEY_LEFT, curses.KEY_RIGHT):
                delta = -8 if key == curses.KEY_LEFT else 8
                if focus == "status":
                    offset = max(0, offset+delta)
                else:
                    journal_offset = max(0, journal_offset+delta)
            elif key == curses.KEY_MOUSE:
                try:
                    _, mx, my, _, buttons = curses.getmouse()
                    if buttons & (curses.BUTTON1_PRESSED | curses.BUTTON1_CLICKED):
                        if 0 <= my < split:
                            focus = "status"
                            if graph_mode:
                                hit = next((item for item in graph_hits if item[0]<=my<item[1] and item[2]<=mx<item[3] and item[6] is not None), None)
                                if hit is None:
                                    hit = next((item for item in graph_hits if item[0]<=my<item[1] and item[2]<=mx<item[3]), None)
                                if hit:
                                    jump_graph(hit[4],hit[5],hit[6], mouse=True)
                            elif 1 <= my and top+my-1 < len(rows):
                                selected = top+my-1
                                if rows[selected][2]:
                                    jump_to(selected)
                        elif split <= my < h-2:
                            focus = "journal"
                            if split+2 <= my and journal_top+my-split-2 < len(journal_rows):
                                journal_selected = journal_top+my-split-2
                    elif buttons & (getattr(curses, "BUTTON4_PRESSED", 0) | getattr(curses, "BUTTON5_PRESSED", 0)):
                        delta = -3 if buttons & getattr(curses, "BUTTON4_PRESSED", 0) else 3
                        if my < split:
                            focus = "status"
                            selected += delta
                        elif my < h-2:
                            focus = "journal"
                            journal_selected += delta
                except curses.error:
                    pass
    finally:
        win.timeout(-1)
        if previous_mouse is not None:
            try:
                curses.mousemask(previous_mouse)
            except curses.error:
                pass
