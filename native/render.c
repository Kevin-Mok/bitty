// Bitty's Xft text surface: draws premultiplied ARGB rectangles and UTF-8
// glyph runs into the X11 window created by native/x11.c.
//
// The renderer owns a second X display connection so the window card's handle
// stays opaque. Rectangles use PictOpSrc (exact replacement, including alpha)
// so a dirty row can be erased back to the window's translucent background
// before glyphs are composited with PictOpOver.
//
// Later cards may grow this into a shaped/cached glyph renderer; it currently
// draws one cell run per call with the core Xft API only.

#define _DEFAULT_SOURCE

#include "render.h"

#include <X11/Xft/Xft.h>
#include <fontconfig/fontconfig.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

#define BITTY_RENDER_COLOR_CACHE 64u

typedef struct BittyColor {
    uint32_t argb;
    int used;
    XftColor color;
} BittyColor;

typedef struct BittyRender {
    Display *dpy;
    Window win;
    Visual *visual;
    Colormap colormap;
    int screen;
    int depth;
    XftDraw *draw;
    XftFont *font;
    Picture dest;
    XRenderPictFormat *format;
    uint32_t width;
    uint32_t height;
    uint32_t cell_w;
    uint32_t cell_h;
    uint32_t ascent;
    BittyColor *colors;
} BittyRender;

static BittyRender *bitty_render_ctx(uint64_t handle) {
    if (handle == 0) {
        return NULL;
    }
    return (BittyRender *)(uintptr_t)handle;
}

/* XRender colours are premultiplied; XftColorAllocValue takes the same shape. */
static XRenderColor bitty_premultiplied(uint32_t argb) {
    uint32_t a = (argb >> 24u) & 0xFFu;
    uint32_t r = (argb >> 16u) & 0xFFu;
    uint32_t g = (argb >> 8u) & 0xFFu;
    uint32_t b = argb & 0xFFu;
    uint32_t pr = (r * a + 127u) / 255u;
    uint32_t pg = (g * a + 127u) / 255u;
    uint32_t pb = (b * a + 127u) / 255u;
    XRenderColor c;
    c.red = (unsigned short)(pr * 257u);
    c.green = (unsigned short)(pg * 257u);
    c.blue = (unsigned short)(pb * 257u);
    c.alpha = (unsigned short)(a * 257u);
    return c;
}

static XftFont *bitty_open_font(Display *dpy, int screen) {
    static const char *patterns[] = {
        "Hack Nerd Font Mono-19",
        "Hack Nerd Font Mono:size=19",
        "monospace:size=19",
        "DejaVu Sans Mono:size=19",
        "fixed",
    };
    for (size_t i = 0; i < sizeof(patterns) / sizeof(patterns[0]); i++) {
        XftFont *font = XftFontOpenName(dpy, screen, patterns[i]);
        if (font != NULL) {
            return font;
        }
    }
    return NULL;
}

uint64_t bitty_render_open(uint64_t x11_handle) {
    if (x11_handle == 0) {
        return 0;
    }
    Window win = (Window)x11_handle;
    Display *dpy = XOpenDisplay(NULL);
    if (dpy == NULL) {
        return 0;
    }
    int screen = DefaultScreen(dpy);
    XWindowAttributes attrs;
    if (XGetWindowAttributes(dpy, win, &attrs) == 0 || attrs.visual == NULL) {
        XCloseDisplay(dpy);
        return 0;
    }
    BittyRender *r = (BittyRender *)calloc(1, sizeof(BittyRender));
    if (r == NULL) {
        XCloseDisplay(dpy);
        return 0;
    }
    r->dpy = dpy;
    r->win = win;
    r->visual = attrs.visual;
    r->colormap = attrs.colormap;
    r->screen = screen;
    r->depth = attrs.depth;
    r->width = (uint32_t)(attrs.width > 0 ? attrs.width : 1);
    r->height = (uint32_t)(attrs.height > 0 ? attrs.height : 1);
    r->format = XRenderFindVisualFormat(dpy, r->visual);
    if (r->format == NULL) {
        free(r);
        XCloseDisplay(dpy);
        return 0;
    }
    r->font = bitty_open_font(dpy, screen);
    if (r->font == NULL) {
        free(r);
        XCloseDisplay(dpy);
        return 0;
    }
    r->draw = XftDrawCreate(dpy, win, r->visual, r->colormap);
    if (r->draw == NULL) {
        XftFontClose(dpy, r->font);
        free(r);
        XCloseDisplay(dpy);
        return 0;
    }
    r->dest = XRenderCreatePicture(dpy, win, r->format, 0, NULL);
    if (r->dest == None) {
        XftDrawDestroy(r->draw);
        XftFontClose(dpy, r->font);
        free(r);
        XCloseDisplay(dpy);
        return 0;
    }
    r->colors = (BittyColor *)calloc(BITTY_RENDER_COLOR_CACHE, sizeof(BittyColor));
    if (r->colors == NULL) {
        XRenderFreePicture(dpy, r->dest);
        XftDrawDestroy(r->draw);
        XftFontClose(dpy, r->font);
        free(r);
        XCloseDisplay(dpy);
        return 0;
    }
    r->cell_w = (uint32_t)r->font->max_advance_width;
    if (r->cell_w == 0u) {
        XGlyphInfo extents;
        static const FcChar8 probe[] = "M";
        XftTextExtentsUtf8(dpy, r->font, probe, 1, &extents);
        r->cell_w = (uint32_t)extents.xOff;
    }
    if (r->cell_w == 0u) {
        r->cell_w = 1u;
    }
    int height = r->font->ascent + r->font->descent;
    r->cell_h = height > 0 ? (uint32_t)height : 1u;
    r->ascent = (uint32_t)r->font->ascent;
    return (uint64_t)(uintptr_t)r;
}

uint64_t bitty_render_metrics(uint64_t handle) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL) {
        return 0;
    }
    return ((uint64_t)r->cell_w << 32u) | (uint64_t)r->cell_h;
}

uint32_t bitty_render_ascent(uint64_t handle) {
    BittyRender *r = bitty_render_ctx(handle);
    return r == NULL ? 0u : r->ascent;
}

int32_t bitty_render_resize(uint64_t handle, uint32_t width, uint32_t height) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL || width == 0u || height == 0u) {
        return 1;
    }
    r->width = width;
    r->height = height;
    return 0;
}

static XftColor *bitty_color(BittyRender *r, uint32_t argb) {
    for (uint32_t i = 0; i < BITTY_RENDER_COLOR_CACHE; i++) {
        if (r->colors[i].used != 0 && r->colors[i].argb == argb) {
            return &r->colors[i].color;
        }
    }
    uint32_t slot = argb % BITTY_RENDER_COLOR_CACHE;
    BittyColor *entry = &r->colors[slot];
    if (entry->used != 0) {
        XftColorFree(r->dpy, r->visual, r->colormap, &entry->color);
        entry->used = 0;
    }
    XRenderColor color = bitty_premultiplied(argb);
    if (XftColorAllocValue(r->dpy, r->visual, r->colormap, &color, &entry->color) == 0) {
        return NULL;
    }
    entry->argb = argb;
    entry->used = 1;
    return &entry->color;
}

int32_t bitty_render_clear(uint64_t handle, uint32_t argb) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL) {
        return 1;
    }
    return bitty_render_fill(handle, 0u, 0u, r->width, r->height, argb);
}

int32_t bitty_render_fill(uint64_t handle, uint32_t x, uint32_t y, uint32_t w,
                          uint32_t h, uint32_t argb) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL || r->dest == None) {
        return 1;
    }
    if (x >= r->width || y >= r->height || w == 0u || h == 0u) {
        return 0;
    }
    if (x + w > r->width) {
        w = r->width - x;
    }
    if (y + h > r->height) {
        h = r->height - y;
    }
    XRenderColor color = bitty_premultiplied(argb);
    Picture solid = XRenderCreateSolidFill(r->dpy, &color);
    if (solid == None) {
        return 2;
    }
    XRenderComposite(r->dpy, PictOpSrc, solid, None, r->dest, 0, 0, 0, 0,
                     (int)x, (int)y, (unsigned int)w, (unsigned int)h);
    XRenderFreePicture(r->dpy, solid);
    return 0;
}

int32_t bitty_render_text(uint64_t handle, uint32_t x, uint32_t baseline,
                          uint32_t argb, const uint8_t *bytes, uint64_t len) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL || bytes == NULL || len == 0u) {
        return 1;
    }
    XftColor *color = bitty_color(r, argb);
    if (color == NULL) {
        return 2;
    }
    XftDrawStringUtf8(r->draw, color, r->font, (int)x, (int)baseline,
                      (const FcChar8 *)bytes, (int)len);
    return 0;
}

int32_t bitty_render_flush(uint64_t handle) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL) {
        return 1;
    }
    XFlush(r->dpy);
    return 0;
}

int32_t bitty_render_close(uint64_t handle) {
    BittyRender *r = bitty_render_ctx(handle);
    if (r == NULL) {
        return 1;
    }
    if (r->colors != NULL) {
        for (uint32_t i = 0; i < BITTY_RENDER_COLOR_CACHE; i++) {
            if (r->colors[i].used != 0) {
                XftColorFree(r->dpy, r->visual, r->colormap, &r->colors[i].color);
            }
        }
        free(r->colors);
        r->colors = NULL;
    }
    if (r->dest != None) {
        XRenderFreePicture(r->dpy, r->dest);
        r->dest = None;
    }
    if (r->draw != NULL) {
        XftDrawDestroy(r->draw);
        r->draw = NULL;
    }
    if (r->font != NULL) {
        XftFontClose(r->dpy, r->font);
        r->font = NULL;
    }
    XCloseDisplay(r->dpy);
    r->dpy = NULL;
    free(r);
    return 0;
}
