"""Terminal priority colors; preserve the user's terminal background."""
import curses

def init():
    if not curses.has_colors():
        return {}
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    result = {}
    for priority, color in enumerate((curses.COLOR_RED, curses.COLOR_RED, curses.COLOR_RED,
                                      curses.COLOR_RED, curses.COLOR_YELLOW, curses.COLOR_CYAN,
                                      curses.COLOR_WHITE, curses.COLOR_WHITE)):
        if priority + 1 < curses.COLOR_PAIRS:
            try:
                curses.init_pair(priority + 1, color, bg)
                result[priority] = curses.color_pair(priority + 1)
            except curses.error:
                pass
    # INFO and DEBUG use the terminal's ordinary foreground.
    result[6] = curses.A_NORMAL
    result[7] = curses.A_DIM
    return result
