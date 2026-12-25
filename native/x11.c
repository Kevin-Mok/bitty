// Bitty's minimal X11 window: a 32-bit ARGB TrueColor window with an
// alpha-filled background so a compositor (picom) shows the wallpaper through.
//
// Kept deliberately small: core Xlib only, no Xft, XRender or toolkit until
// the renderer card needs them.

#define _DEFAULT_SOURCE

#include "x11.h"

#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <time.h>

#define BITTY_BG_R 30u
#define BITTY_BG_G 30u
#define BITTY_BG_B 30u

typedef struct BittyX11 BittyX11;

struct BittyX11 {
    Display *dpy;
    Window win;
    Colormap colormap;
    Visual *visual;
    GC gc;
    uint32_t width;
    uint32_t height;
    uint8_t alpha;
    int depth;
    int mapped;
    uint32_t *pixels;
    size_t pixel_cap;
};

static uint64_t bitty_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}

static BittyX11 *bitty_ctx(uint64_t handle) {
    if (handle == 0) {
        return NULL;
    }
    return (BittyX11 *)(uintptr_t)handle;
}

static int bitty_fill(BittyX11 *c) {
    if (c == NULL || c->win == None || c->width == 0u || c->height == 0u) {
        return -1;
    }
    size_t count = (size_t)c->width * (size_t)c->height;
    if (count > c->pixel_cap) {
        uint32_t *grown = (uint32_t *)realloc(c->pixels, count * sizeof(uint32_t));
        if (grown == NULL) {
            return -1;
        }
        c->pixels = grown;
        c->pixel_cap = count;
    }
    uint32_t a = (uint32_t)c->alpha;
    /* XRender/picom ARGB32 is premultiplied: channel' = channel * alpha / 255. */
    uint32_t pr = ((uint32_t)BITTY_BG_R * a + 127u) / 255u;
    uint32_t pg = ((uint32_t)BITTY_BG_G * a + 127u) / 255u;
    uint32_t pb = ((uint32_t)BITTY_BG_B * a + 127u) / 255u;
    uint32_t pixel = (a << 24) | (pr << 16) | (pg << 8) | pb;
    for (size_t i = 0; i < count; i++) {
        c->pixels[i] = pixel;
    }
    XImage *image = XCreateImage(c->dpy, c->visual, (unsigned int)c->depth, ZPixmap, 0,
                                 (char *)c->pixels, (unsigned int)c->width,
                                 (unsigned int)c->height, 32, 0);
    if (image == NULL) {
        return -1;
    }
    XPutImage(c->dpy, c->win, c->gc, image, 0, 0, 0, 0, c->width, c->height);
    /* XDestroyImage frees `data`; detach it first so the context keeps ownership
       of its reusable pixel buffer. */
    image->data = NULL;
    XDestroyImage(image);
    XFlush(c->dpy);
    return 0;
}

static void bitty_update_geometry(BittyX11 *c) {
    XWindowAttributes attrs;
    if (c == NULL || c->win == None) {
        return;
    }
    if (XGetWindowAttributes(c->dpy, c->win, &attrs) != 0) {
        if (attrs.width > 0 && attrs.height > 0) {
            c->width = (uint32_t)attrs.width;
            c->height = (uint32_t)attrs.height;
        }
        c->mapped = attrs.map_state == IsViewable ? 1 : 0;
    }
}

static int bitty_drain(BittyX11 *c) {
    int repaint = 0;
    while (XPending(c->dpy) > 0) {
        XEvent event;
        XNextEvent(c->dpy, &event);
        switch (event.type) {
        case Expose:
            repaint = 1;
            break;
        case ConfigureNotify:
            if (event.xconfigure.width > 0 && event.xconfigure.height > 0) {
                c->width = (uint32_t)event.xconfigure.width;
                c->height = (uint32_t)event.xconfigure.height;
                repaint = 1;
            }
            break;
        case MapNotify:
            c->mapped = 1;
            repaint = 1;
            break;
        case UnmapNotify:
            c->mapped = 0;
            break;
        case DestroyNotify:
            c->mapped = 0;
            c->win = None;
            break;
        case ClientMessage:
            if ((Atom)event.xclient.data.l[0] == XInternAtom(c->dpy, "WM_DELETE_WINDOW", False)) {
                return -2;
            }
            break;
        default:
            break;
        }
    }
    if (repaint != 0) {
        bitty_update_geometry(c);
        bitty_fill(c);
    }
    return 0;
}

uint64_t bitty_x11_create(uint32_t width, uint32_t height, uint8_t alpha) {
    if (width == 0u || height == 0u) {
        return 0;
    }
    Display *dpy = XOpenDisplay(NULL);
    if (dpy == NULL) {
        return 0;
    }
    int screen = DefaultScreen(dpy);
    XVisualInfo vinfo;
    if (XMatchVisualInfo(dpy, screen, 32, TrueColor, &vinfo) == 0) {
        /* The card requires a compositable ARGB window; refuse a 24-bit fallback. */
        XCloseDisplay(dpy);
        return 0;
    }
    BittyX11 *c = (BittyX11 *)calloc(1, sizeof(BittyX11));
    if (c == NULL) {
        XCloseDisplay(dpy);
        return 0;
    }
    c->dpy = dpy;
    c->visual = vinfo.visual;
    c->depth = vinfo.depth;
    c->width = width;
    c->height = height;
    c->alpha = alpha;
    c->colormap = XCreateColormap(dpy, RootWindow(dpy, screen), vinfo.visual, AllocNone);
    if (c->colormap == None) {
        free(c);
        XCloseDisplay(dpy);
        return 0;
    }
    XSetWindowAttributes attrs;
    memset(&attrs, 0, sizeof(attrs));
    attrs.colormap = c->colormap;
    attrs.border_pixel = 0;
    attrs.background_pixel = 0;
    attrs.event_mask = ExposureMask | StructureNotifyMask | KeyPressMask;
    int x = (DisplayWidth(dpy, screen) - (int)width) / 2;
    int y = (DisplayHeight(dpy, screen) - (int)height) / 2;
    c->win = XCreateWindow(dpy, RootWindow(dpy, screen), x, y, width, height, 0,
                           vinfo.depth, InputOutput, vinfo.visual,
                           CWColormap | CWBorderPixel | CWBackPixel | CWEventMask,
                           &attrs);
    if (c->win == None) {
        XFreeColormap(dpy, c->colormap);
        free(c);
        XCloseDisplay(dpy);
        return 0;
    }
    c->gc = XCreateGC(dpy, c->win, 0, NULL);
    if (c->gc == NULL) {
        XDestroyWindow(dpy, c->win);
        XFreeColormap(dpy, c->colormap);
        free(c);
        XCloseDisplay(dpy);
        return 0;
    }
    XStoreName(dpy, c->win, "Bitty");
    Atom wm_delete = XInternAtom(dpy, "WM_DELETE_WINDOW", False);
    if (wm_delete != None) {
        XSetWMProtocols(dpy, c->win, &wm_delete, 1);
    }
    XMapRaised(dpy, c->win);
    XFlush(dpy);
    return (uint64_t)(uintptr_t)c;
}

int32_t bitty_x11_wait_mapped(uint64_t handle, uint32_t timeout_ms) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    uint64_t deadline = bitty_now_ns() + (uint64_t)timeout_ms * 1000000ull;
    while (c->mapped == 0) {
        uint64_t now = bitty_now_ns();
        if (now >= deadline) {
            return 1;
        }
        uint64_t remaining_ns = deadline - now;
        struct timeval tv;
        tv.tv_sec = (time_t)(remaining_ns / 1000000000ull);
        tv.tv_usec = (suseconds_t)((remaining_ns % 1000000000ull) / 1000ull);
        int fd = ConnectionNumber(c->dpy);
        fd_set fds;
        FD_ZERO(&fds);
        FD_SET(fd, &fds);
        int ready = select(fd + 1, &fds, NULL, NULL, &tv);
        if (ready < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 2;
        }
        if (ready == 0) {
            return 1;
        }
        int drain = bitty_drain(c);
        if (drain != 0) {
            return 2;
        }
    }
    bitty_update_geometry(c);
    return bitty_fill(c) == 0 ? 0 : 2;
}

int32_t bitty_x11_resize(uint64_t handle, uint32_t width, uint32_t height) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL || c->win == None || width == 0u || height == 0u) {
        return 1;
    }
    XResizeWindow(c->dpy, c->win, width, height);
    XFlush(c->dpy);
    c->width = width;
    c->height = height;
    return bitty_fill(c) == 0 ? 0 : 2;
}

int32_t bitty_x11_hold(uint64_t handle, uint32_t hold_ms) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    uint64_t deadline = bitty_now_ns() + (uint64_t)hold_ms * 1000000ull;
    while (bitty_now_ns() < deadline) {
        uint64_t now = bitty_now_ns();
        if (now >= deadline) {
            break;
        }
        uint64_t remaining_ns = deadline - now;
        struct timeval tv;
        tv.tv_sec = (time_t)(remaining_ns / 1000000000ull);
        tv.tv_usec = (suseconds_t)((remaining_ns % 1000000000ull) / 1000ull);
        int fd = ConnectionNumber(c->dpy);
        fd_set fds;
        FD_ZERO(&fds);
        FD_SET(fd, &fds);
        int ready = select(fd + 1, &fds, NULL, NULL, &tv);
        if (ready < 0) {
            if (errno == EINTR) {
                continue;
            }
            return 2;
        }
        if (ready == 0) {
            return 0;
        }
        int drain = bitty_drain(c);
        if (drain == -2) {
            return 3;
        }
        if (drain != 0) {
            return 2;
        }
    }
    return 0;
}

int32_t bitty_x11_close(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    if (c->win != None) {
        XDestroyWindow(c->dpy, c->win);
        c->win = None;
    }
    if (c->gc != NULL) {
        XFreeGC(c->dpy, c->gc);
        c->gc = NULL;
    }
    if (c->colormap != None) {
        XFreeColormap(c->dpy, c->colormap);
        c->colormap = None;
    }
    XSync(c->dpy, False);
    XCloseDisplay(c->dpy);
    c->dpy = NULL;
    free(c->pixels);
    c->pixels = NULL;
    c->pixel_cap = 0;
    free(c);
    return 0;
}

uint32_t bitty_x11_depth(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : (uint32_t)c->depth;
}

uint32_t bitty_x11_alpha(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : (uint32_t)c->alpha;
}

uint64_t bitty_x11_geometry(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL || c->win == None) {
        return 0u;
    }
    bitty_update_geometry(c);
    return ((uint64_t)c->width << 32) | (uint64_t)c->height;
}

uint64_t bitty_x11_window(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : (uint64_t)c->win;
}

int32_t bitty_x11_mapped(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 0;
    }
    bitty_update_geometry(c);
    return c->mapped;
}

int32_t bitty_x11_set_alpha(uint64_t handle, uint8_t alpha) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    c->alpha = alpha;
    return bitty_fill(c) == 0 ? 0 : 2;
}
