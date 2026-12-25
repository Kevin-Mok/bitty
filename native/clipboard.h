#ifndef BITTY_CLIPBOARD_H
#define BITTY_CLIPBOARD_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Minimal X11 selection owner and reader for Bitty's PRIMARY and CLIPBOARD
   selections. The handle owns its own display connection and a 1x1 InputOnly
   owner window, so `native/x11.c` and `native/render.c` stay untouched. */

/* Open the display connection and owner window. Returns 0 on failure. */
uint64_t bitty_clipboard_open(void);
/* Claim `which` (1 = PRIMARY, 2 = CLIPBOARD, 3 = both) with `text`. Returns 0
   on success. Texts longer than the internal store are rejected, not truncated. */
int32_t bitty_clipboard_own(uint64_t handle, int32_t which, const uint8_t *text, uint64_t len);
/* Serve queued SelectionRequest/SelectionClear events for up to `timeout_ms`.
   Returns the number of served requests, or -1 on a broken connection. */
int32_t bitty_clipboard_pump(uint64_t handle, uint32_t timeout_ms);
/* Read `which` into `out` (at most its length) within `timeout_ms`.
   Returns the byte count written, 0 when the selection is empty, -1 on a
   malformed reply, or -2 on timeout. Our own selection is served from memory. */
int64_t bitty_clipboard_read(uint64_t handle, int32_t which, uint8_t *out, uint64_t cap,
                             uint32_t timeout_ms);
/* 1 when this handle currently owns `which`. */
int32_t bitty_clipboard_owned(uint64_t handle, int32_t which);
/* Release both selections, destroy the owner window and close the display. */
int32_t bitty_clipboard_close(uint64_t handle);

#ifdef __cplusplus
}
#endif

#endif
