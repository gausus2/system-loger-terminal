"""Shared compact function bar for detail views."""
import curses

def draw_shortcuts(win, y, palette, put, fill, shortcuts):
    """Compact MC-style footer with yellow keys and gray labels."""
    label_attr = palette.get("function_label", palette["menu"])
    key_attr = palette.get("function_key", curses.A_BOLD)
    fill(win, y, label_attr)
    x = 0
    for key, label in shortcuts:
        put(win, y, x, key, key_attr)
        x += len(key)
        put(win, y, x, " " + label + "  ", label_attr)
        x += len(label) + 3
