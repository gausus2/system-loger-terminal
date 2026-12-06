"""Unit status, journal and explicit service editing, adapted from the GUI."""
import curses
import json
import os
import re
import shlex
import subprocess
import queue
import threading
from . import Remote
from .clipboard import copy_lines
from .footer import draw_shortcuts
from .journal import clean, parse_entry, boot_labels, BOOT_WIDTH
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
    labels = boot_labels(namespace)
    with Remote.stream(None, cmd, timeout=120) as (lines, state):
        for line in lines:
            try:
                entry = parse_entry(json.loads(line), labels)
                rows.append((entry.line, entry.priority))
            except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
                continue
    return rows, clean(state.get("stderr", "")) or f"{len(rows):,} entries"

def editable_service(unit):
    return bool(re.fullmatch(r"[A-Za-z0-9_:@.\\-]+\.service", unit or "")) and not unit.startswith("-")


def service_action(win, unit, action):
    """Run an explicit service action interactively; sudo handles authentication."""
    if not editable_service(unit):
        return "Action available for service units only"
    commands = {"edit": ["edit"], "full": ["edit", "--full"], "restart": ["restart"]}
    cmd = ["systemctl"] + commands[action]
    cmd += ["--", unit]
    if os.geteuid() != 0:
        cmd.insert(0, "sudo")
    # Save curses settings and restore normal terminal mode before invoking sudo.
    curses.def_prog_mode()
    curses.endwin()
    try:
        print("\n" + shlex.join(cmd), flush=True)
        try:
            rc = subprocess.call(cmd)
        except KeyboardInterrupt:
            rc = 130
        except OSError as exc:
            print(str(exc), flush=True)
            rc = 1
        if rc != 0:
            print(f"Command exited with code {rc}.", flush=True)
            try:
                input("Press Enter to return to System Loger Terminal...")
            except (EOFError, KeyboardInterrupt):
                pass
        return f"{action.capitalize()} command exit: {rc}"
    finally:
        curses.reset_prog_mode()
        win.keypad(True)
        win.clearok(True)
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        win.refresh()


def show(win, palette, put, fill, syntax, cell_width, unit, namespace='Default'):
    """Open current unit status; F2 switches to all retained unit messages."""
    journal = False
    rows = []
    note = ""
    results = queue.Queue()
    busy = False
    top = offset = 0
    edit_allowed = editable_service(unit)
    confirm = None
    edit_note = ""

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
                    if edit_note:
                        note = edit_note + " | " + note
                        edit_note = ""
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
                    if journal and a < BOOT_WIDTH:
                        continue
                    left = cell_width(line[:a])
                    right = left + cell_width(line[a:b])
                    if right > offset and left < offset+w-1:
                        put(win, y, max(0, left-offset), line[a:b], palette.get(style, base), max(0, offset-left))
                if journal and offset < BOOT_WIDTH:
                    put(win, y, 0, line[:BOOT_WIDTH], palette.get("success", 0), offset)
            if confirm is not None:
                action = {"edit": "Edit", "full": "Full Edit", "restart": "Restart"}[confirm]
                warning = "May interrupt service" if confirm == "restart" else "Modifies configuration"
                put(win, h-2, 0, f"{action} {unit}? {warning}. y/N", palette.get("warning", curses.A_BOLD))
            else:
                put(win, h-2, 0, f"{note} | {top+1 if rows else 0}/{len(rows)}", curses.A_BOLD)
            shortcuts = [("F2", "Unit Status" if journal else "Unit Journal")]
            if edit_allowed:
                shortcuts.extend([("F3", "Edit"), ("F4", "Full Edit")])
            shortcuts.append(("F5", "Copy all"))
            if edit_allowed:
                shortcuts.append(("F6", "Restart Unit"))
            shortcuts.extend([("F9", "Refresh"), ("Esc", "Back")])
            draw_shortcuts(win, h-1, palette, put, fill, shortcuts)
            win.refresh()
            win.timeout(200 if busy else -1)
            key = win.getch()
            win.timeout(-1)
            if confirm is not None:
                if key in (ord("y"), ord("Y")):
                    action = confirm
                    confirm = None
                    edit_note = service_action(win, unit, action)
                    load()
                elif key in (27, ord("n"), ord("N"), 10, 13, curses.KEY_ENTER):
                    confirm = None
                continue
            if key in (27, ord("q"), curses.KEY_F10):
                return
            if edit_allowed and not busy and key in (curses.KEY_F3, curses.KEY_F4, curses.KEY_F6):
                confirm = {curses.KEY_F3: "edit", curses.KEY_F4: "full", curses.KEY_F6: "restart"}[key]
                continue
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
