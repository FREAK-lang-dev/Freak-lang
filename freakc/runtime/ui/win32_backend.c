/* ================================================================== */
/*  FREAK UI — Win32/GDI Backend (Phase MA)                            */
/*                                                                     */
/*  Implements freak_ui_platform.h using Win32 APIs:                   */
/*    - CreateWindowEx for window management                           */
/*    - DIBSection pixel buffer for shapes/rects                       */
/*    - GDI for text rendering (TextOut with system fonts)             */
/*    - Win32 message loop for keyboard/mouse/resize events            */
/* ================================================================== */

#include "freak_ui_platform.h"

#ifdef _WIN32

#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <limits.h>

/* ------------------------------------------------------------------ */
/*  Internal state                                                     */
/* ------------------------------------------------------------------ */

typedef struct {
    int64_t handle;     /* Never reused; HWND remains private. */
    HWND hwnd;
    HDC  mem_dc;        /* Off-screen DC for pixel buffer */
    HBITMAP hbm;        /* DIBSection bitmap */
    uint32_t* pixels;   /* Pointer to pixel data (BGRA, top-down) */
    int width;
    int height;
    int resizable;
    bool quit_requested;
    bool focused;
    bool clip_active;
    bool gdi_clip_ready;
    int64_t clip_x, clip_y, clip_w, clip_h;
    RECT clip;         /* Effective half-open client/pixel bounds. */

    /* GDI drawing state — we overlay GDI text on top of the pixel buffer */
    HDC gdi_dc;         /* Second off-screen DC for GDI drawing */
    HBITMAP gdi_hbm;

    /* Event buffer */
    freak_ui_event events[FREAK_UI_MAX_EVENTS];
    int event_count;
} freak_ui_window;

/* Single window for now (matches the plan's Phase A scope) */
static freak_ui_window* g_win = NULL;
static int64_t g_last_handle = 0;

static bool valid_window(int64_t handle) {
    return g_win && handle > 0 && handle == g_win->handle && g_win->hwnd;
}

static int64_t extent_end(int64_t start, int64_t length) {
    return start > INT64_MAX - length ? INT64_MAX : start + length;
}

static RECT client_rect(int64_t x, int64_t y, int64_t width, int64_t height) {
    RECT rect = {0, 0, 0, 0};
    if (!g_win || width <= 0 || height <= 0) return rect;
    int64_t right = extent_end(x, width), bottom = extent_end(y, height);
    if (x < 0) x = 0;
    if (y < 0) y = 0;
    if (right > g_win->width) right = g_win->width;
    if (bottom > g_win->height) bottom = g_win->height;
    if (x >= right || y >= bottom) return rect;
    rect.left = (LONG)x; rect.top = (LONG)y;
    rect.right = (LONG)right; rect.bottom = (LONG)bottom;
    return rect;
}

static void apply_clip(void) {
    if (!g_win) return;
    g_win->clip = g_win->clip_active ?
        client_rect(g_win->clip_x, g_win->clip_y, g_win->clip_w, g_win->clip_h) :
        client_rect(0, 0, g_win->width, g_win->height);
    g_win->gdi_clip_ready = false;
    if (!g_win->mem_dc) return;
    GdiFlush();
    if (SelectClipRgn(g_win->mem_dc, NULL) == ERROR) return;
    RECT r = g_win->clip;
    g_win->gdi_clip_ready = IntersectClipRect(
        g_win->mem_dc, r.left, r.top, r.right, r.bottom) != ERROR;
}

static bool resize_buffer(HWND hwnd, int width, int height) {
    if (width <= 0 || height <= 0 ||
        (size_t)width > SIZE_MAX / sizeof(uint32_t) / (size_t)height) return false;
    HDC dc = GetDC(hwnd);
    if (!dc) return false;
    HDC next_dc = CreateCompatibleDC(dc);
    BITMAPINFO bmi = {0};
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = width;
    bmi.bmiHeader.biHeight = -height;
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;
    uint32_t* next_pixels = NULL;
    HBITMAP next_bitmap = next_dc ? CreateDIBSection(
        dc, &bmi, DIB_RGB_COLORS, (void**)&next_pixels, NULL, 0) : NULL;
    ReleaseDC(hwnd, dc);
    if (!next_dc || !next_bitmap || !next_pixels ||
        !SelectObject(next_dc, next_bitmap)) {
        if (next_dc) DeleteDC(next_dc);
        if (next_bitmap) DeleteObject(next_bitmap);
        return false;
    }
    GdiFlush();
    if (g_win->mem_dc) DeleteDC(g_win->mem_dc);
    if (g_win->hbm) DeleteObject(g_win->hbm);
    g_win->mem_dc = next_dc;
    g_win->hbm = next_bitmap;
    g_win->pixels = next_pixels;
    g_win->width = width;
    g_win->height = height;
    apply_clip();
    return true;
}

/* ------------------------------------------------------------------ */
/*  Event buffering                                                    */
/* ------------------------------------------------------------------ */

static void push_event(freak_ui_window* w, freak_ui_event ev) {
    if (w->event_count < FREAK_UI_MAX_EVENTS) {
        w->events[w->event_count++] = ev;
    }
}

static int64_t vk_to_freak_key(WPARAM vk) {
    if (vk >= 'A' && vk <= 'Z') return FREAK_KEY_A + (vk - 'A');
    if (vk >= '0' && vk <= '9') return FREAK_KEY_0 + (vk - '0');
    if (vk >= VK_F1 && vk <= VK_F12) return FREAK_KEY_F1 + (vk - VK_F1);
    switch (vk) {
        case VK_RETURN:    return FREAK_KEY_ENTER;
        case VK_ESCAPE:    return FREAK_KEY_ESCAPE;
        case VK_SPACE:     return FREAK_KEY_SPACE;
        case VK_TAB:       return FREAK_KEY_TAB;
        case VK_BACK:      return FREAK_KEY_BACKSPACE;
        case VK_DELETE:    return FREAK_KEY_DELETE;
        case VK_UP:        return FREAK_KEY_UP;
        case VK_DOWN:      return FREAK_KEY_DOWN;
        case VK_LEFT:      return FREAK_KEY_LEFT;
        case VK_RIGHT:     return FREAK_KEY_RIGHT;
        case VK_SHIFT:
        case VK_LSHIFT:
        case VK_RSHIFT:    return FREAK_KEY_SHIFT;
        case VK_CONTROL:
        case VK_LCONTROL:
        case VK_RCONTROL:  return FREAK_KEY_CTRL;
        case VK_MENU:
        case VK_LMENU:
        case VK_RMENU:     return FREAK_KEY_ALT;
        default:           return FREAK_KEY_UNKNOWN;
    }
}

/* ------------------------------------------------------------------ */
/*  Window procedure                                                   */
/* ------------------------------------------------------------------ */

static LRESULT CALLBACK FreakWndProc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    if (!g_win) return DefWindowProcA(hwnd, msg, wParam, lParam);

    freak_ui_event ev = {0};

    switch (msg) {
        case WM_ERASEBKGND:
            return 1; /* Suppress default erase to prevent white flash on resize */

        case WM_CLOSE:
            ev.kind = FREAK_UI_EVENT_QUIT;
            push_event(g_win, ev);
            g_win->quit_requested = true;
            return 0;

        case WM_DESTROY:
            g_win->quit_requested = true;
            return 0;

        case WM_KEYDOWN:
        case WM_SYSKEYDOWN:
            ev.kind = FREAK_UI_EVENT_KEY;
            ev.key = vk_to_freak_key(wParam);
            ev.pressed = 1;
            ev.repeat = (lParam & 0x40000000) ? 1 : 0;
            push_event(g_win, ev);
            return 0;

        case WM_KEYUP:
        case WM_SYSKEYUP:
            ev.kind = FREAK_UI_EVENT_KEY;
            ev.key = vk_to_freak_key(wParam);
            ev.pressed = 0;
            ev.repeat = 0;
            push_event(g_win, ev);
            return 0;

        case WM_CHAR:
            if (wParam >= 32) { /* skip control chars */
                ev.kind = FREAK_UI_EVENT_CHAR;
                ev.character = (int64_t)wParam;
                push_event(g_win, ev);
            }
            return 0;

        case WM_LBUTTONDOWN:
        case WM_LBUTTONUP:
            ev.kind = FREAK_UI_EVENT_MOUSE;
            ev.mouse_x = (int64_t)LOWORD(lParam);
            ev.mouse_y = (int64_t)HIWORD(lParam);
            ev.button = FREAK_MOUSE_LEFT;
            ev.pressed = (msg == WM_LBUTTONDOWN) ? 1 : 0;
            push_event(g_win, ev);
            return 0;

        case WM_RBUTTONDOWN:
        case WM_RBUTTONUP:
            ev.kind = FREAK_UI_EVENT_MOUSE;
            ev.mouse_x = (int64_t)LOWORD(lParam);
            ev.mouse_y = (int64_t)HIWORD(lParam);
            ev.button = FREAK_MOUSE_RIGHT;
            ev.pressed = (msg == WM_RBUTTONDOWN) ? 1 : 0;
            push_event(g_win, ev);
            return 0;

        case WM_MBUTTONDOWN:
        case WM_MBUTTONUP:
            ev.kind = FREAK_UI_EVENT_MOUSE;
            ev.mouse_x = (int64_t)LOWORD(lParam);
            ev.mouse_y = (int64_t)HIWORD(lParam);
            ev.button = FREAK_MOUSE_MIDDLE;
            ev.pressed = (msg == WM_MBUTTONDOWN) ? 1 : 0;
            push_event(g_win, ev);
            return 0;

        case WM_MOUSEMOVE:
            ev.kind = FREAK_UI_EVENT_MOUSE;
            ev.mouse_x = (int64_t)LOWORD(lParam);
            ev.mouse_y = (int64_t)HIWORD(lParam);
            ev.button = FREAK_MOUSE_NONE;
            ev.pressed = 0;
            push_event(g_win, ev);
            return 0;

        case WM_MOUSEWHEEL:
            ev.kind = FREAK_UI_EVENT_SCROLL;
            {
                POINT pt;
                pt.x = (int)(short)LOWORD(lParam);
                pt.y = (int)(short)HIWORD(lParam);
                ScreenToClient(hwnd, &pt);
                ev.mouse_x = pt.x;
                ev.mouse_y = pt.y;
            }
            ev.scroll_dy = (int64_t)(GET_WHEEL_DELTA_WPARAM(wParam) / WHEEL_DELTA);
            ev.scroll_dx = 0;
            push_event(g_win, ev);
            return 0;

        case WM_SIZE:
            if (wParam != SIZE_MINIMIZED) {
                int new_w = LOWORD(lParam);
                int new_h = HIWORD(lParam);
                if (g_win->hwnd && new_w > 0 && new_h > 0 &&
                    (new_w != g_win->width || new_h != g_win->height)) {
                    if (!resize_buffer(hwnd, new_w, new_h)) {
                        g_win->quit_requested = true;
                        return 0;
                    }
                    ev.kind = FREAK_UI_EVENT_RESIZE;
                    ev.width = new_w;
                    ev.height = new_h;
                    push_event(g_win, ev);
                }
            }
            return 0;

        case WM_SETFOCUS:
            ev.kind = FREAK_UI_EVENT_FOCUS;
            ev.gained = 1;
            push_event(g_win, ev);
            g_win->focused = true;
            return 0;

        case WM_KILLFOCUS:
            ev.kind = FREAK_UI_EVENT_FOCUS;
            ev.gained = 0;
            push_event(g_win, ev);
            g_win->focused = false;
            return 0;

        default:
            break;
    }
    return DefWindowProcA(hwnd, msg, wParam, lParam);
}

/* ------------------------------------------------------------------ */
/*  Window lifecycle                                                   */
/* ------------------------------------------------------------------ */

int64_t freak_ui_create_window(const char* title, int64_t width, int64_t height, int64_t resizable) {
    if (g_win || g_last_handle == INT64_MAX || width <= 0 || height <= 0 ||
        width > INT_MAX || height > INT_MAX) return 0;
    if (!title) title = "FREAK UI";

    g_win = (freak_ui_window*)calloc(1, sizeof(freak_ui_window));
    if (!g_win) return 0;
    g_win->handle = ++g_last_handle;

    g_win->width = (int)width;
    g_win->height = (int)height;
    g_win->resizable = (int)resizable;

    WNDCLASSA wc = {0};
    wc.style = CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = FreakWndProc;
    wc.hInstance = GetModuleHandle(NULL);
    wc.lpszClassName = "FreakUIClass";
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.hbrBackground = (HBRUSH)(COLOR_WINDOW + 1);
    RegisterClassA(&wc);

    DWORD style = resizable ? WS_OVERLAPPEDWINDOW : (WS_OVERLAPPEDWINDOW & ~(WS_THICKFRAME | WS_MAXIMIZEBOX));
    RECT rect = {0, 0, g_win->width, g_win->height};
    AdjustWindowRect(&rect, style, FALSE);

    g_win->hwnd = CreateWindowExA(
        0,
        "FreakUIClass",
        title,
        style,
        CW_USEDEFAULT, CW_USEDEFAULT,
        rect.right - rect.left,
        rect.bottom - rect.top,
        NULL, NULL, wc.hInstance, NULL
    );

    if (!g_win->hwnd) {
        free(g_win);
        g_win = NULL;
        return 0;
    }

    RECT client;
    if (!GetClientRect(g_win->hwnd, &client) ||
        !resize_buffer(g_win->hwnd, client.right, client.bottom)) {
        freak_ui_destroy_window(g_win->handle);
        return 0;
    }

    /* Do NOT show the window yet — let the caller decide with show_window */
    g_win->focused = false;

    return g_win->handle;
}

void freak_ui_destroy_window(int64_t handle) {
    if (!valid_window(handle)) return;
    GdiFlush();
    if (g_win->mem_dc) DeleteDC(g_win->mem_dc);
    if (g_win->hbm) DeleteObject(g_win->hbm);
    if (g_win->hwnd) DestroyWindow(g_win->hwnd);
    free(g_win);
    g_win = NULL;
}

void freak_ui_show_window(int64_t handle) {
    if (!valid_window(handle)) return;
    ShowWindow(g_win->hwnd, SW_SHOW);
    UpdateWindow(g_win->hwnd);
    g_win->focused = true;
}

void freak_ui_set_title(int64_t handle, const char* title) {
    if (!valid_window(handle)) return;
    if (!title) title = "";
    SetWindowTextA(g_win->hwnd, title);
}

int64_t freak_ui_window_should_close(int64_t handle) {
    if (!valid_window(handle)) return 1;
    return g_win->quit_requested ? 1 : 0;
}

/* ------------------------------------------------------------------ */
/*  Event loop                                                         */
/* ------------------------------------------------------------------ */

int64_t freak_ui_poll_events(int64_t handle) {
    if (!valid_window(handle)) return -1;

    g_win->event_count = 0;

    MSG msg;
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT) {
            g_win->quit_requested = true;
            freak_ui_event ev = {0};
            ev.kind = FREAK_UI_EVENT_QUIT;
            push_event(g_win, ev);
            return -1;
        }
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }

    if (g_win->quit_requested) return -1;
    return (int64_t)g_win->event_count;
}

/* Event accessors — index into the per-frame event buffer */
int64_t freak_ui_event_kind(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return FREAK_UI_EVENT_NONE;
    return g_win->events[index].kind;
}
int64_t freak_ui_event_key(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].key;
}
int64_t freak_ui_event_pressed(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].pressed;
}
int64_t freak_ui_event_repeat(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].repeat;
}
int64_t freak_ui_event_character(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].character;
}
int64_t freak_ui_event_mouse_x(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].mouse_x;
}
int64_t freak_ui_event_mouse_y(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].mouse_y;
}
int64_t freak_ui_event_button(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].button;
}
int64_t freak_ui_event_scroll_dy(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].scroll_dy;
}
int64_t freak_ui_event_width(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].width;
}
int64_t freak_ui_event_height(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].height;
}
int64_t freak_ui_event_gained(int64_t index) {
    if (!g_win || index < 0 || index >= g_win->event_count) return 0;
    return g_win->events[index].gained;
}

/* ------------------------------------------------------------------ */
/*  Frame control                                                      */
/* ------------------------------------------------------------------ */

void freak_ui_begin_frame(int64_t handle) {
    if (!valid_window(handle)) return;
    freak_ui_reset_clip(handle);
    /* Auto-show the window on first frame if not yet visible */
    if (g_win && g_win->hwnd && !IsWindowVisible(g_win->hwnd)) {
        ShowWindow(g_win->hwnd, SW_SHOW);
        UpdateWindow(g_win->hwnd);
        g_win->focused = true;
    }
}

void freak_ui_end_frame(int64_t handle) {
    if (!valid_window(handle) || !g_win->mem_dc) return;

    HDC hdc = GetDC(g_win->hwnd);
    BitBlt(hdc, 0, 0, g_win->width, g_win->height, g_win->mem_dc, 0, 0, SRCCOPY);
    ReleaseDC(g_win->hwnd, hdc);

    /* ~60 FPS frame cap (naive but functional for Phase MA) */
    Sleep(16);
}

/* ------------------------------------------------------------------ */
/*  Drawing — pixel buffer operations                                  */
/* ------------------------------------------------------------------ */

static inline void set_pixel(int x, int y, uint32_t color) {
    if (!g_win || !g_win->pixels) return;
    if (x < 0 || x >= g_win->width || y < 0 || y >= g_win->height) return;
    if (x < g_win->clip.left || x >= g_win->clip.right ||
        y < g_win->clip.top || y >= g_win->clip.bottom) return;
    g_win->pixels[(size_t)y * g_win->width + x] = color;
}

void freak_ui_set_clip(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height) {
    if (!valid_window(handle)) return;
    g_win->clip_active = true;
    g_win->clip_x = x; g_win->clip_y = y;
    g_win->clip_w = width; g_win->clip_h = height;
    apply_clip();
}

void freak_ui_reset_clip(int64_t handle) {
    if (!valid_window(handle)) return;
    g_win->clip_active = false;
    apply_clip();
}

static inline uint32_t make_bgr(int64_t r, int64_t g, int64_t b) {
    return ((uint32_t)(r & 0xFF) << 16) | ((uint32_t)(g & 0xFF) << 8) | (uint32_t)(b & 0xFF);
}

void freak_ui_clear(int64_t handle, int64_t r, int64_t g, int64_t b, int64_t a) {
    if (!valid_window(handle)) return;
    freak_ui_fill_rect(handle, 0, 0, g_win->width, g_win->height, r, g, b, a);
}

void freak_ui_fill_rect(int64_t handle, int64_t x, int64_t y, int64_t w, int64_t h,
                        int64_t r, int64_t g, int64_t b, int64_t a) {
    if (!valid_window(handle) || !g_win->pixels) return;
    RECT requested = client_rect(x, y, w, h), visible;
    if (!IntersectRect(&visible, &requested, &g_win->clip)) return;
    GdiFlush();

    uint32_t color = make_bgr(r, g, b);
    uint32_t* p = g_win->pixels;
    for (int row = visible.top; row < visible.bottom; row++) {
        for (int col = visible.left; col < visible.right; col++) {
            p[(size_t)row * g_win->width + col] = color;
        }
    }
}

void freak_ui_draw_pixels(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                          const uint8_t* rgba, int64_t length) {
    if (!valid_window(handle) || !g_win->pixels || !rgba) return;
    /* Both sides fit in a window (int), so the product cannot overflow. */
    if (width <= 0 || height <= 0 || width > INT_MAX || height > INT_MAX) return;
    if (length < 0 || (uint64_t)length / 4u / (uint64_t)width < (uint64_t)height) return;
    RECT requested = client_rect(x, y, width, height), visible;
    if (!IntersectRect(&visible, &requested, &g_win->clip)) return;
    GdiFlush();

    uint32_t* p = g_win->pixels;
    for (int row = visible.top; row < visible.bottom; row++) {
        const uint8_t* src = rgba + (((size_t)(row - y) * (size_t)width) + (size_t)(visible.left - x)) * 4u;
        uint32_t* dst = p + (size_t)row * g_win->width + visible.left;
        for (int col = visible.left; col < visible.right; col++) {
            *dst++ = ((uint32_t)src[0] << 16) | ((uint32_t)src[1] << 8) | (uint32_t)src[2];
            src += 4;
        }
    }
}

void freak_ui_move_pixels(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                          int64_t dx, int64_t dy) {
    if (!valid_window(handle) || !g_win->pixels) return;
    /* A move of a whole window or more shows nothing of the source. */
    if (dx <= -(int64_t)g_win->width || dx >= g_win->width ||
        dy <= -(int64_t)g_win->height || dy >= g_win->height) return;
    RECT source = client_rect(x, y, width, height), moved, visible;
    if (IsRectEmpty(&source)) return;
    moved.left = source.left + (LONG)dx; moved.right = source.right + (LONG)dx;
    moved.top = source.top + (LONG)dy; moved.bottom = source.bottom + (LONG)dy;
    if (!IntersectRect(&visible, &moved, &g_win->clip)) return;
    GdiFlush();

    uint32_t* p = g_win->pixels;
    size_t count = (size_t)(visible.right - visible.left) * sizeof(uint32_t);
    /* Walk rows away from the destination so overlapping rows are read
       before they are written; memmove handles overlap within a row. */
    int rows = visible.bottom - visible.top;
    for (int i = 0; i < rows; i++) {
        int row = dy > 0 ? visible.bottom - 1 - i : visible.top + i;
        uint32_t* dst = p + (size_t)row * g_win->width + visible.left;
        const uint32_t* src = p + (size_t)(row - dy) * g_win->width + (visible.left - dx);
        memmove(dst, src, count);
    }
}

void freak_ui_stroke_rect(int64_t handle, int64_t x, int64_t y, int64_t w, int64_t h,
                          int64_t r, int64_t g, int64_t b, int64_t a, int64_t thickness) {
    if (!valid_window(handle) || w <= 0 || h <= 0) return;
    int64_t t = thickness;
    if (t < 1) t = 1;
    int64_t horizontal = t < h ? t : h;
    int64_t vertical = t < w ? t : w;
    /* Top */
    freak_ui_fill_rect(handle, x, y, w, horizontal, r, g, b, a);
    /* Bottom */
    freak_ui_fill_rect(handle, x, extent_end(y, h - horizontal), w, horizontal, r, g, b, a);
    /* Left */
    freak_ui_fill_rect(handle, x, y, vertical, h, r, g, b, a);
    /* Right */
    freak_ui_fill_rect(handle, extent_end(x, w - vertical), y, vertical, h, r, g, b, a);
}

void freak_ui_fill_circle(int64_t handle, int64_t cx, int64_t cy, int64_t radius,
                          int64_t r, int64_t g, int64_t b, int64_t a) {
    if (!valid_window(handle) || !g_win->pixels) return;
    GdiFlush();

    int rad = (int)radius;
    uint32_t color = make_bgr(r, g, b);
    int rad_sq = rad * rad;

    for (int dy = -rad; dy <= rad; dy++) {
        for (int dx = -rad; dx <= rad; dx++) {
            if (dx * dx + dy * dy <= rad_sq) {
                set_pixel((int)cx + dx, (int)cy + dy, color);
            }
        }
    }
}

void freak_ui_draw_line(int64_t handle, int64_t x1, int64_t y1, int64_t x2, int64_t y2,
                        int64_t r, int64_t g, int64_t b, int64_t a, int64_t thickness) {
    if (!valid_window(handle) || !g_win->pixels) return;
    GdiFlush();

    /* Bresenham's line algorithm */
    int ix1 = (int)x1, iy1 = (int)y1, ix2 = (int)x2, iy2 = (int)y2;
    uint32_t color = make_bgr(r, g, b);
    int t = (int)thickness;
    if (t < 1) t = 1;
    int half_t = t / 2;

    int dx = abs(ix2 - ix1);
    int dy = -abs(iy2 - iy1);
    int sx = ix1 < ix2 ? 1 : -1;
    int sy = iy1 < iy2 ? 1 : -1;
    int err = dx + dy;

    while (1) {
        /* Draw a square of pixels for thickness */
        for (int ty = -half_t; ty <= half_t; ty++) {
            for (int tx = -half_t; tx <= half_t; tx++) {
                set_pixel(ix1 + tx, iy1 + ty, color);
            }
        }
        if (ix1 == ix2 && iy1 == iy2) break;
        int e2 = 2 * err;
        if (e2 >= dy) { err += dy; ix1 += sx; }
        if (e2 <= dx) { err += dx; iy1 += sy; }
    }
}

/* ------------------------------------------------------------------ */
/*  Drawing — GDI text rendering                                       */
/* ------------------------------------------------------------------ */

static HFONT create_font(int64_t font_size, int64_t bold, int64_t italic) {
    return CreateFontA(
        -(int)font_size,         /* height (negative = character height) */
        0,                       /* width (0 = auto) */
        0, 0,                    /* escapement, orientation */
        bold ? FW_BOLD : FW_NORMAL,
        italic ? TRUE : FALSE,
        FALSE, FALSE,            /* underline, strikeout */
        DEFAULT_CHARSET,
        OUT_TT_PRECIS,
        CLIP_DEFAULT_PRECIS,
        CLEARTYPE_QUALITY,       /* ClearType for smooth text */
        DEFAULT_PITCH | FF_DONTCARE,
        "Segoe UI"               /* Default Windows UI font */
    );
}

int64_t freak_ui_draw_text(int64_t handle, const char* text, int64_t x, int64_t y,
                           int64_t r, int64_t g, int64_t b, int64_t font_size,
                           int64_t bold, int64_t italic) {
    if (!valid_window(handle) || !g_win->mem_dc || !text) return 0;

    HFONT font = create_font(font_size, bold, italic);
    HFONT old_font = (HFONT)SelectObject(g_win->mem_dc, font);

    SetTextColor(g_win->mem_dc, RGB((int)r, (int)g, (int)b));
    SetBkMode(g_win->mem_dc, TRANSPARENT);

    int len = (int)strlen(text);
    SIZE sz;
    GetTextExtentPoint32A(g_win->mem_dc, text, len, &sz);
    if (g_win->gdi_clip_ready && x >= INT_MIN && x <= INT_MAX &&
        y >= INT_MIN && y <= INT_MAX) {
        TextOutA(g_win->mem_dc, (int)x, (int)y, text, len);
        GdiFlush();
    }

    SelectObject(g_win->mem_dc, old_font);
    DeleteObject(font);

    return (int64_t)sz.cx;
}

int64_t freak_ui_measure_text(const char* text, int64_t font_size, int64_t bold,
                              int64_t italic, int64_t* out_height) {
    if (!g_win || !g_win->mem_dc || !text) {
        if (out_height) *out_height = 0;
        return 0;
    }

    HFONT font = create_font(font_size, bold, italic);
    HFONT old_font = (HFONT)SelectObject(g_win->mem_dc, font);

    int len = (int)strlen(text);
    SIZE sz;
    GetTextExtentPoint32A(g_win->mem_dc, text, len, &sz);

    SelectObject(g_win->mem_dc, old_font);
    DeleteObject(font);

    if (out_height) *out_height = (int64_t)sz.cy;
    return (int64_t)sz.cx;
}

/* ------------------------------------------------------------------ */
/*  Window state queries                                               */
/* ------------------------------------------------------------------ */

int64_t freak_ui_get_width(int64_t handle) {
    return valid_window(handle) ? (int64_t)g_win->width : 0;
}

int64_t freak_ui_get_height(int64_t handle) {
    return valid_window(handle) ? (int64_t)g_win->height : 0;
}

/* ------------------------------------------------------------------ */
/*  freak_word wrapper functions                                       */
/*  These accept freak_word (fat string) and extract .data for the     */
/*  underlying const char* functions.                                  */
/* ------------------------------------------------------------------ */

#include "../freak_runtime.h"

int64_t freak_ui_create_window_word(freak_word title, int64_t width, int64_t height, int64_t resizable) {
    return freak_ui_create_window(title.data ? title.data : "FREAK UI", width, height, resizable);
}

void freak_ui_set_title_word(int64_t handle, freak_word title) {
    freak_ui_set_title(handle, title.data ? title.data : "");
}

int64_t freak_ui_draw_text_word(int64_t handle, freak_word text, int64_t x, int64_t y,
                                int64_t r, int64_t g, int64_t b, int64_t font_size,
                                int64_t bold, int64_t italic) {
    return freak_ui_draw_text(handle, text.data ? text.data : "", x, y, r, g, b, font_size, bold, italic);
}

void freak_ui_draw_pixels_buffer(int64_t handle, int64_t x, int64_t y, int64_t width, int64_t height,
                                 int64_t pixels) {
    int64_t length = 0;
    const uint8_t* data = freak_byte_buffer_view(pixels, &length);
    freak_ui_draw_pixels(handle, x, y, width, height, data, length);
}

int64_t freak_ui_measure_text_word(freak_word text, int64_t font_size, int64_t bold, int64_t italic) {
    if (!g_win || !text.data) return 0;
    HDC hdc = GetDC(g_win->hwnd);
    int weight = bold ? FW_BOLD : FW_NORMAL;
    HFONT hfont = CreateFontA(-(int)font_size, 0, 0, 0, weight, (DWORD)italic, 0, 0,
                              DEFAULT_CHARSET, 0, 0, CLEARTYPE_QUALITY, DEFAULT_PITCH, "Segoe UI");
    HFONT old = (HFONT)SelectObject(hdc, hfont);
    SIZE sz;
    GetTextExtentPoint32A(hdc, text.data, (int)text.length, &sz);
    SelectObject(hdc, old);
    DeleteObject(hfont);
    ReleaseDC(g_win->hwnd, hdc);
    return (int64_t)sz.cx;
}

#endif /* _WIN32 */
