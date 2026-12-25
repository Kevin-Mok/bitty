// Bitty's bounded PNG loader for Kitty image transmissions.
//
// libpng expands palette, low-bit-depth, gray, tRNS and 16-bit inputs to
// 8-bit RGBA, so the renderer only ever sees one pixel format. Every dimension
// and output size is checked before allocation: the Kitty store already caps an
// image at 64M pixels, and this loader additionally caps each axis at 16384
// and refuses to write past the caller's buffer.
//
// The decoder is stateless: the app owns the returned pixel buffer and drops it
// when the emulator frees the image.

#define _DEFAULT_SOURCE

#include <png.h>
#include <setjmp.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BITTY_PNG_MAX_PIXELS (64ull * 1024ull * 1024ull)
#define BITTY_PNG_MAX_DIM 16384u

/* Mirror of app/images.blood's status codes. */
#define BITTY_PNG_ERR_INVALID (-1)
#define BITTY_PNG_ERR_FORMAT (-2)
#define BITTY_PNG_ERR_TOO_LARGE (-3)
#define BITTY_PNG_ERR_BUFFER (-4)
#define BITTY_PNG_ERR_NO_MEMORY (-5)
#define BITTY_PNG_ERR_DIMENSION (-6)

typedef struct BittyPngReader {
    const uint8_t *data;
    size_t len;
    size_t off;
} BittyPngReader;

static void bitty_png_read(png_structp png, png_bytep out, png_size_t count) {
    BittyPngReader *reader = (BittyPngReader *)png_get_io_ptr(png);
    if (reader == NULL || reader->off > reader->len || count > reader->len - reader->off) {
        png_error(png, "truncated png payload");
        return;
    }
    memcpy(out, reader->data + reader->off, count);
    reader->off += count;
}

int64_t bitty_png_decode(const uint8_t *png_data, uint64_t png_len, uint8_t *out,
                         uint64_t out_cap) {
    if (png_data == NULL || out == NULL || png_len < 8u) {
        return BITTY_PNG_ERR_INVALID;
    }
    if (png_sig_cmp((png_const_bytep)png_data, 0, 8) != 0) {
        return BITTY_PNG_ERR_INVALID;
    }

    png_structp png = png_create_read_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
    if (png == NULL) {
        return BITTY_PNG_ERR_NO_MEMORY;
    }
    png_infop info = png_create_info_struct(png);
    if (info == NULL) {
        png_destroy_read_struct(&png, NULL, NULL);
        return BITTY_PNG_ERR_NO_MEMORY;
    }

    BittyPngReader reader;
    reader.data = png_data;
    reader.len = (size_t)png_len;
    reader.off = 0;
    png_set_read_fn(png, &reader, bitty_png_read);

    if (setjmp(png_jmpbuf(png)) != 0) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_INVALID;
    }

    png_read_info(png, info);
    png_uint_32 width = png_get_image_width(png, info);
    png_uint_32 height = png_get_image_height(png, info);
    int bit_depth = png_get_bit_depth(png, info);
    int color_type = png_get_color_type(png, info);

    if (width == 0u || height == 0u) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_DIMENSION;
    }
    if (width > BITTY_PNG_MAX_DIM || height > BITTY_PNG_MAX_DIM
        || (uint64_t)width * (uint64_t)height > BITTY_PNG_MAX_PIXELS) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_TOO_LARGE;
    }
    uint64_t pixels = (uint64_t)width * (uint64_t)height;
    if (pixels > UINT64_MAX / 4u || out_cap < pixels * 4u) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_BUFFER;
    }

    if (bit_depth == 16) {
        png_set_strip_16(png);
    }
    if (color_type == PNG_COLOR_TYPE_PALETTE) {
        png_set_palette_to_rgb(png);
    }
    if (color_type == PNG_COLOR_TYPE_GRAY && bit_depth < 8) {
        png_set_expand_gray_1_2_4_to_8(png);
    }
    if (png_get_valid(png, info, PNG_INFO_tRNS) != 0) {
        png_set_tRNS_to_alpha(png);
    }
    if (color_type == PNG_COLOR_TYPE_GRAY || color_type == PNG_COLOR_TYPE_GRAY_ALPHA) {
        png_set_gray_to_rgb(png);
    }
    if ((color_type & PNG_COLOR_MASK_ALPHA) == 0
        && png_get_valid(png, info, PNG_INFO_tRNS) == 0) {
        png_set_add_alpha(png, 0xFFu, PNG_FILLER_AFTER);
    }
    png_set_interlace_handling(png);
    png_read_update_info(png, info);

    if (png_get_channels(png, info) != 4
        || png_get_rowbytes(png, info) != (size_t)width * 4u) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_FORMAT;
    }

    png_bytep *rows = (png_bytep *)malloc((size_t)height * sizeof(png_bytep));
    if (rows == NULL) {
        png_destroy_read_struct(&png, &info, NULL);
        return BITTY_PNG_ERR_NO_MEMORY;
    }
    for (png_uint_32 y = 0u; y < height; y++) {
        rows[y] = out + (size_t)y * (size_t)width * 4u;
    }
    png_read_image(png, rows);
    png_read_end(png, NULL);
    free(rows);
    png_destroy_read_struct(&png, &info, NULL);

    return ((int64_t)width << 32) | (int64_t)height;
}
