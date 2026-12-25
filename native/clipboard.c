// Bitty's X11 selection owner: PRIMARY and CLIPBOARD, owned by one 1x1
// InputOnly window on its own display connection.
//
// Only enough of ICCCM/EWMH to interoperate: UTF8_STRING and TEXT targets,
// TARGETS discovery and TIMESTAMP, plus ordinary (non-INCR) transfers. The
// selection text is copied into a bounded in-memory store so a later
// SelectionRequest can be served after the original source is gone. Reading a
// foreign owner uses one conversion with a bounded timeout so a hung client
// cannot block Bitty's event loop.

#define _DEFAULT_SOURCE

#include "clipboard.h"

#include <X11/Xlib.h>
#include <X11/Xatom.h>
#include <errno.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/select.h>
#include <time.h>

#define BITTY_CLIP_MAX_TEXT (64u * 1024u)

typedef struct BittyClipboard {
    Display *dpy;
    Window owner;
    Atom primary;
    Atom clipboard;
    Atom utf8;
    Atom text;
    Atom targets;
    Atom timestamp;
    Atom prop;
} BittyClipboard;

typedef struct BittyOffer {
    Atom atom;
    char *text;
    size_t len;
    int owned;
} BittyOffer;

static uint64_t bitty_clip_now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}

static BittyClipboard *bitty_clip_ctx(uint64_t handle) {
    if (handle == 0) {
        return NULL;
    }
    return (BittyClipboard *)(uintptr_t)handle;
}

/* The two offers live beside the context: primary first, clipboard second. */
static BittyOffer *bitty_clip_offers(BittyClipboard *c) {
    return (BittyOffer *)(void *)(c + 1);
}

static void bitty_clip_free_offer(BittyOffer *offer) {
    free(offer->text);
    offer->text = NULL;
    offer->len = 0u;
    offer->owned = 0;
}

uint64_t bitty_clipboard_open(void) {
    Display *dpy = XOpenDisplay(NULL);
    if (dpy == NULL) {
        return 0;
    }
    BittyClipboard *c = (BittyClipboard *)calloc(1u, sizeof(BittyClipboard) + 2u * sizeof(BittyOffer));
    if (c == NULL) {
        XCloseDisplay(dpy);
        return 0;
    }
    int screen = DefaultScreen(dpy);
    c->dpy = dpy;
    c->primary = XInternAtom(dpy, "PRIMARY", False);
    c->clipboard = XInternAtom(dpy, "CLIPBOARD", False);
    c->utf8 = XInternAtom(dpy, "UTF8_STRING", False);
    c->text = XInternAtom(dpy, "TEXT", False);
    c->targets = XInternAtom(dpy, "TARGETS", False);
    c->timestamp = XInternAtom(dpy, "TIMESTAMP", False);
    c->prop = XInternAtom(dpy, "BITTY_CLIPBOARD_PROP", False);
    c->owner = XCreateWindow(dpy, RootWindow(dpy, screen), 0, 0, 1, 1, 0,
                             CopyFromParent, InputOnly, CopyFromParent, 0, NULL);
    if (c->owner == None) {
        XCloseDisplay(dpy);
        free(c);
        return 0;
    }
    XSelectInput(dpy, c->owner, PropertyChangeMask | StructureNotifyMask);
    BittyOffer *offers = bitty_clip_offers(c);
    offers[0].atom = c->primary;
    offers[1].atom = c->clipboard;
    XFlush(dpy);
    return (uint64_t)(uintptr_t)c;
}

static BittyOffer *bitty_clip_offer(BittyClipboard *c, Atom atom) {
    BittyOffer *offers = bitty_clip_offers(c);
    if (atom == c->primary) {
        return &offers[0];
    }
    if (atom == c->clipboard) {
        return &offers[1];
    }
    return NULL;
}

static int32_t bitty_clip_serve(BittyClipboard *c, XSelectionRequestEvent *req) {
    BittyOffer *offer = bitty_clip_offer(c, req->selection);
    Atom type = None;
    int format = 8;
    const void *data = NULL;
    unsigned long nitems = 0u;
    unsigned long atoms[3];

    if (offer != NULL && offer->owned) {
        if (req->target == c->targets) {
            atoms[0] = (unsigned long)c->targets;
            atoms[1] = (unsigned long)c->utf8;
            atoms[2] = (unsigned long)c->text;
            type = XA_ATOM;
            format = 32;
            data = atoms;
            nitems = 3u;
        } else if (req->target == c->utf8 || req->target == c->text) {
            type = req->target;
            data = offer->text;
            nitems = (unsigned long)offer->len;
        } else if (req->target == c->timestamp) {
            atoms[0] = (unsigned long)CurrentTime;
            type = XA_INTEGER;
            format = 32;
            data = atoms;
            nitems = 1u;
        }
    }

    XSelectionEvent notify;
    memset(&notify, 0, sizeof(notify));
    notify.type = SelectionNotify;
    notify.display = c->dpy;
    notify.requestor = req->requestor;
    notify.selection = req->selection;
    notify.target = req->target;
    notify.time = req->time;
    if (type != None && req->property != None) {
        XChangeProperty(c->dpy, req->requestor, req->property, type, format,
                        PropModeReplace, (const unsigned char *)data, (int)nitems);
        notify.property = req->property;
    } else {
        notify.property = None;
    }
    XSendEvent(c->dpy, req->requestor, False, NoEventMask, (XEvent *)&notify);
    XFlush(c->dpy);
    return 1;
}

static int32_t bitty_clip_drain(BittyClipboard *c) {
    int32_t served = 0;
    while (XPending(c->dpy) > 0) {
        XEvent ev;
        XNextEvent(c->dpy, &ev);
        if (ev.type == SelectionRequest) {
            served += bitty_clip_serve(c, &ev.xselectionrequest);
        } else if (ev.type == SelectionClear) {
            BittyOffer *offer = bitty_clip_offer(c, ev.xselectionclear.selection);
            if (offer != NULL) {
                bitty_clip_free_offer(offer);
            }
        }
    }
    return served;
}

/* Wait up to `timeout_ms` for display input, then drain every queued event. */
static int32_t bitty_clip_wait(BittyClipboard *c, uint32_t timeout_ms) {
    struct timeval tv;
    tv.tv_sec = (time_t)(timeout_ms / 1000u);
    tv.tv_usec = (suseconds_t)((timeout_ms % 1000u) * 1000u);
    fd_set fds;
    FD_ZERO(&fds);
    FD_SET(ConnectionNumber(c->dpy), &fds);
    int ready = select(ConnectionNumber(c->dpy) + 1, &fds, NULL, NULL, &tv);
    if (ready < 0) {
        if (errno == EINTR) {
            return 0;
        }
        return -1;
    }
    return ready;
}

int32_t bitty_clipboard_own(uint64_t handle, int32_t which, const uint8_t *text, uint64_t len) {
    BittyClipboard *c = bitty_clip_ctx(handle);
    if (c == NULL || which <= 0 || which > 3 || (text == NULL && len != 0u) || len > BITTY_CLIP_MAX_TEXT) {
        return 1;
    }
    BittyOffer *offers = bitty_clip_offers(c);
    int claimed[2];
    claimed[0] = (which & 1) != 0;
    claimed[1] = (which & 2) != 0;
    for (int i = 0; i < 2; i++) {
        if (!claimed[i]) {
            continue;
        }
        char *copy = NULL;
        if (len > 0u) {
            copy = (char *)malloc((size_t)len);
            if (copy == NULL) {
                return 1;
            }
            memcpy(copy, text, (size_t)len);
        }
        XSetSelectionOwner(c->dpy, offers[i].atom, c->owner, CurrentTime);
        if (XGetSelectionOwner(c->dpy, offers[i].atom) != c->owner) {
            free(copy);
            return 1;
        }
        bitty_clip_free_offer(&offers[i]);
        offers[i].text = copy;
        offers[i].len = (size_t)len;
        offers[i].owned = 1;
    }
    XFlush(c->dpy);
    return 0;
}

int32_t bitty_clipboard_pump(uint64_t handle, uint32_t timeout_ms) {
    BittyClipboard *c = bitty_clip_ctx(handle);
    if (c == NULL) {
        return -1;
    }
    int32_t served = bitty_clip_drain(c);
    if (served != 0) {
        return served;
    }
    if (XPending(c->dpy) > 0) {
        return bitty_clip_drain(c);
    }
    if (bitty_clip_wait(c, timeout_ms) > 0) {
        return bitty_clip_drain(c);
    }
    return served;
}

int64_t bitty_clipboard_read(uint64_t handle, int32_t which, uint8_t *out, uint64_t cap,
                             uint32_t timeout_ms) {
    BittyClipboard *c = bitty_clip_ctx(handle);
    if (c == NULL || out == NULL || cap == 0u || which <= 0 || which > 2) {
        return -1;
    }
    BittyOffer *offer = &bitty_clip_offers(c)[which - 1];
    if (offer->owned) {
        size_t n = offer->len < (size_t)cap ? offer->len : (size_t)cap;
        if (n > 0u) {
            memcpy(out, offer->text, n);
        }
        return (int64_t)n;
    }

    Atom selection = offer->atom;
    XConvertSelection(c->dpy, selection, c->utf8, c->prop, c->owner, CurrentTime);
    XFlush(c->dpy);
    uint64_t deadline = bitty_clip_now_ns() + (uint64_t)timeout_ms * 1000000ull;
    for (;;) {
        bitty_clip_drain(c);
        uint64_t now = bitty_clip_now_ns();
        if (now >= deadline) {
            return -2;
        }
        uint32_t remaining_ms = (uint32_t)((deadline - now) / 1000000ull);
        if (remaining_ms == 0u) {
            remaining_ms = 1u;
        }
        if (bitty_clip_wait(c, remaining_ms) < 0) {
            return -1;
        }
        while (XPending(c->dpy) > 0) {
            XEvent ev;
            XNextEvent(c->dpy, &ev);
            if (ev.type == SelectionRequest) {
                bitty_clip_serve(c, &ev.xselectionrequest);
                continue;
            }
            if (ev.type != SelectionNotify) {
                continue;
            }
            if (ev.xselection.requestor != c->owner || ev.xselection.selection != selection ||
                ev.xselection.property != c->prop) {
                continue;
            }
            if (ev.xselection.property == None) {
                return 0;
            }
            Atom type = None;
            int format = 0;
            unsigned long nitems = 0u;
            unsigned long after = 0u;
            unsigned char *data = NULL;
            int got = XGetWindowProperty(c->dpy, c->owner, c->prop, 0,
                                         (long)((cap + 3u) / 4u), False, AnyPropertyType,
                                         &type, &format, &nitems, &after, &data);
            XDeleteProperty(c->dpy, c->owner, c->prop);
            if (got != Success || data == NULL) {
                return -1;
            }
            int64_t copied = -1;
            if (format == 8 && type != None) {
                size_t n = (size_t)nitems < (size_t)cap ? (size_t)nitems : (size_t)cap;
                if (n > 0u) {
                    memcpy(out, data, n);
                }
                copied = (int64_t)n;
            }
            XFree(data);
            return copied;
        }
    }
}

int32_t bitty_clipboard_owned(uint64_t handle, int32_t which) {
    BittyClipboard *c = bitty_clip_ctx(handle);
    if (c == NULL || which <= 0 || which > 2) {
        return 0;
    }
    return bitty_clip_offers(c)[which - 1].owned;
}

int32_t bitty_clipboard_close(uint64_t handle) {
    BittyClipboard *c = bitty_clip_ctx(handle);
    if (c == NULL) {
        return 1;
    }
    BittyOffer *offers = bitty_clip_offers(c);
    for (int i = 0; i < 2; i++) {
        if (offers[i].owned) {
            XSetSelectionOwner(c->dpy, offers[i].atom, None, CurrentTime);
            bitty_clip_free_offer(&offers[i]);
        }
    }
    if (c->owner != None) {
        XDestroyWindow(c->dpy, c->owner);
        c->owner = None;
    }
    XSync(c->dpy, False);
    XCloseDisplay(c->dpy);
    c->dpy = NULL;
    free(c);
    return 0;
}
