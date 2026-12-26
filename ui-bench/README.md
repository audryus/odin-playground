# ui-bench (Odin + Skald)

The same small app as `blood-playground/ui-bench` (Blood's `ui` package), built to compare
the two UI libraries on RAM, VRAM, CPU and GPU.

The window shows a counter with buttons, a progress bar and a scroll list with 500 text rows.

- **idle**: nothing changes, so a lazy UI should not redraw.
- **animate** (`--animate`, or the Animate button): a 60 Hz timer changes the state, so every
  frame redraws.
- **virtual** (`--virtual`, combines with `--animate`): the rows go in a virtual list, so only
  the visible rows are built each frame. Skald uses `virtual_list`; Blood uses `v.list` with a
  `ui.VList` that the app keeps in its state (Blood lists don't scroll by themselves, so the app
  forwards the mouse wheel to it).

## Build and run

```sh
make            # clones Skald into vendor/ and builds build/ui-bench
make run        # or: ./build.sh run --animate
```

## Measure

```sh
make measure
# Compare both apps in one table:
python3 measure.py ./build/ui-bench ../../blood-playground/ui-bench/build/ui-bench --seconds 20
```

`measure.py` is the same file in both projects. It floats the window at 640x520 on Hyprland,
so both apps draw the same area, and reads `/proc/PID/status`, `/proc/PID/stat` and the DRM
`fdinfo` entries. Modes: `idle`, `animate`, `virtual-idle`, `virtual-animate` (`--modes`, default `idle,animate`).
Run `python3 measure.py -h` for all options, and `--json FILE` to keep every sample.


## History

What we did and what we got, in order. All runs were on the same machine: AMD RX 9070 XT
(RADV, Vulkan), Hyprland 0.57 on Wayland. Versions: Odin dev-2026-12 with Skald 1.0.0-rc18;
Blood 0.0.23 with wgpu-native v29.0.1.1. Each run has 3 s of warm-up, then a sample every
0.5 s. Values are averages (peak in brackets).

### Run 1: first look (2026-12-25, 8 s per mode)

`python3 measure.py <skald> <blood> --seconds 8`

| | Skald idle | Blood idle | Skald animate | Blood animate |
|---|---|---|---|---|
| RAM, RSS | 57 MiB | 137 MiB | 60 MiB | 138 MiB |
| RAM, anon | 23 MiB | 28 MiB | 26 MiB | 29 MiB |
| VRAM | 76 MiB | 223 MiB | 30 MiB | 225 MiB |
| GTT | 19 MiB | 10 MiB | 19 MiB | 10 MiB |
| CPU (% of one core) | 2.4% (20) | 0.1% (2) | 76.8% (80) | 4.2% (6) |
| GPU, graphics engine | 0.2% (1.8) | 0% | 7.2% (8.2) | 2.4% (2.9) |
| Threads | 6 | 12 | 6 | 12 |

**Problem found later:** the window was not resized. This Hyprland version uses a new Lua
syntax for `hyprctl dispatch`, and `measure.py` still used the old one, which failed without
an error. The windows stayed tiled at the size Hyprland gave them (not recorded, roughly half
a 4K monitor). That is why Skald's VRAM changed between runs.

### Run 2: longer runs (2026-12-25, 20 s per mode, window still not resized)

`python3 measure.py <skald> <blood> --seconds 20`

| | Skald idle | Blood idle | Skald animate | Blood animate |
|---|---|---|---|---|
| RAM, RSS | 57 MiB (64) | 141 MiB | 61 MiB (65) | 138 MiB |
| RAM, anon | 23 MiB (30) | 28 MiB | 26 MiB (30) | 29 MiB |
| VRAM | 76 MiB | 257 MiB | 76 MiB | 260 MiB |
| GTT | 19 MiB | 10 MiB | 19 MiB | 10 MiB |
| CPU (% of one core) | 1.0% (24) | 0.1% (2) | 76.6% (78) | 4.1% (6) |
| GPU, graphics engine | 0.1% (1.8) | 0% | 6.6% (8.1) | 1.5% (1.8) |
| Threads | 6 | 13 | 6 | 12 |

What it showed:

- **Idle:** both draw nothing when nothing changes. Skald's 24% CPU peak is the first frame.
- **Animate:** Skald has no retained tree. Its `view` builds the whole tree again every frame,
  so all 500 rows are formatted, laid out and drawn 60 times a second, even though only the
  counter and the bar change. Blood UI keeps work between frames and used about 19 times less
  CPU.
- **Memory:** Skald used about half the RAM. RSS counts shared libraries: Blood links HarfBuzz,
  FreeType, Fontconfig, D-Bus and wgpu-native, so its own allocations (RAM anon) are close.

Skald's lazy redraw (and the `dirty` flags in `skald-bar` and `shellder`) skip a frame only
when nothing changed. In animate mode something changes every frame, so they cannot help.
Skald's answer for long lists is `virtual_list`, so run 3 added a `--virtual` mode to both apps.

### Run 3: fixed window size and virtual lists (2026-12-25, 20 s per mode)

`measure.py` now uses the Lua dispatch syntax (the old one as a fallback) and checks the size
Hyprland reports. Both windows really were floating at 640x520.

`python3 measure.py <skald> <blood> --seconds 20 --modes idle,animate,virtual-idle,virtual-animate`

Full list (all 500 rows declared every frame):

| | Skald idle | Blood idle | Skald animate | Blood animate |
|---|---|---|---|---|
| RAM, RSS | 57 MiB | 137 MiB | 61 MiB (65) | 138 MiB |
| RAM, anon | 23 MiB | 28 MiB | 26 MiB (30) | 29 MiB |
| VRAM | 19 MiB | 214 MiB | 19 MiB | 217 MiB |
| GTT | 19 MiB | 10 MiB | 19 MiB | 10 MiB |
| CPU (% of one core) | 0.0% (2) | 0.2% (2) | **76.4%** (80) | **4.2%** (6) |
| GPU, graphics engine | 0% | 0% | 6.7% (7.9) | 1.1% (2.0) |
| Threads | 6 | 12 | 6 | 12 |

Virtual list (only the visible rows):

| | Skald idle | Blood idle | Skald animate | Blood animate |
|---|---|---|---|---|
| RAM, RSS | 48 MiB | 136 MiB | 48 MiB | 136 MiB |
| RAM, anon | 14 MiB | 27 MiB | 14 MiB | 28 MiB |
| VRAM | 19 MiB | 215 MiB | 19 MiB | 217 MiB |
| GTT | 6 MiB | 10 MiB | 6 MiB | 10 MiB |
| CPU (% of one core) | 0.0% (2) | 0.2% (4) | **5.5%** (8) | **2.9%** (6) |
| GPU, graphics engine | 0% | 0% | 2.5% (4.0) | 1.1% (1.3) |
| Threads | 6 | 12 | 6 | 12 |

What it showed:

- **Virtual lists close most of the CPU gap.** Skald animate went from 76% to 5.5% of a core,
  14 times less. Blood went from 4.2% to 2.9%, because it was already reusing most of the work.
  Blood still uses about half of Skald's CPU, and less than half of its GPU time.
- **Skald's VRAM depends on the window size:** 76 MiB in a big tiled window (runs 1 and 2),
  19 MiB at 640x520. Blood's stays around 215 MiB at any size, because wgpu-native reserves
  memory in big blocks up front (see the Blood README). Its real use is much smaller.
- **Skald is lighter on memory:** 48 MiB RSS and 14 MiB of its own memory with a virtual list,
  against Blood's 136 MiB and 27 MiB.
- **Not measured:** the compositor's GPU work to show each window.
