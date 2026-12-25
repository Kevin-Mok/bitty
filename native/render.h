#ifndef BITTY_RENDER_H
#define BITTY_RENDER_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Xft rendering surface attached to a window created by native/x11.c.
   Bitty opens its own display connection and keeps the window handle opaque. */
uint64_t bitty_render_open(uint64_t x11_handle);
/* Cell metrics: cell width in the high 32 bits, cell height in the low 32 bits. */
uint64_t bitty_render_metrics(uint64_t render);
/* Baseline distance from the cell top, in pixels. */
uint32_t bitty_render_ascent(uint64_t render);
/* Follow a window resize. Returns 0 on success. */
int32_t bitty_render_resize(uint64_t render, uint32_t width, uint32_t height);
/* Replace the whole surface with one premultiplied ARGB colour. */
int32_t bitty_render_clear(uint64_t render, uint32_t argb);
/* Replace one rectangle with a premultiplied ARGB colour (PictOpSrc). */
int32_t bitty_render_fill(uint64_t render, uint32_t x, uint32_t y, uint32_t w,
                          uint32_t h, uint32_t argb);
/* Draw one UTF-8 run with the cell font, composited over the surface. */
int32_t bitty_render_text(uint64_t render, uint32_t x, uint32_t baseline,
                          uint32_t argb, const uint8_t *bytes, uint64_t len);
int32_t bitty_render_flush(uint64_t render);
int32_t bitty_render_close(uint64_t render);

#ifdef __cplusplus
}
#endif

#endif
