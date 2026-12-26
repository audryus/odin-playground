package ui_bench

import "core:fmt"
import "core:os"
import "gui:skald"

// UI bench: the same small app as blood-playground/ui-bench (Blood ui),
// so both UI libraries can be compared on RAM, VRAM, CPU and GPU.
//
//   idle mode:    nothing changes, so the window should not redraw
//   animate mode: a 60 Hz timer changes the state, so every frame redraws
//
// Start with `--animate` to begin in animate mode (measure.py uses it).
// Add `--virtual` to show the rows with virtual_list, which builds only the visible rows.

ROWS         :: 500
TICK_SECONDS :: f32(1.0 / 60.0)
BAR_MAX      :: f32(300)
ROW_HEIGHT   :: f32(20)

// Set from the command line in main; the view sends one Kick when it is true.
start_animating := false
// Set from the command line in main: use virtual_list instead of a scroll with every row.
use_virtual := false

State :: struct {
	count:     int,
	animating: bool,
	ticks:     u64,
	kicked:    bool,
}

Msg :: enum {
	Inc,
	Dec,
	Toggle,
	Tick,
	Kick,
}

init :: proc() -> State {
	return {}
}

update :: proc(s: State, m: Msg) -> (State, skald.Command(Msg)) {
	out := s
	switch m {
	case .Inc:
		out.count += 1
	case .Dec:
		out.count -= 1
	case .Toggle:
		out.animating = !out.animating
		if out.animating {
			return out, skald.cmd_delay(TICK_SECONDS, Msg.Tick)
		}
	case .Tick:
		// A Tick already in flight when Stop was pressed is dropped here.
		if out.animating {
			out.ticks += 1
			return out, skald.cmd_delay(TICK_SECONDS, Msg.Tick)
		}
	case .Kick:
		out.kicked = true
		out.animating = true
		return out, skald.cmd_delay(TICK_SECONDS, Msg.Tick)
	}
	return out, {}
}

view :: proc(s: State, ctx: ^skald.Ctx(Msg)) -> skald.View {
	th := ctx.theme

	if start_animating && !s.kicked {
		skald.send(ctx, Msg.Kick)
	}

	mode := s.animating ? "Stop" : "Animate"
	bar_w := BAR_MAX * f32(s.ticks % 120) / 120

	list: skald.View
	if use_virtual {
		// Only the rows in view (plus a few beyond each edge) are built each frame.
		// A {0, 0} viewport makes the list fill the space flex gives it.
		s_copy := s
		list = skald.col(
			skald.flex(1, skald.virtual_list(ctx, &s_copy, ROWS, ROW_HEIGHT, {0, 0}, row_view, row_key)),
			padding = 8, cross_align = .Stretch, bg = th.color.surface, radius = 8,
		)
	} else {
		// The view is rebuilt every frame; tprintf uses the per-frame temp allocator.
		rows := make([]skald.View, ROWS, context.temp_allocator)
		for i in 0 ..< ROWS {
			rows[i] = skald.text(row_label(i), th.color.fg, th.font.size_md)
		}
		content := skald.col(..rows, spacing = 2, padding = 8, cross_align = .Stretch, bg = th.color.surface, radius = 8)
		// A {0, 0} viewport makes the scroll fill the space flex gives it.
		list = skald.scroll(ctx, {0, 0}, content)
	}

	return skald.col(
		skald.text("UI bench — Skald", th.color.fg, 20),
		skald.text(fmt.tprintf("Count: %d   Ticks: %d", s.count, s.ticks),
			th.color.fg_muted, th.font.size_md),
		skald.row(
			skald.button(ctx, "−", Msg.Dec, bg = th.color.surface, fg = th.color.fg),
			skald.button(ctx, "+", Msg.Inc, bg = th.color.surface, fg = th.color.fg),
			skald.button(ctx, mode, Msg.Toggle, bg = th.color.surface, fg = th.color.fg),
			spacing = 8,
		),
		// Wrapped in a row so the root's Stretch does not widen the track.
		skald.row(skald.col(
			skald.rect({bar_w, 6}, th.color.primary, radius = 3),
			width = BAR_MAX, height = 6, bg = th.color.border, radius = 3,
		)),
		skald.flex(1, list),
		spacing     = 12,
		padding     = 24,
		cross_align = .Stretch,
	)
}

row_label :: proc(i: int) -> string {
	return fmt.tprintf("Row %d · The quick brown fox jumps over the lazy dog", i + 1)
}

row_view :: proc(ctx: ^skald.Ctx(Msg), s: ^State, i: int) -> skald.View {
	return skald.text(row_label(i), ctx.theme.color.fg, ctx.theme.font.size_md)
}

row_key :: proc(s: ^State, i: int) -> u64 { return u64(i) }

main :: proc() {
	for arg in os.args[1:] {
		if arg == "--animate" { start_animating = true }
		if arg == "--virtual" { use_virtual = true }
	}
	skald.run(skald.App(State, Msg){
		title  = use_virtual ? "UI bench — Skald (virtual)" : "UI bench — Skald",
		size   = {640, 520},
		theme  = skald.theme_dark(),
		init   = init,
		update = update,
		view   = view,
	})
}
