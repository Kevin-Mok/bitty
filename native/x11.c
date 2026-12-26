// Bitty's minimal X11 window: a 32-bit ARGB TrueColor window with an
// alpha-filled background so a compositor (picom) shows the wallpaper through.
//
// Kept deliberately small: core Xlib only, no Xft, XRender or toolkit until
// the renderer card needs them.

#define _DEFAULT_SOURCE

#include "x11.h"

#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <X11/Xutil.h>
#include <errno.h>
#include <limits.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <time.h>
#include <unistd.h>

/* Input event kinds shared with `native/x11.blood` and `app/input.blood`. */
#define BITTY_INPUT_KEY 1u
#define BITTY_INPUT_BUTTON 2u
#define BITTY_INPUT_RELEASE 3u
#define BITTY_INPUT_MOTION 4u
#define BITTY_INPUT_FOCUS 5u

/* Canonical modifier bits: shift, alt, ctrl, super, caps, num. */
#define BITTY_MOD_SHIFT 1u
#define BITTY_MOD_ALT 2u
#define BITTY_MOD_CTRL 4u
#define BITTY_MOD_SUPER 8u
#define BITTY_MOD_CAPS 16u
#define BITTY_MOD_NUM 32u

#define BITTY_INPUT_CAP 256u

typedef struct {
    uint32_t kind;
    uint32_t mods;
    uint32_t keysym;
    uint32_t button;
    int32_t x;
    int32_t y;
    int32_t state;
} BittyInputEvent;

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
    uint8_t bg_r;
    uint8_t bg_g;
    uint8_t bg_b;
    int depth;
    int mapped;
    uint32_t *pixels;
    size_t pixel_cap;
    BittyInputEvent input[BITTY_INPUT_CAP];
    uint32_t input_head;
    uint32_t input_count;
    BittyInputEvent last_input;
    uint32_t damage;
    int autopaint;
    int focused;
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

static uint32_t bitty_mods(unsigned int state) {
    uint32_t mods = 0u;
    if ((state & ShiftMask) != 0u) {
        mods |= BITTY_MOD_SHIFT;
    }
    if ((state & Mod1Mask) != 0u) {
        mods |= BITTY_MOD_ALT;
    }
    if ((state & ControlMask) != 0u) {
        mods |= BITTY_MOD_CTRL;
    }
    if ((state & Mod4Mask) != 0u) {
        mods |= BITTY_MOD_SUPER;
    }
    if ((state & LockMask) != 0u) {
        mods |= BITTY_MOD_CAPS;
    }
    if ((state & Mod2Mask) != 0u) {
        mods |= BITTY_MOD_NUM;
    }
    return mods;
}

/* Bounded ring: when full, drop the oldest event so recent input survives. */
static void bitty_input_push(BittyX11 *c, BittyInputEvent ev) {
    if (c->input_count >= BITTY_INPUT_CAP) {
        c->input_head = (c->input_head + 1u) % BITTY_INPUT_CAP;
        c->input_count -= 1u;
    }
    c->input[(c->input_head + c->input_count) % BITTY_INPUT_CAP] = ev;
    c->input_count += 1u;
}

static BittyInputEvent bitty_input_make(uint32_t kind) {
    BittyInputEvent ev;
    ev.kind = kind;
    ev.mods = 0u;
    ev.keysym = 0u;
    ev.button = 0u;
    ev.x = 0;
    ev.y = 0;
    ev.state = 0;
    return ev;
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
    uint32_t pr = ((uint32_t)c->bg_r * a + 127u) / 255u;
    uint32_t pg = ((uint32_t)c->bg_g * a + 127u) / 255u;
    uint32_t pb = ((uint32_t)c->bg_b * a + 127u) / 255u;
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
            /* No window manager under the test display: take focus so keys reach us. */
            XSetInputFocus(c->dpy, c->win, RevertToParent, CurrentTime);
            repaint = 1;
            break;
        case UnmapNotify:
            c->mapped = 0;
            break;
        case DestroyNotify:
            c->mapped = 0;
            c->win = None;
            break;
        case KeyPress: {
            BittyInputEvent ev = bitty_input_make(BITTY_INPUT_KEY);
            unsigned int state = event.xkey.state;
            int index = ((state & (ShiftMask | LockMask)) != 0u) ? 1 : 0;
            ev.mods = bitty_mods(state);
            ev.keysym = (uint32_t)XLookupKeysym(&event.xkey, index);
            ev.x = event.xkey.x;
            ev.y = event.xkey.y;
            bitty_input_push(c, ev);
            break;
        }
        case ButtonPress:
        case ButtonRelease: {
            BittyInputEvent ev = bitty_input_make(event.type == ButtonPress ? BITTY_INPUT_BUTTON
                                                                           : BITTY_INPUT_RELEASE);
            ev.mods = bitty_mods(event.xbutton.state);
            ev.button = (uint32_t)event.xbutton.button;
            ev.x = event.xbutton.x;
            ev.y = event.xbutton.y;
            bitty_input_push(c, ev);
            break;
        }
        case MotionNotify: {
            BittyInputEvent ev = bitty_input_make(BITTY_INPUT_MOTION);
            ev.mods = bitty_mods(event.xmotion.state);
            ev.x = event.xmotion.x;
            ev.y = event.xmotion.y;
            bitty_input_push(c, ev);
            break;
        }
        case FocusIn: {
            BittyInputEvent ev = bitty_input_make(BITTY_INPUT_FOCUS);
            c->focused = 1;
            ev.state = 1;
            bitty_input_push(c, ev);
            break;
        }
        case FocusOut: {
            BittyInputEvent ev = bitty_input_make(BITTY_INPUT_FOCUS);
            c->focused = 0;
            bitty_input_push(c, ev);
            break;
        }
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
        c->damage += 1u;
        if (c->autopaint != 0) {
            bitty_fill(c);
        }
    }
    return 0;
}

uint64_t bitty_x11_create(uint32_t width, uint32_t height, uint8_t alpha,
                          uint8_t bg_r, uint8_t bg_g, uint8_t bg_b) {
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
    c->bg_r = bg_r;
    c->bg_g = bg_g;
    c->bg_b = bg_b;
    c->autopaint = 1;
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
    attrs.event_mask = ExposureMask | StructureNotifyMask | KeyPressMask | ButtonPressMask
                     | ButtonReleaseMask | PointerMotionMask | FocusChangeMask;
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
    /* Window managers, compositors and the benchmark probe identify a
       window by exact PID; without this they can only guess by title. */
    Atom net_pid = XInternAtom(dpy, "_NET_WM_PID", False);
    if (net_pid != None) {
        long pid = (long)getpid();
        XChangeProperty(dpy, c->win, net_pid, XA_CARDINAL, 32, PropModeReplace,
                        (unsigned char *)&pid, 1);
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
        /* Also read the map state directly: a MapNotify can be missed when
           another client's requests interleave, and a startup must not fail on
           a lost event. */
        bitty_update_geometry(c);
        if (c->mapped != 0) {
            break;
        }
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

/* Wake flags written to ready[0]. */
#define BITTY_WAIT_X 1u
#define BITTY_WAIT_STDIN 2u
#define BITTY_WAIT_STDIN_GONE 4u

int32_t bitty_x11_wait(uint64_t handle, const int32_t *pty_fds, uint64_t pty_count,
                       int32_t stdin_fd, uint32_t timeout_ms,
                       uint32_t *ready, uint64_t ready_len) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL || c->dpy == NULL) {
        return 1;
    }
    if (ready == NULL || ready_len < pty_count + 2u) {
        return 2;
    }
    uint64_t nfd = 1u + (stdin_fd >= 0 ? 1u : 0u) + pty_count;
    struct pollfd *pfds = (struct pollfd *)calloc((size_t)nfd, sizeof(struct pollfd));
    if (pfds == NULL) {
        return 2;
    }
    pfds[0].fd = ConnectionNumber(c->dpy);
    pfds[0].events = POLLIN;
    int stdin_index = -1;
    uint64_t pty_index = 1u;
    if (stdin_fd >= 0) {
        stdin_index = 1;
        pfds[1].fd = stdin_fd;
        pfds[1].events = POLLIN;
        pty_index = 2u;
    }
    for (uint64_t i = 0; i < pty_count; i++) {
        pfds[pty_index + i].fd = pty_fds == NULL ? -1 : pty_fds[i];
        pfds[pty_index + i].events = POLLIN;
    }

    /* Send any queued X requests before sleeping so a reply or event can wake us. */
    XFlush(c->dpy);

    uint64_t deadline = bitty_now_ns() + (uint64_t)timeout_ms * 1000000ull;
    int rc = 0;
    for (;;) {
        uint64_t now = bitty_now_ns();
        int remain = 0;
        if (now < deadline) {
            uint64_t rem_ns = deadline - now;
            uint64_t ms = (rem_ns + 999999ull) / 1000000ull;
            remain = ms > (uint64_t)INT_MAX ? INT_MAX : (int)ms;
        }
        rc = poll(pfds, (nfds_t)nfd, remain);
        if (rc < 0 && errno == EINTR) {
            continue;
        }
        break;
    }
    if (rc < 0) {
        free(pfds);
        return 2;
    }

    uint32_t flags = 0u;
    if (pfds[0].revents != 0) {
        flags |= BITTY_WAIT_X;
    }
    if (stdin_index >= 0) {
        short revents = pfds[stdin_index].revents;
        if ((revents & POLLIN) != 0) {
            flags |= BITTY_WAIT_STDIN;
        }
        if ((revents & (POLLHUP | POLLERR | POLLNVAL)) != 0) {
            flags |= BITTY_WAIT_STDIN_GONE;
        }
    }
    uint32_t count = 0u;
    for (uint64_t i = 0; i < pty_count; i++) {
        if (pfds[pty_index + i].revents != 0) {
            ready[2u + count] = (uint32_t)i;
            count += 1u;
        }
    }
    ready[0] = flags;
    ready[1] = count;
    free(pfds);

    int drain = bitty_drain(c);
    if (drain == -2) {
        return 3;
    }
    if (drain != 0) {
        return 2;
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

/* --- input queue ------------------------------------------------------- */

uint32_t bitty_x11_input_pending(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : c->input_count;
}

/* Pop the oldest input event; returns its kind (0 when the queue is empty). */
int32_t bitty_x11_input_next(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL || c->input_count == 0u) {
        return 0;
    }
    c->last_input = c->input[c->input_head];
    c->input_head = (c->input_head + 1u) % BITTY_INPUT_CAP;
    c->input_count -= 1u;
    return (int32_t)c->last_input.kind;
}

uint32_t bitty_x11_input_mods(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : c->last_input.mods;
}

uint32_t bitty_x11_input_keysym(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : c->last_input.keysym;
}

uint32_t bitty_x11_input_button(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0u : c->last_input.button;
}

int32_t bitty_x11_input_x(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0 : c->last_input.x;
}

int32_t bitty_x11_input_y(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0 : c->last_input.y;
}

/* 1 after FocusIn, 0 after FocusOut. */
int32_t bitty_x11_input_state(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0 : c->last_input.state;
}

int32_t bitty_x11_focused(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    return c == NULL ? 0 : c->focused;
}

/* Repaint requests since the last call; the caller owns repainting. */
uint32_t bitty_x11_damage(uint64_t handle) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 0u;
    }
    uint32_t count = c->damage;
    c->damage = 0u;
    return count;
}

/* 1 keeps the built-in flat background repaint; 0 hands repaints to the renderer. */
int32_t bitty_x11_set_autopaint(uint64_t handle, int32_t on) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    c->autopaint = on != 0 ? 1 : 0;
    return 0;
}

/* Publish the focused shell title: WM_NAME for plain clients and
   _NET_WM_NAME (UTF8_STRING) for i3's window list. Bounded to 256 bytes. */
int32_t bitty_x11_set_title(uint64_t handle, const uint8_t *text, uint64_t len) {
    BittyX11 *c = bitty_ctx(handle);
    if (c == NULL || text == NULL) {
        return 1;
    }
    if (len > 255u) {
        len = 255u;
    }
    char name[256];
    if (len > 0u) {
        memcpy(name, text, (size_t)len);
    }
    name[len] = '\0';
    XStoreName(c->dpy, c->win, name);
    Atom utf8 = XInternAtom(c->dpy, "UTF8_STRING", False);
    Atom net_name = XInternAtom(c->dpy, "_NET_WM_NAME", False);
    if (utf8 != None && net_name != None) {
        XChangeProperty(c->dpy, c->win, net_name, utf8, 8, PropModeReplace,
                        (const unsigned char *)name, (int)len);
    }
    XFlush(c->dpy);
    return 0;
}
