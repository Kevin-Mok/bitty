#ifndef BITTY_X11_H
#define BITTY_X11_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Open a 32-bit ARGB X11 window filled with the theme background. Returns an
   opaque handle, or 0 on failure. */
uint64_t bitty_x11_create(uint32_t width, uint32_t height, uint8_t alpha,
                          uint8_t bg_r, uint8_t bg_g, uint8_t bg_b);
/* Wait for MapNotify. Returns 0 once mapped, nonzero on timeout or error. */
int32_t bitty_x11_wait_mapped(uint64_t handle, uint32_t timeout_ms);
/* Resize the window and repaint. Returns 0 on success. */
int32_t bitty_x11_resize(uint64_t handle, uint32_t width, uint32_t height);
/* Pump events for `hold_ms`, repainting on expose and configure. Returns 0. */
int32_t bitty_x11_hold(uint64_t handle, uint32_t hold_ms);
/* Block until the X connection, stdin or one of `pty_count` PTY masters is
   ready, until `timeout_ms` expires, or until the window is closed. X events
   are drained before returning. `ready` receives [flags, count, indices...]
   and must hold at least `pty_count + 2` entries; flags are 1 for X activity,
   2 for readable stdin and 4 for stdin hangup. Returns 0, 3 on window delete
   and 2 on error. */
int32_t bitty_x11_wait(uint64_t handle, const int32_t *pty_fds, uint64_t pty_count,
                       int32_t stdin_fd, uint32_t timeout_ms,
                       uint32_t *ready, uint64_t ready_len);
/* Destroy the window and close the display. Returns 0 on success. */
int32_t bitty_x11_close(uint64_t handle);

/* Observation helpers used by tests and later cards. 0 when the handle is dead. */
uint32_t bitty_x11_depth(uint64_t handle);
uint32_t bitty_x11_alpha(uint64_t handle);
uint64_t bitty_x11_geometry(uint64_t handle); /* width in high 32 bits, height in low */
uint64_t bitty_x11_window(uint64_t handle);
int32_t bitty_x11_mapped(uint64_t handle);
int32_t bitty_x11_set_alpha(uint64_t handle, uint8_t alpha);

/* Publish the focused shell title to i3 (WM_NAME and _NET_WM_NAME). */
int32_t bitty_x11_set_title(uint64_t handle, const uint8_t *text, uint64_t len);

/* Input queue scenarios: pop the oldest event and then read its fields. */
uint32_t bitty_x11_input_pending(uint64_t handle);
int32_t bitty_x11_input_next(uint64_t handle); /* kind, 0 when empty */
uint32_t bitty_x11_input_mods(uint64_t handle);
uint32_t bitty_x11_input_keysym(uint64_t handle);
uint32_t bitty_x11_input_button(uint64_t handle);
int32_t bitty_x11_input_x(uint64_t handle);
int32_t bitty_x11_input_y(uint64_t handle);
int32_t bitty_x11_input_state(uint64_t handle); /* focus: 1 in, 0 out */
int32_t bitty_x11_focused(uint64_t handle);
/* Repaint requests since the last call, then reset. */
uint32_t bitty_x11_damage(uint64_t handle);
/* 0 hands repaints to a renderer; 1 restores the flat background repaint. */
int32_t bitty_x11_set_autopaint(uint64_t handle, int32_t on);

#ifdef __cplusplus
}
#endif

#endif
