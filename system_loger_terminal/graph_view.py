"""Terminal stacked severity timeline with a separate boot strip."""
import curses
import datetime
import math

def stamp(value, fmt="%Y-%m-%d %H:%M:%S"):
    return datetime.datetime.fromtimestamp(value).strftime(fmt)

def draw(win, palette, put, height, data, selected, group, focused):
    """Draw graph in rows 1..height-1, returning mouse hit regions."""
    if data is None:
        put(win, 2, 1, "Waiting for journal scan...")
        return []
    _, _, _, _, timeline, _, _, _, targets = data
    start, end, step, bins, _, boots = timeline
    _, w = win.getmaxyx()
    if height < 9 or w < 30:
        put(win, 1, 0, "Resize terminal for graph (G returns to report)")
        return []
    left = 9
    width = w-left-2
    # Aggregate adjacent time buckets only when the terminal is narrow.
    n = len(bins)
    count = min(width, n)
    values = []
    for col in range(count):
        a = col*n//count
        b = (col+1)*n//count
        errors = sum(v for bin in bins[a:b] for (p, _, _), v in bin.items() if p <= 3)
        warns = sum(v for bin in bins[a:b] for (p, _, _), v in bin.items() if p == 4)
        boot = any(("graph", i, "boot") in targets for i in range(a,b))
        values.append((a,b,errors,warns,boot))
    peak = max(1, max((e+y for _,_,e,y,_ in values), default=0))
    bottom = height-5
    graph_h = bottom-2
    slot = width/count
    put(win, 1, 0, "Errors", palette.get(3,0))
    put(win, 1, 9, "Warnings", palette.get(4,0))
    put(win, 1, 20, "Boot (approx.)", palette.get("success",0))
    for y in (2, 2+graph_h//2, bottom):
        value = round(peak*(bottom-y)/max(1,graph_h))
        put(win,y,0,str(value).rjust(7),palette.get("timestamp",0))
        put(win,y,left,"-"*width,curses.A_DIM)
    hits = []
    for col,(a,b,e,warnings,boot) in enumerate(values):
        x1 = left+int(col*slot)
        x2 = left+int((col+1)*slot)
        bar = max(1,x2-x1-1)
        cells = min(graph_h, max(1, math.ceil((e+warnings)*graph_h/peak))) if e+warnings else 0
        # Both severities must remain visible even in very small bars.
        if e and warnings and graph_h >= 2:
            cells = max(2, cells)
        e_cells = min(cells, max(1,round(cells*e/(e+warnings)))) if e else 0
        if e and warnings and cells >= 2:
            e_cells = min(cells-1,e_cells)
        for k in range(cells):
            row = bottom-1-k
            level = 3 if k < e_cells else 4
            attr = palette.get(level,0)
            put(win,row,x1,"█"*bar,attr)
            hits.append((row,row+1,x1,x2,a,b,level))
        if boot:
            put(win,bottom+1,x1,"▲"*bar,palette.get("success",0))
            hits.append((bottom+1,bottom+2,x1,x2,a,b,"boot"))
        if a <= selected < b and focused:
            put(win,bottom,x1,"^"*bar,palette.get("function_key",curses.A_BOLD))
        # Clicking anywhere in a single-severity column selects that severity.
        fallback = 3 if e and not warnings else 4 if warnings and not e else None
        hits.append((2,bottom+1,x1,x2,a,b,fallback))
    put(win,bottom+1,0,"Boot",palette.get("success",0))
    first = stamp(start,"%d/%m %H:%M")
    last = stamp(end,"%d/%m %H:%M")
    put(win,bottom+2,left,first,palette.get("timestamp",0))
    put(win,bottom+2,max(left,w-len(last)-2),last,palette.get("timestamp",0))
    i = max(0,min(selected,n-1))
    e = sum(v for (p,_,_),v in bins[i].items() if p<=3)
    y = sum(v for (p,_,_),v in bins[i].items() if p==4)
    label = {3:"Errors",4:"Warnings","boot":"Boot",None:"Any error/warning"}[group]
    put(win,bottom+3,0,f"{stamp(start+i*step)} | {e} errors | {y} warnings | {label}",palette.get("timestamp",0))
    boot_times = [stamp(t,"%H:%M:%S") for t in boots if min(n-1,max(0,int((t-start)/step)))==i]
    put(win,bottom+4,0,"Boot (approx.): "+", ".join(boot_times) if boot_times else f"Bin {step}s | Left/Right: interval | Up/Down: series | Enter: jump",palette.get("success",0) if boot_times else 0)
    return hits

def target(data, first, last, group):
    if data is None:
        return None
    targets = data[-1]
    groups = (3,4) if group is None else (group,)
    if group in (3,4):
        bins = data[4][3]
        present = {3 if p <= 3 else 4 for bucket in bins[first:last]
                   for (p, _, _), count in bucket.items() if count and p <= 4}
        if len(present) == 1:
            groups = tuple(present)
    choices = [(targets[("graph",i,g)],i,g) for i in range(first,last)
               for g in groups if ("graph",i,g) in targets]
    return min(choices,key=lambda item:item[0][0]) if choices else None


def click_target(data, first, last, group):
    return target(data, first, last, group)

