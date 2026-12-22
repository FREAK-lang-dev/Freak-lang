/* V4 bridges for V3.5's ui:: builtins (std::ui).
 *
 * Each call is V3.5's own freak_ui_* entry point, so a V4 window behaves as a
 * V3.5 one: V4 passes every argument as int64_t, words are lent and read
 * through freak_llvm_word_view, and draw_pixels lends its ByteBuffer handle.
 *
 * This unit is a ui_source row of src/compiler/v4/native-runtime.manifest: it
 * is linked, with ui/win32_backend.c, only into a Windows program whose module
 * declares a freak_v4_ui_* symbol. V3.5 has no other backend, so on any other
 * target neither unit is linked and the linker names each missing
 * freak_v4_ui_* symbol the program calls.
 */
#include "freak_runtime.h"

int64_t freak_v4_ui_create_window(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_ui_create_window_word(freak_llvm_word_view(a0), a1, a2, a3); }
int64_t freak_v4_ui_poll_events(int64_t a0) { return freak_ui_poll_events(a0); }
int64_t freak_v4_ui_get_width(int64_t a0) { return freak_ui_get_width(a0); }
int64_t freak_v4_ui_get_height(int64_t a0) { return freak_ui_get_height(a0); }
void freak_v4_ui_destroy_window(int64_t a0) { freak_ui_destroy_window(a0); }
void freak_v4_ui_begin_frame(int64_t a0) { freak_ui_begin_frame(a0); }
void freak_v4_ui_end_frame(int64_t a0) { freak_ui_end_frame(a0); }
void freak_v4_ui_reset_clip(int64_t a0) { freak_ui_reset_clip(a0); }
int64_t freak_v4_ui_event_kind(int64_t a0) { return freak_ui_event_kind(a0); }
int64_t freak_v4_ui_event_key(int64_t a0) { return freak_ui_event_key(a0); }
int64_t freak_v4_ui_event_pressed(int64_t a0) { return freak_ui_event_pressed(a0); }
int64_t freak_v4_ui_event_character(int64_t a0) { return freak_ui_event_character(a0); }
int64_t freak_v4_ui_event_mouse_x(int64_t a0) { return freak_ui_event_mouse_x(a0); }
int64_t freak_v4_ui_event_mouse_y(int64_t a0) { return freak_ui_event_mouse_y(a0); }
int64_t freak_v4_ui_event_button(int64_t a0) { return freak_ui_event_button(a0); }
int64_t freak_v4_ui_event_repeat(int64_t a0) { return freak_ui_event_repeat(a0); }
int64_t freak_v4_ui_event_scroll_dy(int64_t a0) { return freak_ui_event_scroll_dy(a0); }
int64_t freak_v4_ui_event_width(int64_t a0) { return freak_ui_event_width(a0); }
int64_t freak_v4_ui_event_height(int64_t a0) { return freak_ui_event_height(a0); }
int64_t freak_v4_ui_event_gained(int64_t a0) { return freak_ui_event_gained(a0); }
void freak_v4_ui_clear(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4) { freak_ui_clear(a0, a1, a2, a3, a4); }
void freak_v4_ui_set_clip(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4) { freak_ui_set_clip(a0, a1, a2, a3, a4); }
void freak_v4_ui_fill_rect(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6, int64_t a7, int64_t a8) { freak_ui_fill_rect(a0, a1, a2, a3, a4, a5, a6, a7, a8); }
void freak_v4_ui_stroke_rect(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6, int64_t a7, int64_t a8, int64_t a9) { freak_ui_stroke_rect(a0, a1, a2, a3, a4, a5, a6, a7, a8, a9); }
void freak_v4_ui_draw_line(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6, int64_t a7, int64_t a8, int64_t a9) { freak_ui_draw_line(a0, a1, a2, a3, a4, a5, a6, a7, a8, a9); }
void freak_v4_ui_fill_circle(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6, int64_t a7) { freak_ui_fill_circle(a0, a1, a2, a3, a4, a5, a6, a7); }
void freak_v4_ui_draw_pixels(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5) { freak_ui_draw_pixels_buffer(a0, a1, a2, a3, a4, a5); }
void freak_v4_ui_move_pixels(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6) { freak_ui_move_pixels(a0, a1, a2, a3, a4, a5, a6); }
int64_t freak_v4_ui_draw_text(int64_t a0, int64_t a1, int64_t a2, int64_t a3, int64_t a4, int64_t a5, int64_t a6, int64_t a7, int64_t a8, int64_t a9) { return freak_ui_draw_text_word(a0, freak_llvm_word_view(a1), a2, a3, a4, a5, a6, a7, a8, a9); }
int64_t freak_v4_ui_measure_text(int64_t a0, int64_t a1, int64_t a2, int64_t a3) { return freak_ui_measure_text_word(freak_llvm_word_view(a0), a1, a2, a3); }
