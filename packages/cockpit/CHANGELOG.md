# Changelog

## 0.4.0 "hayate"

* Rounded corners in themes. Each theme carries a corner radius
  (`cockpit_theme_radius`, read with `cockpit_theme_corner(theme)`, set with
  `cockpit_theme_set_radius`): dark and light 6, alternative 8, muvluv 4,
  terminal stays square. Buttons, inputs, checkboxes, dropdowns and their
  popups, panels, tooltips, modals, progress bars, steppers, lists, toasts and
  chart surfaces follow it; the slider becomes a pill track with a round knob.
  The radius travels in the black box (see below), so the rounded look needs
  a painter that reads it; the native GDI replay still draws these shapes
  (slider track and knob included) square.
  `cockpit_theme_rounded(theme, radius)` sets a theme's radius and gives the
  theme back; `cockpit_theme_corner(theme) > 0` tells whether it is rounded.
* Pinned layout areas: `cockpit_layout_begin_at(layout, x, y, w, h, direction,
  gap)` / `cockpit_layout_end_at(layout)` lay widgets out in a rectangle you
  choose (an address bar inside your own toolbar, a field over a page) without
  moving the surrounding layout's cursor.
* `cockpit_ui_last_widget()` gives back the id the last widget took this
  frame, so a host that wraps an input can ask `cockpit_ui_input_is_focused`
  about it.
* The black box records a corner radius on fills and strokes (field 7), so
  painters that read it back can draw the rounded shapes.

## 0.3.0 "zero-shiki"

* The `Cockpit` shape: `pilot p = sortie("Title", 640, 480)`, then
  `repeat until p.landed() { p.heading("Hi") ... p.over() }` and `p.land()`.
  Every widget is a method (`p.button`, `p.input_hint`, `p.slider`,
  `p.progress`, `p.dropdown`, `p.row` / `p.end`, `p.modal`, `p.toast_success`
  and the rest), with the window, layout and theme kept inside.
  `sortie_painted` takes your own theme and `p.color(cockpit_theme_success)`
  reads one of its colors.
* The black box: each frame is recorded as a list of draw commands (clear,
  fill, stroke, circle, line, text, clip) before it reaches the window.
  `cockpit_blackbox_count`, `_field`, `_text`, `_line`, `_dump` and
  `_find_text` read the last frame back.
* The flight sim: `cockpit_flight_open(w, h)` flies a cockpit with no window.
  Queue what the pilot does (`cockpit_flight_click_text("Launch")`,
  `cockpit_flight_type`, `cockpit_flight_key`, `cockpit_flight_chord`,
  `cockpit_flight_wheel`, `cockpit_flight_quit`), run a frame, check the black
  box. Animations follow a fixed clock, so a run is the same every time. The
  procedural flight API needs no window backend, so tests run on any OS.
  `sortie_sim(w, h)` is the same thing for the `Cockpit` shape.
* Frame drivers: `sortie_hosted(theme)` with `cockpit_frame_start` /
  `cockpit_frame_finish` lets another package draw the frames somewhere else.
  `cockpit-uplink` uses it to show a cockpit in a browser tab.
* Text width comes from the window's real font: COCKPIT measures each size
  once and keeps the advances, so `cockpit_blackbox_measure` and layout agree
  with what is drawn.
* New example: `examples/sortie.fk`, a pre-flight checklist written with the
  `Cockpit` shape.
* Fixed: keys typed in the same frame as a Shift+Tab (or a Tab that wraps to
  the first field) were dropped. Now every edit after a frame's first Tab or
  Shift+Tab (keys, clicks, more Tabs) waits for the next frame, when focus has
  already moved, and plays there in the order it came. Each Tab costs at most
  one frame; text and carets come out as if every event had its own frame.
* The flight sim queues a click, key tap, wheel turn or chord whole or not at
  all, so a full queue never leaves half an action behind.
* `cockpit_ui_shortcut` checks the modifiers that were held when the key went
  down, so a Ctrl+S whose Ctrl comes back up before the frame begins still
  counts (`cockpit_flight_chord` relies on this).
* Text sizes are kept to 1-96 px, for measuring and drawing alike (a bigger
  theme font draws at 96).
* Fixed: closing a window or a sim frees all of COCKPIT's state.
* Toasts and the caret blink follow COCKPIT's frame clock (the sum of each
  frame's time) instead of the wall clock, so the flight sim replays them
  exactly.
* Note: the `Cockpit` shape still links the native window calls, so
  `sortie(...)` programs build on Windows only until the Linux and macOS
  window backends arrive with Freak-lang 0.17.

## 0.2.0 "kyuushin"

* Real text editing: a UTF-8 caret moved with Left/Right, Up/Down jumping to
  the start or end, click to place the caret, Delete as well as Backspace,
  and long text scrolling horizontally. Placeholders and password fields via
  `cockpit_widget_input_ex`.
* Keyboard focus: Tab and Shift+Tab move between inputs (wrapping at the
  ends), Enter submits (`cockpit_widget_input_submitted`), Escape releases the
  keyboard.
* Shortcuts: `cockpit_ui_shortcut(key, ctrl, shift, alt)` plus key helpers
  (`cockpit_key_letter`, `cockpit_key_digit`, `cockpit_key_function`, arrows,
  Enter, Escape, Tab, Space, Delete, Backspace) and `cockpit_ui_key_down` /
  `cockpit_ui_key_pressed`.
* New controls: radio groups, an animated toggle, a number stepper, a
  scrollable selectable list with arrow-key movement, collapsible sections
  and badges.
* Charts: sparklines and bar charts.
* Toasts that slide in and fade out (`cockpit_toast_info` / `_success` /
  `_danger` / `_timed`).
* Layout: grids and start/center/end aligned rows.
* Themes: the red-on-black `muvluv` theme, `cockpit_theme_for_mood`, and
  `cockpit_color_mix`.
* Motion: easing curves (`cockpit_ease_*`), `cockpit_lerp`,
  `cockpit_approach`, and per-id tweens (`cockpit_animate`). Buttons fade on
  hover.
* New example: `examples/mission_control.fk`, a dashboard using all of it.
* Behaviour changes: clicking in a text field now puts the caret where you
  click (it used to jump to the end), and buttons behind an open modal no
  longer light up on hover.
* Collapsing headers draw `>` / `v` and password fields draw `*`, all ASCII,
  because the Windows backend still draws text through the ANSI calls.

## 0.1.0

* First release on the Hangar registry: COCKPIT, the procedural
  immediate-mode UI package for the V3 compiler (Windows backend).
* Single-window façade (`cockpit_ui_open`, `begin_frame`/`end_frame`), owned
  integer/bool/word collections, nested row and column layout, four themes
  (dark, light, terminal, alternative), and indexed event processing.
* Widgets: labels, headings, buttons, checkboxes, text inputs, sliders,
  separators, progress bars, tabs, popup dropdowns, clipped panels and
  scrolling, tooltips, and modal input capture.
