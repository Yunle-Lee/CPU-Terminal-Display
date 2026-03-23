#!/usr/bin/env python3
"""CPU Monitor - radar chart + progress bars in terminal, inspired by nvitop."""

import sys, time, curses, psutil, math

# ── colour palette ──────────────────────────────────────────────────────────
C_TITLE  = 1
C_LOW    = 2   # green
C_MED    = 3   # yellow
C_HIGH   = 4   # red
C_BORDER = 5
C_DIM    = 6
C_CYAN   = 7
C_WHITE  = 8

def init_colors():
    curses.start_color()
    curses.use_default_colors()
    curses.init_pair(C_TITLE,  curses.COLOR_CYAN,    -1)
    curses.init_pair(C_LOW,    curses.COLOR_GREEN,   -1)
    curses.init_pair(C_MED,    curses.COLOR_YELLOW,  -1)
    curses.init_pair(C_HIGH,   curses.COLOR_RED,     -1)
    curses.init_pair(C_BORDER, curses.COLOR_BLUE,    -1)
    curses.init_pair(C_DIM,    curses.COLOR_WHITE,   -1)
    curses.init_pair(C_CYAN,   curses.COLOR_CYAN,    -1)
    curses.init_pair(C_WHITE,  curses.COLOR_WHITE,   -1)

def usage_color(pct):
    if pct < 50:  return curses.color_pair(C_LOW)
    if pct < 80:  return curses.color_pair(C_MED)
    return curses.color_pair(C_HIGH)

# ── radar / pie chart ────────────────────────────────────────────────────────
RADAR_R = 8          # radius in rows
RADAR_RX = 16        # x-stretch (chars are ~half as wide as tall)

def draw_radar(win, cy, cx, cpu_pcts):
    """Draw a radar-style chart where each CPU core is one axis."""
    n = len(cpu_pcts)
    if n == 0:
        return

    # draw axes + labels
    for i, pct in enumerate(cpu_pcts):
        angle = math.pi / 2 - 2 * math.pi * i / n   # start top, clockwise
        # axis tip
        ay = cy - int(RADAR_R * math.sin(angle))
        ax = cx + int(RADAR_RX * math.cos(angle))
        # draw axis dots
        for r in range(1, RADAR_R + 1):
            ry = cy - int(r * math.sin(angle))
            rx = cx + int(int(RADAR_RX * r / RADAR_R) * math.cos(angle))
            try:
                win.addch(ry, rx, '·', curses.color_pair(C_DIM) | curses.A_DIM)
            except curses.error:
                pass
        # label
        label = f"C{i}"
        lx = cx + int((RADAR_RX + 3) * math.cos(angle)) - len(label) // 2
        ly = cy - int((RADAR_R + 1) * math.sin(angle))
        try:
            win.addstr(ly, lx, label, curses.color_pair(C_CYAN) | curses.A_BOLD)
            win.addstr(ly, lx + len(label), f"{pct:3.0f}%", usage_color(pct))
        except curses.error:
            pass

    # draw concentric reference rings at 25%, 50%, 75%, 100%
    for ring_pct in (25, 50, 75, 100):
        r_frac = ring_pct / 100
        pts = 60
        prev = None
        for s in range(pts + 1):
            a = 2 * math.pi * s / pts
            # find which sector this angle belongs to → interpolate between axes
            sector = (math.pi / 2 - a) % (2 * math.pi)
            ry = cy - int(RADAR_R * r_frac * math.sin(math.pi / 2 - a))
            rx = cx + int(RADAR_RX * r_frac * math.cos(math.pi / 2 - a))
            ch = '·' if ring_pct < 100 else '○'
            try:
                win.addch(ry, rx, ch, curses.color_pair(C_DIM) | curses.A_DIM)
            except curses.error:
                pass
        # label the ring
        try:
            win.addstr(cy - int(RADAR_R * r_frac), cx + 1,
                       f"{ring_pct}%", curses.color_pair(C_DIM) | curses.A_DIM)
        except curses.error:
            pass

    # fill the data polygon
    for i, pct in enumerate(cpu_pcts):
        a1 = math.pi / 2 - 2 * math.pi * i / n
        a2 = math.pi / 2 - 2 * math.pi * ((i + 1) % n) / n
        r1 = pct / 100
        r2 = cpu_pcts[(i + 1) % n] / 100
        # draw filled edge between two adjacent axes
        steps = 20
        for s in range(steps + 1):
            t = s / steps
            a = a1 + t * (a2 - a1)
            r = r1 + t * (r2 - r1)
            ry = cy - int(RADAR_R * r * math.sin(a))
            rx = cx + int(RADAR_RX * r * math.cos(a))
            try:
                win.addch(ry, rx, '█', usage_color(pct) | curses.A_BOLD)
            except curses.error:
                pass

    # centre dot
    try:
        win.addch(cy, cx, '◉', curses.color_pair(C_CYAN) | curses.A_BOLD)
    except curses.error:
        pass

# ── progress bar ─────────────────────────────────────────────────────────────
BAR_CHARS = '█▉▊▋▌▍▎▏'

def bar(pct, width=30):
    filled = pct / 100 * width
    full   = int(filled)
    frac   = filled - full
    idx    = int(frac * 8)
    partial = BAR_CHARS[7 - idx] if (full < width and frac > 0.05) else ''
    empty  = width - full - len(partial)
    return '█' * full + partial + '░' * empty

# ── main draw ────────────────────────────────────────────────────────────────
def draw(stdscr):
    init_colors()
    curses.curs_set(0)
    stdscr.nodelay(True)
    stdscr.timeout(800)

    interval = 0.8
    history_len = 60
    cpu_history = []   # list of total-cpu floats

    while True:
        key = stdscr.getch()
        if key in (ord('q'), ord('Q'), 27):
            break

        # ── gather data ──────────────────────────────────────────────────────
        per_cpu   = psutil.cpu_percent(percpu=True, interval=None)
        total_cpu = psutil.cpu_percent(interval=None)
        freq      = psutil.cpu_freq()
        mem       = psutil.virtual_memory()
        swap      = psutil.swap_memory()
        la        = psutil.getloadavg()
        n_cores   = len(per_cpu)

        cpu_history.append(total_cpu)
        if len(cpu_history) > history_len:
            cpu_history.pop(0)

        # top processes by CPU
        procs = sorted(
            [p.info for p in psutil.process_iter(['pid','name','cpu_percent','memory_percent','status'])
             if p.info['cpu_percent'] is not None],
            key=lambda x: x['cpu_percent'], reverse=True
        )[:6]

        stdscr.erase()
        H, W = stdscr.getmaxyx()

        # ── title bar ────────────────────────────────────────────────────────
        title = " ⚡ CPU MONITOR  [q] quit "
        stdscr.addstr(0, 0, "─" * W, curses.color_pair(C_BORDER))
        stdscr.addstr(0, (W - len(title)) // 2, title,
                      curses.color_pair(C_TITLE) | curses.A_BOLD)

        # ── left panel: radar ────────────────────────────────────────────────
        radar_cy = 12
        radar_cx = RADAR_RX + 4
        draw_radar(stdscr, radar_cy, radar_cx, per_cpu)

        # ── right panel: progress bars ───────────────────────────────────────
        bar_x = radar_cx + RADAR_RX + 6
        bar_w = max(20, W - bar_x - 4)
        row = 2

        stdscr.addstr(row, bar_x, "── Core Usage ──────────────────",
                      curses.color_pair(C_BORDER))
        row += 1
        for i, pct in enumerate(per_cpu):
            label = f" C{i:<2}"
            b = bar(pct, bar_w - 12)
            line = f"{label} {b} {pct:5.1f}%"
            try:
                stdscr.addstr(row, bar_x, line, usage_color(pct))
            except curses.error:
                pass
            row += 1

        row += 1
        # total CPU
        stdscr.addstr(row, bar_x, "── System ──────────────────────",
                      curses.color_pair(C_BORDER))
        row += 1
        b = bar(total_cpu, bar_w - 14)
        try:
            stdscr.addstr(row, bar_x,
                          f" TOT  {b} {total_cpu:5.1f}%", usage_color(total_cpu))
        except curses.error:
            pass
        row += 1

        # memory
        b = bar(mem.percent, bar_w - 14)
        try:
            stdscr.addstr(row, bar_x,
                          f" MEM  {b} {mem.percent:5.1f}%",
                          curses.color_pair(C_CYAN))
        except curses.error:
            pass
        row += 1

        # swap
        b = bar(swap.percent, bar_w - 14)
        try:
            stdscr.addstr(row, bar_x,
                          f" SWP  {b} {swap.percent:5.1f}%",
                          curses.color_pair(C_DIM))
        except curses.error:
            pass
        row += 2

        # ── stats block ──────────────────────────────────────────────────────
        stdscr.addstr(row, bar_x, "── Stats ───────────────────────",
                      curses.color_pair(C_BORDER))
        row += 1
        freq_str = f"{freq.current/1000:.2f} GHz" if freq else "N/A"
        mem_used = f"{mem.used/1024**3:.1f}/{mem.total/1024**3:.1f} GB"
        try:
            stdscr.addstr(row,   bar_x, f" Freq : {freq_str}", curses.color_pair(C_WHITE))
            stdscr.addstr(row+1, bar_x, f" Mem  : {mem_used}", curses.color_pair(C_WHITE))
            stdscr.addstr(row+2, bar_x,
                          f" Load : {la[0]:.2f}  {la[1]:.2f}  {la[2]:.2f}  (1/5/15m)",
                          curses.color_pair(C_WHITE))
            stdscr.addstr(row+3, bar_x,
                          f" Cores: {n_cores} logical",
                          curses.color_pair(C_WHITE))
        except curses.error:
            pass
        row += 5

        # ── sparkline history ─────────────────────────────────────────────────
        spark_chars = ' ▁▂▃▄▅▆▇█'
        spark = ''.join(spark_chars[min(8, int(v / 100 * 8))] for v in cpu_history)
        try:
            stdscr.addstr(row, bar_x, "── CPU History ─────────────────",
                          curses.color_pair(C_BORDER))
            stdscr.addstr(row+1, bar_x, f" {spark[-min(bar_w-2, len(spark)):]}", usage_color(total_cpu))
        except curses.error:
            pass

        # ── bottom: top processes ─────────────────────────────────────────────
        proc_row = max(radar_cy + RADAR_R + 2, row + 3)
        try:
            stdscr.addstr(proc_row, 1,
                          f"{'PID':>7}  {'NAME':<20} {'CPU%':>6}  {'MEM%':>6}  {'STATUS':<10}",
                          curses.color_pair(C_TITLE) | curses.A_BOLD)
        except curses.error:
            pass
        for j, p in enumerate(procs):
            try:
                stdscr.addstr(proc_row + 1 + j, 1,
                              f"{p['pid']:>7}  {p['name'][:20]:<20} {p['cpu_percent']:>6.1f}  "
                              f"{(p['memory_percent'] or 0):>6.1f}  {p['status']:<10}",
                              usage_color(p['cpu_percent']))
            except curses.error:
                pass

        # ── bottom border ─────────────────────────────────────────────────────
        try:
            stdscr.addstr(H - 1, 0, "─" * W, curses.color_pair(C_BORDER))
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            stdscr.addstr(H - 1, W - len(ts) - 2, ts, curses.color_pair(C_DIM))
        except curses.error:
            pass

        stdscr.refresh()
        time.sleep(interval)

        # trigger next non-blocking sample
        psutil.cpu_percent(percpu=True, interval=None)
        psutil.cpu_percent(interval=None)

def main():
    try:
        # prime psutil
        psutil.cpu_percent(percpu=True, interval=0.1)
        psutil.cpu_percent(interval=0.1)
        curses.wrapper(draw)
    except KeyboardInterrupt:
        pass

if __name__ == "__main__":
    main()