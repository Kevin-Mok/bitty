// Minimal profile: PNG decoding is disabled, so libpng and zlib are not linked.
//
// `scripts/build --profile minimal` overlays this file over `native/png.c` in a
// staged checkout. The symbol stays defined because `native/png.blood` declares
// the service; every PNG transfer is refused with the format code the app
// already understands. Raw RGBA/RGB Kitty payloads do not need the native
// decoder and keep working.

#include <stddef.h>
#include <stdint.h>

/* Mirror of app/images.blood's status codes. */
#define BITTY_PNG_ERR_INVALID (-1)
#define BITTY_PNG_ERR_FORMAT (-2)

int64_t bitty_png_decode(const uint8_t *png_data, uint64_t png_len, uint8_t *out,
                         uint64_t out_cap) {
    (void)out;
    (void)out_cap;
    if (png_data == NULL || png_len < 8u) {
        return BITTY_PNG_ERR_INVALID;
    }
    return BITTY_PNG_ERR_FORMAT;
}
