#!/usr/bin/env python3
"""Measure RAM, VRAM, CPU and GPU use of one or more UI binaries.

The same script lives in odin-playground/ui-bench and blood-playground/ui-bench.

    python3 measure.py BINARY [BINARY ...] [--seconds 20] [--modes idle,animate]

Modes: idle, animate, virtual-idle, virtual-animate (the virtual ones add `--virtual`,
which shows the rows with a virtual list). For each binary and each mode it starts the app
(animate adds `--animate`),
makes the window floating at the same size on Hyprland, waits for warm-up, then
samples every --interval seconds:

  RAM   VmRSS (all memory mapped in RAM, shared libraries included) and
        RssAnon (memory the process allocated itself), from /proc/PID/status
  CPU   user + system time of all threads, from /proc/PID/stat (100% = one core)
  VRAM  drm-memory-vram and drm-memory-gtt from /proc/PID/fdinfo (amdgpu, i915/xe)
  GPU   drm-engine-gfx busy time from /proc/PID/fdinfo (100% = graphics engine always busy)

The GPU numbers cover the app's own work only. The compositor's work to show
the window is not counted.
"""

import argparse
import json
import os
import shutil
import statistics
import subprocess
import sys
import time

CLK_TCK = os.sysconf("SC_CLK_TCK")

# Command-line flags each mode passes to the app.
MODE_ARGS = {
    "idle": [],
    "animate": ["--animate"],
    "virtual-idle": ["--virtual"],
    "virtual-animate": ["--virtual", "--animate"],
}


def read_status(pid):
    out = {}
    with open(f"/proc/{pid}/status") as f:
        for line in f:
            key, _, rest = line.partition(":")
            if key in ("VmRSS", "RssAnon", "Threads"):
                out[key] = int(rest.split()[0])
    return out  # VmRSS / RssAnon in KiB


def read_cpu_ticks(pid):
    with open(f"/proc/{pid}/stat") as f:
        data = f.read()
    fields = data[data.rindex(")") + 2:].split()
    return int(fields[11]) + int(fields[12])  # utime + stime, all threads


def to_kib(value, unit):
    return value * {"B": 1 / 1024, "KiB": 1, "MiB": 1024, "GiB": 1024 * 1024}.get(unit, 1)


def read_drm(pid):
    """Sums DRM usage per GPU, counting each DRM client once (fds can be shared)."""
    clients = {}
    try:
        fds = os.listdir(f"/proc/{pid}/fdinfo")
    except OSError:
        return {}
    for fd in fds:
        try:
            with open(f"/proc/{pid}/fdinfo/{fd}") as f:
                text = f.read()
        except OSError:
            continue
        if "drm-client-id" not in text:
            continue
        info = {}
        for line in text.splitlines():
            key, _, rest = line.partition(":")
            info[key.strip()] = rest.split()
        key = (info.get("drm-pdev", ["?"])[0], info["drm-client-id"][0])
        clients[key] = info

    gpus = {}
    for (pdev, _), info in clients.items():
        g = gpus.setdefault(pdev, {"vram_kib": 0.0, "gtt_kib": 0.0, "gfx_ns": 0})
        for name, field in (("vram_kib", "drm-memory-vram"), ("gtt_kib", "drm-memory-gtt")):
            if field in info:
                v = info[field]
                g[name] += to_kib(int(v[0]), v[1] if len(v) > 1 else "B")
        for field in ("drm-engine-gfx", "drm-engine-render"):
            if field in info:
                g["gfx_ns"] += int(info[field][0])
    return gpus


def hypr_clients():
    out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True).stdout
    return json.loads(out or "[]")


def hypr_dispatch(lua, legacy):
    """Runs a dispatcher: Lua syntax (Hyprland 0.57+) first, then the old syntax."""
    r = subprocess.run(["hyprctl", "dispatch", lua], capture_output=True, text=True)
    if r.stdout.strip() != "ok":
        subprocess.run(["hyprctl", "dispatch", *legacy], capture_output=True, text=True)


def hypr_window(pid, size, timeout=5.0):
    """Floats the app's window and resizes it, so both apps draw the same area.

    Returns the window size Hyprland reports afterwards, or None without Hyprland.
    """
    if not shutil.which("hyprctl") or not os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"):
        return None
    w, h = size
    end = time.time() + timeout
    while time.time() < end:
        c = next((c for c in hypr_clients() if c.get("pid") == pid), None)
        if c is None:
            time.sleep(0.2)
            continue
        addr = f"address:{c['address']}"
        win = f'window = "{addr}"'
        hypr_dispatch(f'hl.dsp.window.float({{ action = "on", {win} }})', ["setfloating", addr])
        hypr_dispatch(f"hl.dsp.window.resize({{ x = {w}, y = {h}, {win} }})",
                      ["resizewindowpixel", f"exact {w} {h},{addr}"])
        hypr_dispatch(f"hl.dsp.window.move({{ x = 100, y = 100, {win} }})",
                      ["movewindowpixel", f"exact 100 100,{addr}"])
        time.sleep(0.3)
        c = next((c for c in hypr_clients() if c.get("pid") == pid), c)
        return tuple(c["size"])
    return None


def measure(binary, mode, args):
    cmd = [binary] + MODE_ARGS[mode]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        window = hypr_window(proc.pid, args.size) if not args.no_hypr else None
        time.sleep(args.warmup)
        if proc.poll() is not None:
            raise RuntimeError(f"{binary} exited early with code {proc.returncode}")

        samples = []
        prev_t = time.monotonic()
        prev_cpu = read_cpu_ticks(proc.pid)
        prev_gpu = read_drm(proc.pid)
        end = prev_t + args.seconds
        while time.monotonic() < end:
            time.sleep(args.interval)
            now = time.monotonic()
            cpu = read_cpu_ticks(proc.pid)
            gpu = read_drm(proc.pid)
            st = read_status(proc.pid)
            dt = now - prev_t
            gfx_ns = sum(g["gfx_ns"] - prev_gpu.get(p, {}).get("gfx_ns", g["gfx_ns"])
                         for p, g in gpu.items())
            samples.append({
                "rss_mib": st.get("VmRSS", 0) / 1024,
                "anon_mib": st.get("RssAnon", 0) / 1024,
                "threads": st.get("Threads", 0),
                "cpu_pct": (cpu - prev_cpu) / CLK_TCK / dt * 100,
                "vram_mib": sum(g["vram_kib"] for g in gpu.values()) / 1024,
                "gtt_mib": sum(g["gtt_kib"] for g in gpu.values()) / 1024,
                "gpu_pct": gfx_ns / (dt * 1e9) * 100,
            })
            prev_t, prev_cpu, prev_gpu = now, cpu, gpu
        return {"binary": binary, "mode": mode, "window": window, "samples": samples}
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


METRICS = [
    ("rss_mib", "RAM RSS (MiB)"),
    ("anon_mib", "RAM anon (MiB)"),
    ("vram_mib", "VRAM (MiB)"),
    ("gtt_mib", "GTT (MiB)"),
    ("cpu_pct", "CPU (% core)"),
    ("gpu_pct", "GPU gfx (%)"),
    ("threads", "Threads"),
]


def summarize(run):
    out = {}
    for key, _ in METRICS:
        vals = [s[key] for s in run["samples"]]
        out[key] = (statistics.mean(vals), max(vals)) if vals else (0.0, 0.0)
    return out


def label(binary):
    parts = os.path.abspath(binary).split(os.sep)
    # .../<playground>/<project>/build/<bin> -> "<playground>/<project>"
    return "/".join(parts[-4:-2]) if len(parts) >= 4 else binary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("binaries", nargs="+")
    ap.add_argument("--modes", default="idle,animate", help="comma list: " + ", ".join(MODE_ARGS))
    ap.add_argument("--seconds", type=float, default=20, help="sampling time per run")
    ap.add_argument("--warmup", type=float, default=3, help="seconds to wait before sampling")
    ap.add_argument("--interval", type=float, default=0.5, help="seconds between samples")
    ap.add_argument("--size", default="640x520", help="window size on Hyprland, WxH")
    ap.add_argument("--no-hypr", action="store_true", help="do not float or resize the window")
    ap.add_argument("--json", metavar="FILE", help="also write every sample to FILE")
    args = ap.parse_args()
    args.size = tuple(int(x) for x in args.size.lower().split("x"))
    for mode in args.modes.split(","):
        if mode not in MODE_ARGS:
            ap.error(f"unknown mode {mode!r}; use: {', '.join(MODE_ARGS)}")

    runs = []
    for binary in args.binaries:
        for mode in args.modes.split(","):
            print(f"measuring {label(binary)} [{mode}] for {args.seconds:g}s ...", file=sys.stderr)
            runs.append(measure(binary, mode, args))

    for mode in args.modes.split(","):
        mode_runs = [r for r in runs if r["mode"] == mode]
        names = [label(r["binary"]) for r in mode_runs]
        width = max(22, *(len(n) for n in names)) + 2
        print(f"\n== {mode} ==  (average / peak)")
        print(f"{'':16}" + "".join(f"{n:>{width}}" for n in names))
        sums = [summarize(r) for r in mode_runs]
        for key, title in METRICS:
            cells = "".join(f"{f'{s[key][0]:.1f} / {s[key][1]:.1f}':>{width}}" for s in sums)
            print(f"{title:16}{cells}")
        for r in mode_runs:
            if args.no_hypr:
                continue
            if r["window"] is None:
                print(f"note: no Hyprland window found for {label(r['binary'])}; size unknown")
            elif tuple(r["window"]) != args.size:
                w, h = r["window"]
                print(f"note: {label(r['binary'])} window is {w}x{h}, not the requested size")

    if args.json:
        with open(args.json, "w") as f:
            json.dump(runs, f, indent=1)
        print(f"\nsamples written to {args.json}")


if __name__ == "__main__":
    main()
