#ifndef BITTY_X11_H
#define BITTY_X11_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Open a 32-bit ARGB X11 window. Returns an opaque handle, or 0 on failure. */
uint64_t bitty_x11_create(uint32_t width, uint32_t height, uint8_t alpha);
/* Wait for MapNotify. Returns 0 once mapped, nonzero on timeout or error. */
int32_t bitty_x11_wait_mapped(uint64_t handle, uint32_t timeout_ms);
/* Resize the window and repaint. Returns 0 on success. */
int32_t bitty_x11_resize(uint64_t handle, uint32_t width, uint32_t height);
/* Pump events for `hold_ms`, repainting on expose and configure. Returns 0. */
int32_t bitty_x11_hold(uint64_t handle, uint32_t hold_ms);
/* Destroy the window and close the display. Returns 0 on success. */
int32_t bitty_x11_close(uint64_t handle);

/* Observation helpers used by tests and later cards. 0 when the handle is dead. */
uint32_t bitty_x11_depth(uint64_t handle);
uint32_t bitty_x11_alpha(uint64_t handle);
uint64_t bitty_x11_geometry(uint64_t handle); /* width in high 32 bits, height in low */
uint64_t bitty_x11_window(uint64_t handle);
int32_t bitty_x11_mapped(uint64_t handle);
int32_t bitty_x11_set_alpha(uint64_t handle, uint8_t alpha);

#ifdef __cplusplus
}
#endif

#endif
