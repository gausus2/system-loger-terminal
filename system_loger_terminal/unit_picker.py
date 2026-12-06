"""System unit discovery adapted from GUI stable-0.1.33 (GPL-3.0)."""
import curses
import re
import subprocess
import threading
import queue
from . import Remote
from .footer import draw_shortcuts

def discover_units(source, namespace, connection=None, user_uid=None):
    """Combine installed, loaded and historical journal unit names."""
    found = {}
    if source == "File":
        return {}
    manager = ["systemctl", "--full"] + (["--user"] if source == "User" else [])
    journal = ["journalctl", "--no-pager", "--quiet"]
    if source != "User":
        journal.append("--system")
    elif user_uid is not None:
        journal.append("_UID=" + str(user_uid))
    if namespace != "Default":
        journal.append("--namespace=" + namespace)
    commands = [
        manager + ["list-unit-files", "--no-legend", "--no-pager"],
        manager + ["list-units", "--all", "--plain", "--no-legend", "--no-pager"],
    ]
    fields = ("_SYSTEMD_UNIT", "UNIT", "OBJECT_SYSTEMD_UNIT")
    commands += [journal + ["--field=" + field] for field in fields]
    for cmd in commands:
        try:
            run = Remote.run(connection, cmd, timeout=12 if connection else 5)
            if run.returncode:
                continue
            for line in run.stdout.splitlines():
                parts = line.split()
                if parts and re.fullmatch(r"[^/\s]+\.[a-z][a-z0-9-]*", parts[0]):
                    states = found.setdefault(parts[0], {})
                    if "list-unit-files" in cmd and len(parts) >= 2:
                        states["enabled"] = parts[1]
                    elif "list-units" in cmd and len(parts) >= 4:
                        states["active"] = parts[2]
                        states["sub"] = parts[3]
        except (OSError, subprocess.TimeoutExpired):
            continue
    return dict(sorted(found.items(), key=lambda item: (not item[0].endswith(".service"), item[0].casefold())))



def show(win, palette, put, fill, namespace, current):
    result = queue.Queue()
    def worker():
        try:
            result.put((discover_units("System", namespace), ""))
        except Exception as exc:
            result.put(({}, str(exc)))
    threading.Thread(target=worker, daemon=True).start()
    names, chosen, query = {}, set(current), ""
    selected = top = 0
    busy = True
    note = ""
    previous_mouse = None
    try:
        _, previous_mouse = curses.mousemask(curses.ALL_MOUSE_EVENTS)
    except curses.error:
        pass

    def label(name):
        state = names.get(name, {})
        active = state.get("active")
        runtime = "failed" if active == "failed" else state.get("sub") or active
        status = " / ".join(x for x in (state.get("enabled"), runtime) if x)
        return name + "  [" + (status or "unknown") + "]"

    def sort_key(name):
        state = names.get(name, {})
        failed = state.get("active") == "failed" or state.get("sub") == "failed"
        enabled = state.get("enabled") in ("enabled", "enabled-runtime")
        return (0 if failed else 1 if enabled else 2, not name.endswith(".service"), name.casefold())

    def toggle(name):
        if name is None:
            chosen.clear()
        elif name in chosen:
            chosen.remove(name)
        else:
            chosen.add(name)

    try:
        while True:
            if busy:
                try:
                    names, note = result.get_nowait()
                    busy = False
                    for name in chosen:
                        names.setdefault(name, {})
                except queue.Empty:
                    pass
            needle = query.strip().casefold()
            matches = sorted((name for name in names if not needle or needle == "all" or needle in label(name).casefold()), key=sort_key)
            options = [None] + matches
            h, w = win.getmaxyx()
            page = max(1, h-5)
            selected = max(0, min(selected, len(options)-1))
            top = max(0, min(top, max(0,len(options)-page)))
            if selected < top:
                top = selected
            elif selected >= top+page:
                top = selected-page+1
            win.erase()
            fill(win,0,palette["bar"])
            put(win,0,0,"Unit filter | Namespace: "+namespace,palette["bar"])
            put(win,1,0,"Search: "+query+("_" if not busy else "  Loading units..."),palette.get("context_label",curses.A_BOLD))
            for y,index in enumerate(range(top,min(len(options),top+page)),2):
                name = options[index]
                active = (name is None and not chosen) or name in chosen
                state = names.get(name,{})
                attr = palette.get(3,0) if state.get("active")=="failed" or state.get("sub")=="failed" else palette.get("success",0) if state.get("enabled") in ("enabled","enabled-runtime") else 0
                if index == selected:
                    attr |= curses.A_REVERSE
                    fill(win,y,curses.A_REVERSE)
                put(win,y,0,("[x] " if active else "[ ] ")+("All units" if name is None else label(name)),attr)
            put(win,h-3,0,f"Selected: {len(chosen)} | Matches: {len(matches)} | "+note,palette.get("timestamp",0))
            put(win,h-2,0,"Type to search | Space: toggle | Enter: apply | F2: clear selection",palette.get("help_key",0))
            draw_shortcuts(win,h-1,palette,put,fill,[("F2","All"),("F5","Apply"),("Esc","Cancel")])
            win.refresh()
            win.timeout(200 if busy else -1)
            key = win.getch()
            if key in (27,curses.KEY_F10):
                return None
            if key in (-1,curses.KEY_RESIZE) or busy:
                continue
            if key in (curses.KEY_F5,10,13,curses.KEY_ENTER):
                if key != curses.KEY_F5 and not chosen and options[selected] is not None:
                    chosen.add(options[selected])
                return tuple(sorted(chosen,key=str.casefold))
            if key == curses.KEY_F2:
                chosen.clear()
                selected = top = 0
            elif key == ord(" "):
                toggle(options[selected])
            elif key in (curses.KEY_UP,curses.KEY_DOWN,curses.KEY_PPAGE,curses.KEY_NPAGE,curses.KEY_HOME,curses.KEY_END):
                selected = {curses.KEY_UP:selected-1,curses.KEY_DOWN:selected+1,curses.KEY_PPAGE:selected-page,curses.KEY_NPAGE:selected+page,curses.KEY_HOME:0,curses.KEY_END:len(options)-1}[key]
            elif key in (8,127,curses.KEY_BACKSPACE):
                query = query[:-1]
                selected = top = 0
            elif key == 21:
                query = ""
                selected = top = 0
            elif key == curses.KEY_MOUSE:
                try:
                    _,mx,my,_,buttons = curses.getmouse()
                    if buttons & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
                        if 2 <= my < 2+page and top+my-2 < len(options):
                            selected = top+my-2
                            toggle(options[selected])
                    elif buttons & getattr(curses,"BUTTON4_PRESSED",0):
                        selected -= 3
                    elif buttons & getattr(curses,"BUTTON5_PRESSED",0):
                        selected += 3
                except curses.error:
                    pass
            elif 33 <= key <= 126:
                query += chr(key)
                selected = top = 0
    finally:
        win.timeout(-1)
        if previous_mouse is not None:
            try:
                curses.mousemask(previous_mouse)
            except curses.error:
                pass
