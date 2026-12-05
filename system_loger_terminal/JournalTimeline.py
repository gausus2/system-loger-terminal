"""Journal timeline calculations from System Loger stable-0.1.33 (GPL-3.0)."""
import datetime
import math
from collections import Counter

def build(events, first, last, since, boots=()):
    # Events are (epoch seconds, priority, source, message).
    end = max(last or 0, datetime.datetime.now().timestamp())
    start = first if first is not None else end - 600
    if since:
        if since.startswith("@"):
            start = int(since[1:])
        else:
            import re
            m = re.fullmatch(r"-(\d+)(min|m|h|d|s|w)", since)
            if m:
                start = end - int(m[1]) * {"s":1,"m":60,"min":60,"h":3600,"d":86400,"w":604800}[m[2]]
    if first is not None:
        start = min(start, first)
    if not since and boots:
        start = min(start, min(boots))
    if start >= end:
        end = start + 1
    span = end - start
    step = next((v for v in (1, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 14400, 21600, 43200, 86400, 172800, 604800) if v >= span / 60), math.ceil(span / 60))
    n = max(1, math.ceil(span / step))
    bins = [Counter() for _ in range(n)]
    firsts = [{} for _ in range(n)]
    for stamp, level, sender, msg, count in events:
        i = min(n-1, max(0, int((stamp-start)/step)))
        key = (level, sender, msg)
        bins[i][key] += count
        firsts[i][key] = min(stamp, firsts[i].get(key, stamp))
    return start, end, step, bins, firsts, sorted(t for t in boots if start <= t <= end)

