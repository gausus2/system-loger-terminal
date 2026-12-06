"""Map the GUI lnav palette to 256-color or basic ANSI terminals."""
import curses
from .LnavColors import PALETTE, IDENTIFIERS

def init():
    result = {"bar": curses.A_REVERSE, "function_key": curses.A_BOLD,
              "menu": curses.A_REVERSE, "selected": curses.A_REVERSE}
    if not curses.has_colors():
        for p in range(3):
            result[p] = curses.A_BOLD | (curses.A_REVERSE if p < 2 else 0)
            result["zero"+str(p)] = curses.A_BOLD
        return result
    curses.start_color()
    try:
        curses.use_default_colors()
        bg = -1
    except curses.error:
        bg = curses.COLOR_BLACK
    next_pair = 1
    def pair(fg, background=bg, fallback=0):
        nonlocal next_pair
        if next_pair >= curses.COLOR_PAIRS:
            return fallback
        try:
            curses.init_pair(next_pair, fg, background)
            attr = curses.color_pair(next_pair)
            next_pair += 1
            return attr
        except curses.error:
            return fallback

    # Closest xterm cube/grayscale color to the original GUI RGB.
    def nearest(hex_color, fallback):
        if curses.COLORS < 256:
            return fallback
        rgb = tuple(int(hex_color[i:i+2], 16) for i in (1, 3, 5))
        steps = (0, 95, 135, 175, 215, 255)
        candidates = [(16+36*r+6*g+b, (steps[r],steps[g],steps[b]))
                      for r in range(6) for g in range(6) for b in range(6)]
        candidates += [(232+i, (8+10*i,)*3) for i in range(24)]
        return min(candidates, key=lambda p: sum((a-b)**2 for a,b in zip(rgb,p[1])))[0]

    basic = {"timestamp": 7, "error": 1, "warning": 3, "success": 2,
             "ip": 6, "hex": 5, "path": 2, "quoted": 2, "key": 6,
             "number": 4, "pid": 5, "sql": 5, "xml": 3}
    # ANSI order is black, red, green, yellow, blue, magenta, cyan, white.
    for name, (dark, light) in PALETTE.items():
        result[name] = pair(nearest(dark, basic[name]))
    for i, (dark, light) in enumerate(IDENTIFIERS):
        result["id"+str(i)] = pair(nearest(dark, (3,4,2,5,6,7)[i]))
    # Distinct urgent priorities; zero counters use foreground only.
    result["zero0"] = result["error"] | curses.A_BOLD
    result["zero1"] = pair(nearest("#d060d0", 5)) | curses.A_BOLD
    result["zero2"] = pair(nearest("#ff69da", 5)) | curses.A_BOLD
    result[0] = pair(7, nearest("#a00020", 1), curses.A_REVERSE) | curses.A_BOLD
    result[1] = pair(7, nearest("#802080", 5), curses.A_REVERSE) | curses.A_BOLD
    result[2] = pair(7, nearest("#94365d", 5), curses.A_REVERSE) | curses.A_BOLD
    result[3] = result["error"] | curses.A_BOLD
    result[4] = result["warning"]
    result[5] = pair(nearest("#81c7ce", 6))
    result[6] = curses.A_NORMAL
    result[7] = curses.A_DIM
    result["bar"] = pair(7, 4, curses.A_REVERSE) | curses.A_BOLD
    # Midnight Commander-inspired function bar (separate from popup menus).
    footer_bg = nearest("#303030", curses.COLOR_BLACK)
    result["function_key"] = pair(nearest("#e8c46d", curses.COLOR_YELLOW), footer_bg, curses.A_BOLD)
    result["function_label"] = pair(nearest("#c0c0c0", curses.COLOR_WHITE), footer_bg)
    result["function_alt"] = pair(nearest("#c0c0c0", curses.COLOR_WHITE), nearest("#383838", curses.COLOR_BLACK))
    result["top_button"] = pair(nearest("#dddddd", curses.COLOR_WHITE), footer_bg, curses.A_BOLD) | curses.A_BOLD
    result["top_border"] = pair(nearest("#777777", curses.COLOR_WHITE), footer_bg)
    result["help_heading"] = pair(nearest("#79d88b", curses.COLOR_GREEN), footer_bg, curses.A_BOLD) | curses.A_BOLD
    result["help_key"] = pair(nearest("#e8c46d", curses.COLOR_YELLOW)) | curses.A_BOLD
    result["help_text"] = pair(nearest("#c0c0c0", curses.COLOR_WHITE))
    result["context_label"] = pair(nearest("#81c7ce", curses.COLOR_CYAN)) | curses.A_BOLD
    result["context_value"] = pair(nearest("#79d88b", curses.COLOR_GREEN)) | curses.A_BOLD
    # Log key=value field names must not inherit the function-key background.
    result["key"] = curses.A_NORMAL
    result["menu"] = pair(0, 6, curses.A_REVERSE)
    result["selected"] = curses.A_REVERSE
    # Dedicated namespace control, independent of the function-key palette.
    green = nearest("#79d88b", curses.COLOR_GREEN)
    black = 16 if curses.COLORS >= 256 else curses.COLOR_BLACK
    result["namespace"] = pair(green, black, curses.A_BOLD)
    # Avoid A_BOLD: some terminals brighten ANSI black into gray or white.
    result["namespace_active"] = pair(black, green, curses.A_REVERSE)
    result["namespace_item"] = pair(curses.COLOR_WHITE, curses.COLOR_BLACK)
    # Grayscale pulse with contrasting text; no changes to syntax colors.
    shades = (("#000000", 7, 0), ("#444444", 7, 0),
              ("#888888", 0, 7), ("#ffffff", 0, 7))
    for i, (shade, fg, fallback_bg) in enumerate(shades):
        result["search"+str(i)] = pair(fg, nearest(shade, fallback_bg),
                                       curses.A_REVERSE if i >= 2 else curses.A_NORMAL)
    # After the pulse, retain only white text on the normal background.
    result["search4"] = pair(7, bg, curses.A_NORMAL)
    result["search_off"] = result["search4"]
    result["marked"] = pair(0, nearest("#72bfc5", 6), curses.A_REVERSE | curses.A_BOLD)
    return result
