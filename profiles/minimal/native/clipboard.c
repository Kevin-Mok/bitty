// Minimal profile: the X11 selection owner is disabled.
//
// `scripts/build --profile minimal` overlays this file over `native/clipboard.c`
// in a staged checkout. The symbols stay defined because `native/clipboard.blood`
// declares the service, and the session needs a non-zero handle to start.
// Copies fail closed, pastes read nothing, and no second X connection is opened.

#include <stdint.h>

uint64_t bitty_clipboard_open(void) { return 1u; }

int32_t bitty_clipboard_own(uint64_t handle, int32_t which, const uint8_t *text, uint64_t len) {
    (void)handle;
    (void)which;
    (void)text;
    (void)len;
    return 1;
}

int32_t bitty_clipboard_pump(uint64_t handle, uint32_t timeout_ms) {
    (void)handle;
    (void)timeout_ms;
    return 0;
}

int64_t bitty_clipboard_read(uint64_t handle, int32_t which, uint8_t *out, uint64_t cap,
                             uint32_t timeout_ms) {
    (void)handle;
    (void)which;
    (void)out;
    (void)cap;
    (void)timeout_ms;
    return 0;
}

int32_t bitty_clipboard_owned(uint64_t handle, int32_t which) {
    (void)handle;
    (void)which;
    return 0;
}

int32_t bitty_clipboard_close(uint64_t handle) {
    (void)handle;
    return 0;
}
