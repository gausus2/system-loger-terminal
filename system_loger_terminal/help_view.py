"""Responsive keyboard reference using the main terminal palette."""
import curses
import textwrap
from . import __version__
from .footer import draw_shortcuts
from .clipboard import copy_lines

README_URL = "https://github.com/gausus2/system-loger-terminal#readme"

SECTIONS = (
    ("JOURNAL NAVIGATION", (
        ("Up / Down", "Select journal line"),
        ("Left / Right", "Horizontal scroll"),
        ("PgUp / PgDn", "Scroll one page"),
        ("Home / End", "First / last line"),
    )),
    ("PRIORITY NAVIGATION", (
        ("e / E", "Next / previous EMERG, ALERT, CRIT or ERROR"),
        ("w / W", "Next / previous warning"),
        ("n / N", "Next / previous notice"),
    )),
    ("SEARCH & SELECTION", (
        ("F7 / Ctrl+F", "Inline regex search (smart case)"),
        ("f / F", "Next / previous match (wrap)"),
        ("Space", "Toggle line mark"),
        ("Shift+Up/Down", "Mark range"),
        ("Esc", "Clear marks, search, then unit filter"),
        ("F5 / c", "Copy complete marked lines"),
    )),
    ("MOUSE & CLIPBOARD", (
        ("m", "Toggle mouse capture (default OFF)"),
        ("Mouse OFF", "Native text selection and copy"),
        ("Mouse ON", "Wheel, line marks and buttons"),
        ("Shift+Drag", "Native selection with capture ON"),
    )),
    ("FUNCTION KEYS", (
        ("F1", "Main menu"),
        ("F2", "First / Last / All (default All)"),
        ("F3", "Priority threshold; INFO/DEBUG exact"),
        ("F4", "Exact priority filter; All clears"),
        ("F5", "Copy selection"),
        ("F6", "Since / Between time"),
        ("F7", "Regex search"),
        ("F8", "Follow every 5 seconds"),
        ("F9 / r", "Refresh"),
        ("F10 / q", "Quit"),
    )),
    ("STATUS & SYSTEMD", (
        ("Shift+S", "System Status"),
        ("Shift+Y", "User Status"),
        ("Shift+U", "Select units (search / multi-select)"),
        ("Shift+B", "Boot: All / 0 / -1 / -2 / -3 (default 0)"),
        ("Shift+G", "Journal graph / report toggle"),
        ("Graph: arrows", "Select interval / severity"),
        ("Graph: Enter", "Jump to matching journal entry"),
        ("Tab / s", "Namespace dropdown"),
        ("Enter", "Unit Info from journal"),
        ("Status: Tab", "Switch active pane"),
        ("Status: Enter", "Jump to first occurrence"),
        ("Status: Esc", "Return to journal position"),
        ("Status: F2", "Select period"),
        ("User: F3", "Select user"),
        ("Status: F9", "Scan again"),
    )),
    ("UNIT INFO", (
        ("F2", "Switch status / unit journal"),
        ("F3", "Edit drop-in"),
        ("F4", "Full Edit"),
        ("F6", "Restart Unit"),
        ("y / N", "Confirm / cancel service action"),
        ("F5 / F9", "Copy all / refresh"),
        ("Esc", "Back"),
    )),
)

def column(sections, width):
    """Build wrapped text and style spans once per layout."""
    rows = []
    key_width = min(16, max(10, width//3))
    for title, items in sections:
        rows.append((title[:width].ljust(width), "heading", ""))
        for key, description in items:
            if len(key) >= key_width or width-key_width < 12:
                rows.append((key, "key", ""))
                for part in textwrap.wrap(description, max(1, width-2)):
                    rows.append(("  "+part, "text", ""))
            else:
                parts = textwrap.wrap(description, max(1, width-key_width)) or [""]
                rows.append((key.ljust(key_width), "key", parts[0]))
                rows.extend((" "*key_width, "text", part) for part in parts[1:])
        rows.append(("", "text", ""))
    return rows

def show(win, palette, put, fill):
    top = 0
    previous_width = None
    columns = []
    while True:
        h, w = win.getmaxyx()
        win.erase()
        if h < 5 or w < 22:
            put(win, 0, 0, "Resize terminal | Esc Back")
            win.refresh()
            if win.getch() in (27, ord("q"), curses.KEY_F1):
                return
            continue
        if w != previous_width:
            if w >= 100:
                width = (w-4)//2
                columns = [(0, column(SECTIONS[:4], width)),
                           (width+3, column(SECTIONS[4:], width))]
            else:
                columns = [(0, column(SECTIONS, w-1))]
            previous_width = w
        total = max(len(rows) for _, rows in columns)
        page = max(1, h-4)
        top = max(0, min(top, max(0, total-page)))
        fill(win, 0, palette["bar"])
        put(win, 0, 0, "System Loger Terminal | Help & Keyboard Shortcuts", palette["bar"])
        for x, rows in columns:
            for y, (left, style, right) in enumerate(rows[top:top+page], 1):
                if style == "heading":
                    attr = palette.get("help_heading", curses.A_BOLD)
                elif style == "key":
                    attr = palette.get("help_key", curses.A_BOLD)
                else:
                    attr = palette.get("help_text", 0)
                put(win, y, x, left, attr)
                if right:
                    put(win, y, x+len(left), right, palette.get("help_text", 0))
        put(win, h-3, 0, README_URL, palette.get("ip",0))
        put(win, h-2, 0, f"Version {__version__} | GPL-3.0 | Rows {top+1}-{min(top+page,total)}/{total}", palette.get("timestamp", 0))
        draw_shortcuts(win, h-1, palette, put, fill,
                       [("Up/Down", "Scroll"), ("PgUp/PgDn", "Page"), ("F5", "Copy README URL"), ("Esc", "Back")])
        win.refresh()
        key = win.getch()
        if key in (27, ord("q"), curses.KEY_F1, curses.KEY_F10):
            return
        if key == curses.KEY_F5:
            copy_lines([README_URL])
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
            top = total-page
        elif key == curses.KEY_MOUSE:
            try:
                _, _, _, _, buttons = curses.getmouse()
                if buttons & getattr(curses, "BUTTON4_PRESSED", 0):
                    top -= 3
                elif buttons & getattr(curses, "BUTTON5_PRESSED", 0):
                    top += 3
            except curses.error:
                pass
