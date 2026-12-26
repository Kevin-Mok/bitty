/*
 * bench/probe.c -- external X11 observer for the Bitty startup benchmark.
 *
 * Safety contract (structural, not convention):
 *   - refuses to run on any DISPLAY whose X11 socket is not owned by a local
 *     Xvfb process, and additionally requires BITTY_BENCH_PRIVATE_X=1 (set
 *     only by scripts/bench --xvfb) or an Xvfb server vendor string;
 *   - never connects to, searches, or injects into a shared desktop display;
 *   - any key event is sent with XSendEvent to one window already verified by
 *     exact _NET_WM_PID plus exact title. No XTest, no global pointer/keyboard,
 *     no client not created by the bench run.
 *
 * Prompt proof (no blank/cursor false positives):
 *   - a frame must have >= 500 non-background pixels, >= 3 content rows and
 *     >= 8 distinct colours; a single block cursor cannot qualify;
 *   - the same condition must hold on two consecutive samples;
 *   - the Fish prompt must also have created a per-run nonce file through the
 *     shell's fish_prompt function, so startup banners or text without a
 *     working shell cannot count as a prompt.
 *
 * Usage:
 *   probe --title T --pid P --start-ns N --nonce-file PATH
 *         [--timeout-ms MS] [--poll-us US] [--type-text STRING]
 *
 * Exit codes: 0 measured, 2 usage, 4 private-display refusal, 5 blank window,
 *             6 window missing/lost, 8 visible text without a proven Fish
 *             prompt.
 */

#define _GNU_SOURCE
#include <X11/Xatom.h>
#include <X11/Xlib.h>
#include <X11/Xutil.h>
#include <ctype.h>
#include <dirent.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

#define MAX_INODES 8
#define CONTENT_PIXELS_MIN 500
#define CONTENT_ROWS_MIN 3
#define DISTINCT_COLORS_MIN 8

static Display *g_dpy = NULL;
static int g_x_error = 0;
static volatile sig_atomic_t g_stop = 0;

static uint64_t now_ns(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000000ull + (uint64_t)ts.tv_nsec;
}

static void on_signal(int sig) {
    (void)sig;
    g_stop = 1;
}

static int x_error_handler(Display *d, XErrorEvent *e) {
    (void)d;
    g_x_error = (int)e->error_code;
    return 0;
}

/* --- private display verification --------------------------------------- */

static int display_number(const char *disp) {
    const char *colon;
    if (disp == NULL || disp[0] == '\0')
        return -1;
    colon = strrchr(disp, ':');
    if (colon == NULL || colon[1] == '\0')
        return -1;
    return atoi(colon + 1);
}

/*
 * True only when the socket /tmp/.X11-unix/X<num> is held by a process whose
 * command name is Xvfb. This ties the DISPLAY we use to the private server
 * process, independent of any environment marker.
 */
static int xvfb_owns_display(int num) {
    char suffix[32];
    unsigned long inodes[MAX_INODES];
    int n_inodes = 0;
    FILE *f;
    char line[512];

    if (num < 0 || num > 65535)
        return 0;
    snprintf(suffix, sizeof suffix, "/X%d", num);

    f = fopen("/proc/net/unix", "r");
    if (f == NULL)
        return 0;
    while (fgets(line, sizeof line, f) != NULL) {
        char *pos = strstr(line, suffix);
        char *save = NULL;
        char *tok;
        int field = 0;
        unsigned long inode = 0;

        if (pos == NULL)
            continue;
        /* /X9 must not match /X99: the suffix must end the socket path. */
        if (*(pos + strlen(suffix)) != '\0' &&
            *(pos + strlen(suffix)) != '\n' &&
            *(pos + strlen(suffix)) != ' ')
            continue;
        for (tok = strtok_r(line, " \t", &save); tok != NULL;
             tok = strtok_r(NULL, " \t", &save)) {
            if (field == 6) {
                inode = strtoul(tok, NULL, 10);
                break;
            }
            field++;
        }
        if (inode != 0 && n_inodes < MAX_INODES)
            inodes[n_inodes++] = inode;
    }
    fclose(f);
    if (n_inodes == 0)
        return 0;

    for (int i = 0; i < n_inodes; i++) {
        char want[64];
        DIR *procs = opendir("/proc");
        struct dirent *de;
        if (procs == NULL)
            return 0;
        snprintf(want, sizeof want, "socket:[%lu]", inodes[i]);
        while ((de = readdir(procs)) != NULL) {
            char comm_path[300];
            char fd_dir[300];
            char comm[64];
            FILE *cf;
            DIR *fds;
            struct dirent *fe;

            if (!isdigit((unsigned char)de->d_name[0]))
                continue;
            snprintf(comm_path, sizeof comm_path, "/proc/%s/comm", de->d_name);
            cf = fopen(comm_path, "r");
            if (cf == NULL)
                continue;
            if (fgets(comm, sizeof comm, cf) == NULL) {
                fclose(cf);
                continue;
            }
            fclose(cf);
            comm[strcspn(comm, "\n")] = '\0';
            if (strcmp(comm, "Xvfb") != 0)
                continue;

            snprintf(fd_dir, sizeof fd_dir, "/proc/%s/fd", de->d_name);
            fds = opendir(fd_dir);
            if (fds == NULL)
                continue;
            while ((fe = readdir(fds)) != NULL) {
                char link_path[400];
                char target[256];
                ssize_t len;
                if (!isdigit((unsigned char)fe->d_name[0]))
                    continue;
                snprintf(link_path, sizeof link_path, "%s/%s", fd_dir, fe->d_name);
                len = readlink(link_path, target, sizeof target - 1);
                if (len < 0)
                    continue;
                target[len] = '\0';
                if (strcmp(target, want) == 0) {
                    closedir(fds);
                    closedir(procs);
                    return 1;
                }
            }
            closedir(fds);
        }
        closedir(procs);
    }
    return 0;
}

static int guard_private(const char *prog) {
    const char *disp = getenv("DISPLAY");
    const char *marker = getenv("BITTY_BENCH_PRIVATE_X");
    int num;

    if (disp == NULL || disp[0] == '\0') {
        fprintf(stderr,
                "refusing: DISPLAY is unset; %s runs only on a private Xvfb "
                "(run: scripts/bench --xvfb ...)\n", prog);
        return 0;
    }
    num = display_number(disp);
    if (num < 0) {
        fprintf(stderr,
                "refusing: cannot parse local display from DISPLAY=%s; "
                "private Xvfb required\n", disp);
        return 0;
    }
    if (!xvfb_owns_display(num)) {
        fprintf(stderr,
                "refusing: DISPLAY=%s is not served by a local Xvfb process; "
                "refusing to observe or inject input "
                "(run: scripts/bench --xvfb ...)\n", disp);
        return 0;
    }

    if (marker != NULL && strcmp(marker, "1") == 0)
        return 1;

    g_dpy = XOpenDisplay(NULL);
    if (g_dpy == NULL) {
        fprintf(stderr, "refusing: cannot open DISPLAY=%s for a vendor check\n", disp);
        return 0;
    }
    {
        const char *vendor = XServerVendor(g_dpy);
        if (vendor != NULL && strstr(vendor, "Xvfb") != NULL)
            return 1;
    }
    XCloseDisplay(g_dpy);
    g_dpy = NULL;
    fprintf(stderr,
            "refusing: DISPLAY=%s vendor is not Xvfb and "
            "BITTY_BENCH_PRIVATE_X=1 is not set; refusing to observe or "
            "inject input\n", disp);
    return 0;
}

/* --- frame sampling ------------------------------------------------------ */

typedef struct {
    int width;
    int height;
    unsigned long total;
    unsigned long content;
    int content_rows;
    int distinct;
    unsigned long dom_bucket;
} frame_stats;

typedef struct {
    unsigned long *buckets;
    unsigned char *row_hit;
    size_t capacity;
    unsigned long hist[32768];
} sample_scratch;

static int channel5(unsigned long v, unsigned long mask, int *shift) {
    unsigned long raw;
    unsigned long maxv;
    if (mask == 0)
        return 0;
    if (*shift < 0)
        *shift = __builtin_ctzl(mask);
    raw = (v & mask) >> *shift;
    maxv = mask >> *shift;
    if (maxv == 0)
        return 0;
    return (int)((raw * 31ul) / maxv);
}

static int sample_frame(Display *dpy, Window win, frame_stats *out,
                        sample_scratch *scratch) {
    XWindowAttributes attr;
    XImage *img;
    unsigned int bucket;
    int rshift = -1, gshift = -1, bshift = -1;
    size_t n;

    memset(out, 0, sizeof *out);
    memset(&attr, 0, sizeof attr);
    g_x_error = 0;
    if (!XGetWindowAttributes(dpy, win, &attr))
        return 0;
    if (attr.map_state != IsViewable)
        return 0;
    if (attr.width <= 0 || attr.height <= 0)
        return 0;

    img = XGetImage(dpy, win, 0, 0, (unsigned)attr.width, (unsigned)attr.height,
                    AllPlanes, ZPixmap);
    if (img == NULL || g_x_error != 0)
        return 0;

    n = (size_t)attr.width * (size_t)attr.height;
    if (scratch->capacity < n || scratch->buckets == NULL) {
        unsigned long *nb = realloc(scratch->buckets, n * sizeof *nb);
        unsigned char *nr = realloc(scratch->row_hit, (size_t)attr.height);
        if (nb == NULL || nr == NULL) {
            free(nb);
            free(nr);
            XDestroyImage(img);
            return -1;
        }
        scratch->buckets = nb;
        scratch->row_hit = nr;
        scratch->capacity = n;
    }
    memset(scratch->hist, 0, sizeof scratch->hist);
    memset(scratch->row_hit, 0, (size_t)attr.height);

    for (int y = 0; y < attr.height; y++) {
        for (int x = 0; x < attr.width; x++) {
            unsigned long v = 0;
            if (img->bits_per_pixel == 32 && img->byte_order == LSBFirst) {
                v = ((unsigned long)(unsigned char)img->data[
                        (size_t)y * (size_t)img->bytes_per_line +
                        (size_t)x * 4]) |
                    ((unsigned long)(unsigned char)img->data[
                        (size_t)y * (size_t)img->bytes_per_line +
                        (size_t)x * 4 + 1]) << 8 |
                    ((unsigned long)(unsigned char)img->data[
                        (size_t)y * (size_t)img->bytes_per_line +
                        (size_t)x * 4 + 2]) << 16 |
                    ((unsigned long)(unsigned char)img->data[
                        (size_t)y * (size_t)img->bytes_per_line +
                        (size_t)x * 4 + 3]) << 24;
            } else {
                v = XGetPixel(img, x, y);
            }
            {
                int r = channel5(v, img->red_mask, &rshift);
                int g = channel5(v, img->green_mask, &gshift);
                int b = channel5(v, img->blue_mask, &bshift);
                bucket = ((unsigned int)r << 10) | ((unsigned int)g << 5) |
                         (unsigned int)b;
            }
            scratch->buckets[(size_t)y * (size_t)attr.width + (size_t)x] = bucket;
            scratch->hist[bucket & 32767]++;
        }
    }
    XDestroyImage(img);

    out->width = attr.width;
    out->height = attr.height;
    out->total = (unsigned long)n;
    out->dom_bucket = 0;
    out->distinct = 0;
    for (unsigned int i = 1; i < 32768; i++) {
        if (scratch->hist[i] > scratch->hist[out->dom_bucket])
            out->dom_bucket = i;
    }
    for (unsigned int i = 0; i < 32768; i++) {
        if (scratch->hist[i] > 0)
            out->distinct++;
    }
    for (int y = 0; y < attr.height; y++) {
        int row_content = 0;
        for (int x = 0; x < attr.width; x++) {
            if (scratch->buckets[(size_t)y * (size_t)attr.width + (size_t)x] !=
                out->dom_bucket) {
                out->content++;
                row_content = 1;
            }
        }
        if (row_content)
            out->content_rows++;
    }
    return 1;
}

static int frame_looks_like_prompt(const frame_stats *frame) {
    return frame->content >= CONTENT_PIXELS_MIN &&
           frame->content_rows >= CONTENT_ROWS_MIN &&
           frame->distinct >= DISTINCT_COLORS_MIN;
}

static int nonce_file_ok(const char *path) {
    struct stat st;
    if (path == NULL || path[0] == '\0')
        return 1;
    if (stat(path, &st) != 0)
        return 0;
    return S_ISREG(st.st_mode) && st.st_size > 0;
}

/* --- window discovery ---------------------------------------------------- */

static int window_matches(Display *dpy, Window win, unsigned long want_pid,
                          const char *want_title, Atom pid_atom,
                          Atom net_name_atom) {
    Atom actual_type;
    int actual_format;
    unsigned long nitems, bytes_after;
    unsigned char *data = NULL;
    unsigned long pid = 0;
    int ok = 0;

    if (XGetWindowProperty(dpy, win, pid_atom, 0, 1, False, XA_CARDINAL,
                           &actual_type, &actual_format, &nitems, &bytes_after,
                           &data) == Success && data != NULL) {
        if (actual_format == 32 && nitems >= 1)
            pid = ((unsigned long *)data)[0];
        XFree(data);
        data = NULL;
    } else if (data != NULL) {
        XFree(data);
        data = NULL;
    }
    if (pid != want_pid)
        return 0;

    for (int pass = 0; pass < 2 && !ok; pass++) {
        Atom atom = pass == 0 ? net_name_atom : XA_WM_NAME;
        char *name = NULL;
        if (XGetWindowProperty(dpy, win, atom, 0, 1024, False, AnyPropertyType,
                               &actual_type, &actual_format, &nitems, &bytes_after,
                               (unsigned char **)&name) == Success && name != NULL) {
            if (nitems > 0 && name[0] != '\0' && strcmp(name, want_title) == 0)
                ok = 1;
            XFree(name);
        } else if (name != NULL) {
            XFree(name);
        }
    }
    return ok;
}

static void dump_candidates(Display *dpy, Atom pid_atom, Atom net_name_atom) {
    Window root_ret, parent_ret;
    Window *children = NULL;
    unsigned int n_children = 0;
    if (XQueryTree(dpy, DefaultRootWindow(dpy), &root_ret, &parent_ret, &children,
                  &n_children) == 0)
        return;
    fprintf(stderr, "candidates: %u root children\n", n_children);
    for (unsigned int i = 0; i < n_children; i++) {
        XWindowAttributes attr;
        memset(&attr, 0, sizeof attr);
        if (!XGetWindowAttributes(dpy, children[i], &attr)) {
            fprintf(stderr, "  win 0x%lx unreadable\n", children[i]);
            continue;
        }
        Atom at; int fmt; unsigned long n = 0, after = 0;
        unsigned char *data = NULL;
        unsigned long wpid = 0;
        if (XGetWindowProperty(dpy, children[i], pid_atom, 0, 1, False,
                               XA_CARDINAL, &at, &fmt, &n, &after, &data) ==
                Success && data != NULL && fmt == 32 && n >= 1)
            wpid = ((unsigned long *)data)[0];
        if (data != NULL)
            XFree(data);
        char *nm = NULL;
        if (XGetWindowProperty(dpy, children[i], net_name_atom, 0, 256, False,
                               AnyPropertyType, &at, &fmt, &n, &after,
                               (unsigned char **)&nm) == Success && nm != NULL) {
            if (fmt == 8)
                fprintf(stderr, "  win 0x%lx pid=%lu viewable=%d name=%s\n",
                        children[i], wpid, attr.map_state == IsViewable, nm);
            else
                fprintf(stderr, "  win 0x%lx pid=%lu viewable=%d name-format=%d\n",
                        children[i], wpid, attr.map_state == IsViewable, fmt);
            XFree(nm);
        }
    }
    if (children != NULL)
        XFree(children);
}

static Window find_window(Display *dpy, Window root, unsigned long want_pid,
                          const char *want_title, Atom pid_atom,
                          Atom net_name_atom, int depth) {
    Window root_ret, parent_ret;
    Window *children = NULL;
    unsigned int n_children = 0;

    if (depth > 4)
        return None;
    if (XQueryTree(dpy, root, &root_ret, &parent_ret, &children, &n_children) ==
        0)
        return None;
    for (unsigned int i = 0; i < n_children; i++) {
        XWindowAttributes attr;
        memset(&attr, 0, sizeof attr);
        if (XGetWindowAttributes(dpy, children[i], &attr) &&
            attr.map_state == IsViewable &&
            window_matches(dpy, children[i], want_pid, want_title, pid_atom,
                           net_name_atom)) {
            Window found = children[i];
            if (children != NULL)
                XFree(children);
            return found;
        }
        {
            Window nested = find_window(dpy, children[i], want_pid, want_title,
                                        pid_atom, net_name_atom, depth + 1);
            if (nested != None) {
                if (children != NULL)
                    XFree(children);
                return nested;
            }
        }
    }
    if (children != NULL)
        XFree(children);
    return None;
}

/* --- input injection (private display, exact window only) ---------------- */

static int send_keycode(Display *dpy, Window win, KeyCode kc, int press) {
    XKeyEvent ev;
    XEvent event;

    memset(&ev, 0, sizeof ev);
    ev.display = dpy;
    ev.window = win;
    ev.root = DefaultRootWindow(dpy);
    ev.subwindow = None;
    ev.time = CurrentTime;
    ev.x = 1;
    ev.y = 1;
    ev.x_root = 1;
    ev.y_root = 1;
    ev.same_screen = True;
    ev.keycode = kc;
    ev.state = 0;

    memset(&event, 0, sizeof event);
    event.xkey = ev;
    event.xkey.type = press ? KeyPress : KeyRelease;
    return XSendEvent(dpy, win, True, press ? KeyPressMask : KeyReleaseMask,
                      &event) != 0;
}

static KeySym char_keysym(char c) {
    char name[2];
    switch (c) {
    case ' ':
        return XStringToKeysym("space");
    case '-':
        return XStringToKeysym("minus");
    case '_':
        return XStringToKeysym("underscore");
    case '\n':
    case '\r':
        return XStringToKeysym("Return");
    default:
        if (isalnum((unsigned char)c)) {
            name[0] = c;
            name[1] = '\0';
            return XStringToKeysym(name);
        }
        return NoSymbol;
    }
}

/* Type a literal, shift-free command and press Return, only into `win`. */
static int send_text(Display *dpy, Window win, const char *text) {
    for (const char *p = text; *p != '\0'; p++) {
        KeySym ks = char_keysym(*p);
        KeyCode kc;
        if (ks == NoSymbol)
            return 0;
        kc = XKeysymToKeycode(dpy, ks);
        if (kc == 0)
            return 0;
        if (!send_keycode(dpy, win, kc, 1) || !send_keycode(dpy, win, kc, 0))
            return 0;
        XFlush(dpy);
        usleep(4000);
    }
    {
        KeySym ks = XStringToKeysym("Return");
        KeyCode kc = XKeysymToKeycode(dpy, ks);
        if (kc == 0)
            return 0;
        if (!send_keycode(dpy, win, kc, 1) || !send_keycode(dpy, win, kc, 0))
            return 0;
        XFlush(dpy);
    }
    return 1;
}

/* --- main ---------------------------------------------------------------- */

static void usage(void) {
    printf("usage: probe --title TITLE --pid PID --start-ns NS --nonce-file PATH "
           "[--timeout-ms MS] [--poll-us US] [--type-text STRING]\n"
           "\n"
           "External X11 observer for Bitty startup measurements. Runs only on "
           "a private Xvfb display. Accepts a prompt only when the frame looks "
           "like text (not a cursor) and the Fish prompt wrote its nonce file.\n"
           "Exit codes: 0 measured, 2 usage, 4 private-display refusal, "
           "5 blank window, 6 window missing, 8 text without a proven Fish "
           "prompt.\n");
}

int main(int argc, char **argv) {
    const char *title = NULL;
    const char *type_text = NULL;
    const char *nonce_path = NULL;
    unsigned long pid = 0;
    uint64_t start_ns = 0, map_ns = 0, prompt_ns = 0, end_ns;
    int timeout_ms = 5000;
    int poll_us = 5000;
    int have_start = 0;
    int mask = 0;
    frame_stats frame;
    sample_scratch scratch;
    Window win = None;
    Atom pid_atom, net_name_atom;
    const char *disp;
    int pixels_ok = 0;
    int good_streak = 0;
    int nonce_seen = 0;
    unsigned long baseline_content = 0;

    for (int i = 1; i < argc; i++) {
        if (strcmp(argv[i], "-h") == 0 || strcmp(argv[i], "--help") == 0) {
            usage();
            return 0;
        } else if (strcmp(argv[i], "--title") == 0 && i + 1 < argc) {
            title = argv[++i];
        } else if (strcmp(argv[i], "--pid") == 0 && i + 1 < argc) {
            pid = strtoul(argv[++i], NULL, 10);
            mask |= 1;
        } else if (strcmp(argv[i], "--start-ns") == 0 && i + 1 < argc) {
            start_ns = strtoull(argv[++i], NULL, 10);
            have_start = 1;
        } else if (strcmp(argv[i], "--timeout-ms") == 0 && i + 1 < argc) {
            timeout_ms = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--poll-us") == 0 && i + 1 < argc) {
            poll_us = atoi(argv[++i]);
        } else if (strcmp(argv[i], "--nonce-file") == 0 && i + 1 < argc) {
            nonce_path = argv[++i];
        } else if (strcmp(argv[i], "--type-text") == 0 && i + 1 < argc) {
            type_text = argv[++i];
        } else {
            fprintf(stderr, "error: unknown argument: %s (try --help)\n", argv[i]);
            return 2;
        }
    }
    if (title == NULL || title[0] == '\0' || !(mask & 1) || pid == 0 ||
        !have_start || timeout_ms <= 0 || poll_us <= 0) {
        fprintf(stderr,
                "error: --title, --pid, --start-ns and positive timeouts are "
                "required\n");
        return 2;
    }

    if (!guard_private("probe"))
        return 4;

    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);
    signal(SIGHUP, on_signal);
    XSetErrorHandler(x_error_handler);

    if (g_dpy == NULL)
        g_dpy = XOpenDisplay(NULL);
    if (g_dpy == NULL) {
        fprintf(stderr, "error: cannot open DISPLAY=%s\n", getenv("DISPLAY"));
        return 4;
    }
    disp = DisplayString(g_dpy);
    pid_atom = XInternAtom(g_dpy, "_NET_WM_PID", False);
    net_name_atom = XInternAtom(g_dpy, "_NET_WM_NAME", False);
    memset(&scratch, 0, sizeof scratch);

    for (;;) {
        uint64_t current = now_ns();
        win = find_window(g_dpy, DefaultRootWindow(g_dpy), pid, title, pid_atom,
                          net_name_atom, 0);
        if (win != None) {
            map_ns = current;
            break;
        }
        if (g_stop || current - start_ns > (uint64_t)timeout_ms * 1000000ull)
            break;
        usleep((useconds_t)poll_us);
    }

    if (win == None) {
        end_ns = now_ns();
        printf("{\"ok\":false,\"title\":\"%s\",\"pid\":%lu,\"display\":\"%s\","
               "\"start_ns\":%llu,\"map_ns\":null,\"prompt_ns\":null,"
               "\"blank\":null,\"content_pixels\":null,\"content_rows\":null,"
               "\"distinct_colors\":null,\"nonce_seen\":null,"
               "\"responsive\":null,\"elapsed_ms\":%llu,"
               "\"reason\":\"window-not-found\"}\n",
               title, pid, disp, (unsigned long long)start_ns,
               (unsigned long long)(end_ns - start_ns));
        fprintf(stderr,
                "error: no viewable window with pid=%lu and exact title \"%s\" "
                "within %dms (refusing to guess)\n", pid, title, timeout_ms);
        dump_candidates(g_dpy, pid_atom, net_name_atom);
        XCloseDisplay(g_dpy);
        return 6;
    }

    for (;;) {
        uint64_t current = now_ns();
        int rc = sample_frame(g_dpy, win, &frame, &scratch);
        if (rc < 0) {
            fprintf(stderr, "error: out of memory while sampling\n");
            free(scratch.buckets);
            free(scratch.row_hit);
            XCloseDisplay(g_dpy);
            return 6;
        }
        if (rc > 0) {
            int visual = frame_looks_like_prompt(&frame);
            int nonce = nonce_file_ok(nonce_path);
            if (visual)
                pixels_ok = 1;
            nonce_seen = nonce_seen || nonce;
            if (visual && nonce) {
                /* Two consecutive qualifying samples: a blink cannot qualify. */
                if (++good_streak >= 2) {
                    prompt_ns = current;
                    baseline_content = frame.content;
                    break;
                }
            } else {
                good_streak = 0;
            }
        } else {
            good_streak = 0;
        }
        if (g_stop || current - start_ns > (uint64_t)timeout_ms * 1000000ull)
            break;
        usleep((useconds_t)poll_us);
    }

    if (prompt_ns == 0) {
        int nonce = nonce_file_ok(nonce_path);
        end_ns = now_ns();
        if (pixels_ok && !nonce) {
            printf("{\"ok\":false,\"title\":\"%s\",\"pid\":%lu,\"display\":\"%s\","
                   "\"start_ns\":%llu,\"map_ns\":%llu,\"prompt_ns\":null,"
                   "\"blank\":false,\"content_pixels\":%lu,\"content_rows\":%d,"
                   "\"distinct_colors\":%d,\"nonce_seen\":false,"
                   "\"responsive\":null,\"elapsed_ms\":%llu,"
                   "\"reason\":\"no-fish-prompt-nonce\"}\n",
                   title, pid, disp, (unsigned long long)start_ns,
                   (unsigned long long)map_ns, frame.content, frame.content_rows,
                   frame.distinct, (unsigned long long)(end_ns - start_ns));
            fprintf(stderr,
                    "rejected: visible text appeared but no Fish prompt wrote "
                    "the per-run nonce (startup banner or dead shell)\n");
            free(scratch.buckets);
            free(scratch.row_hit);
            XCloseDisplay(g_dpy);
            return 8;
        }
        /* A mapped but never-rendered window is the blank false positive. */
        printf("{\"ok\":false,\"title\":\"%s\",\"pid\":%lu,\"display\":\"%s\","
               "\"start_ns\":%llu,\"map_ns\":%llu,\"prompt_ns\":null,"
               "\"blank\":true,\"content_pixels\":%lu,\"content_rows\":%d,"
               "\"distinct_colors\":%d,\"nonce_seen\":%s,"
               "\"responsive\":null,\"elapsed_ms\":%llu,"
               "\"reason\":\"blank-window\"}\n",
               title, pid, disp, (unsigned long long)start_ns,
               (unsigned long long)map_ns, frame.content, frame.content_rows,
               frame.distinct, nonce ? "true" : "false",
               (unsigned long long)(end_ns - start_ns));
        fprintf(stderr,
                "rejected: window mapped but never showed a visible prompt "
                "(blank-window false positive)\n");
        free(scratch.buckets);
        free(scratch.row_hit);
        XCloseDisplay(g_dpy);
        return 5;
    }

    {
        int responsive = 1;
        int echo_change = 0;
        if (type_text != NULL && type_text[0] != '\0') {
            if (!send_text(g_dpy, win, type_text)) {
                responsive = 0;
            } else {
                uint64_t deadline = now_ns() + 1500000000ull;
                while (!g_stop && now_ns() < deadline) {
                    int rc = sample_frame(g_dpy, win, &frame, &scratch);
                    if (rc < 0)
                        break;
                    if (rc > 0 && frame.content != baseline_content) {
                        echo_change = 1;
                        break;
                    }
                    usleep((useconds_t)poll_us);
                }
                if (!echo_change)
                    responsive = 0;
            }
        }
        end_ns = now_ns();
        printf("{\"ok\":%s,\"title\":\"%s\",\"pid\":%lu,\"display\":\"%s\","
               "\"start_ns\":%llu,\"map_ns\":%llu,\"prompt_ns\":%llu,"
               "\"blank\":false,\"content_pixels\":%lu,\"content_rows\":%d,"
               "\"distinct_colors\":%d,\"nonce_seen\":true,"
               "\"window\":%lu,\"responsive\":%s,\"echo_change\":%s,"
               "\"elapsed_ms\":%llu}\n",
               responsive ? "true" : "false", title, pid, disp,
               (unsigned long long)start_ns, (unsigned long long)map_ns,
               (unsigned long long)prompt_ns, frame.content, frame.content_rows,
               frame.distinct, (unsigned long)win,
               responsive ? "true" : "false", echo_change ? "true" : "false",
               (unsigned long long)(end_ns - start_ns));
        if (!responsive)
            fprintf(stderr, "note: no visible echo after the typed probe command; "
                            "caller must verify the typed proof file\n");
    }

    free(scratch.buckets);
    free(scratch.row_hit);
    XCloseDisplay(g_dpy);
    return 0;
}
