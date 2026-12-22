// SPDX-License-Identifier: MIT
// NUP Uplink: the screen, drawn by hand on a linear 1280x720 framebuffer.
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/statvfs.h>
#include <time.h>
#define TEXT_IMPL
#include "text.h"
#include "ui.h"
#include "sdgames.h"

#define STB_TRUETYPE_IMPLEMENTATION
#define STBTT_STATIC
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#include "stb_truetype.h"
#pragma GCC diagnostic pop
#include "fallback_ttf.h"

#define W 1280
#define H 720

static Framebuffer g_fb;
static u32* g_px;           // the frame being drawn
static u32 g_stride;        // in pixels
static bool g_fbOk;
static stbtt_fontinfo g_font;
static bool g_fontOk, g_plOn;

//---------------------------------------------------------------------------
// State shown on the screen
//---------------------------------------------------------------------------
#define LOG_LINES 8
#define LOG_LEN   160
static struct {
    char status[128];
    u32 statusColor;
    bool connected;
    char speed[48];
    bool saves;
    UiDir dir;
    char file[512];
    u64 done, total;
    double mibs;
    u64 t0;                  // when the transfer began (ns)
    bool lastOk, hadTransfer;
    u32 filesIn, filesOut;
    u64 bytesIn, bytesOut;
    char log[LOG_LINES][LOG_LEN];
    int logCount;
    u64 sdFree, sdTotal, sdChecked;
    bool dirty;
    u64 lastDraw;
    UiTab tab;
    int sel, top;
    char busy[256];
    char busyTitle[96];
    bool busyDeleting;
    int confirmN;
    u64 confirmBytes;
    char gamesNote[160];
    u32 gamesNoteColor;
    char dlgTitle[160], dlgLine1[200], dlgLine2[200], dlgYes[64];
    u32 dlgColor;
} S;

static u64 nowNs(void) { return armTicksToNs(armGetSystemTick()); }

//---------------------------------------------------------------------------
// Pixels
//---------------------------------------------------------------------------
static inline u32 blend(u32 dst, u32 src, u32 a) {   // a 0..255, src opaque colour
    if (a >= 255) return src;
    if (!a) return dst;
    u32 ia = 255 - a;
    u32 r = ((src & 0xFF) * a + (dst & 0xFF) * ia) / 255;
    u32 g = (((src >> 8) & 0xFF) * a + ((dst >> 8) & 0xFF) * ia) / 255;
    u32 b = (((src >> 16) & 0xFF) * a + ((dst >> 16) & 0xFF) * ia) / 255;
    return 0xFF000000u | (b << 16) | (g << 8) | r;
}

static void fillRect(int x, int y, int w, int h, u32 c) {
    if (x < 0) { w += x; x = 0; }
    if (y < 0) { h += y; y = 0; }
    if (x + w > W) w = W - x;
    if (y + h > H) h = H - y;
    if (w <= 0 || h <= 0) return;
    for (int j = 0; j < h; j++) {
        u32* row = g_px + (y + j) * g_stride + x;
        for (int i = 0; i < w; i++) row[i] = c;
    }
}

static u32 mix(u32 a, u32 b, float t) {
    int r = (a & 0xFF) + (int)(((int)(b & 0xFF) - (int)(a & 0xFF)) * t);
    int g = ((a >> 8) & 0xFF) + (int)(((int)((b >> 8) & 0xFF) - (int)((a >> 8) & 0xFF)) * t);
    int bl = ((a >> 16) & 0xFF) + (int)(((int)((b >> 16) & 0xFF) - (int)((a >> 16) & 0xFF)) * t);
    return RGB(r, g, bl);
}

// Rounded rectangle, antialiased corners; with `to` != 0, a horizontal gradient.
static void roundRect(int x, int y, int w, int h, int r, u32 c, u32 to) {
    if (w <= 0 || h <= 0) return;
    if (r > 3) r = 3;                         // Matrix: almost square corners
    if (r * 2 > h) r = h / 2;
    if (r * 2 > w) r = w / 2;
    for (int j = 0; j < h; j++) {
        int yy = y + j;
        if (yy < 0 || yy >= H) continue;
        u32* row = g_px + yy * g_stride;
        float dy = 0;
        if (j < r) dy = r - j - 0.5f;
        else if (j >= h - r) dy = j - (h - r) + 0.5f;
        for (int i = 0; i < w; i++) {
            int xx = x + i;
            if (xx < 0 || xx >= W) continue;
            u32 col = to ? mix(c, to, w > 1 ? (float)i / (w - 1) : 0) : c;
            float dx = 0;
            if (i < r) dx = r - i - 0.5f;
            else if (i >= w - r) dx = i - (w - r) + 0.5f;
            if (dx > 0 && dy > 0) {
                float d = sqrtf(dx * dx + dy * dy) - r;
                if (d >= 0.5f) continue;
                if (d > -0.5f) { row[xx] = blend(row[xx], col, (u32)((0.5f - d) * 255)); continue; }
            }
            row[xx] = col;
        }
    }
}

static void circle(int cx, int cy, int r, u32 c) { roundRect(cx - r, cy - r, r * 2, r * 2, r, c, 0); }

//---------------------------------------------------------------------------
// Text: the console's standard font (pl), or DejaVu Sans Bold if it cannot be had
//---------------------------------------------------------------------------
typedef struct { u32 cp; u16 size; s16 xoff, yoff; u16 w, h; s16 adv; u8* bmp; } Glyph;
#define GCACHE 1024
static Glyph g_cache[GCACHE];

static Glyph* glyph(u32 cp, int size) {
    u32 hsh = (cp * 2654435761u ^ (u32)size * 40503u) & (GCACHE - 1);
    for (int probe = 0; probe < 8; probe++) {
        Glyph* g = &g_cache[(hsh + probe) & (GCACHE - 1)];
        if (g->size == size && g->cp == cp) return g;
        if (!g->size || probe == 7) {
            if (g->bmp) free(g->bmp);
            memset(g, 0, sizeof(*g));
            float sc = stbtt_ScaleForPixelHeight(&g_font, (float)size);
            int adv, lsb, x0, y0, x1, y1;
            int gi = stbtt_FindGlyphIndex(&g_font, (int)cp);
            stbtt_GetGlyphHMetrics(&g_font, gi, &adv, &lsb);
            stbtt_GetGlyphBitmapBox(&g_font, gi, sc, sc, &x0, &y0, &x1, &y1);
            g->cp = cp; g->size = size;
            g->adv = (s16)lroundf(adv * sc);
            g->xoff = x0; g->yoff = y0;
            g->w = x1 > x0 ? x1 - x0 : 0; g->h = y1 > y0 ? y1 - y0 : 0;
            if (g->w && g->h) {
                g->bmp = malloc(g->w * g->h);
                if (g->bmp) stbtt_MakeGlyphBitmap(&g_font, g->bmp, g->w, g->h, g->w, sc, sc, gi);
            }
            return g;
        }
    }
    return NULL;
}

static u32 utf8Next(const char** s) {
    const u8* p = (const u8*)*s;
    u32 c = *p++;
    if (c >= 0xF0 && p[0] && p[1] && p[2]) { c = ((c & 7) << 18) | ((p[0] & 63) << 12) | ((p[1] & 63) << 6) | (p[2] & 63); p += 3; }
    else if (c >= 0xE0 && p[0] && p[1]) { c = ((c & 15) << 12) | ((p[0] & 63) << 6) | (p[1] & 63); p += 2; }
    else if (c >= 0xC0 && p[0]) { c = ((c & 31) << 6) | (p[0] & 63); p += 1; }
    *s = (const char*)p;
    return c;
}

static int textWidth(const char* s, int size) {
    if (!g_fontOk) return 0;
    int w = 0;
    while (*s) { Glyph* g = glyph(utf8Next(&s), size); if (g) w += g->adv; }
    return w;
}

// Draws `s` with its baseline at y; bold draws it twice, one pixel apart. Returns the width.
static int text(int x, int y, const char* s, int size, u32 c, bool bold) {
    if (!g_fontOk) return 0;
    int x0 = x;
    while (*s) {
        Glyph* g = glyph(utf8Next(&s), size);
        if (!g) continue;
        if (g->bmp) {
            for (int pass = 0; pass < (bold ? 2 : 1); pass++) {
                int gx = x + g->xoff + pass, gy = y + g->yoff;
                for (int j = 0; j < g->h; j++) {
                    int yy = gy + j;
                    if (yy < 0 || yy >= H) continue;
                    u32* row = g_px + yy * g_stride;
                    const u8* src = g->bmp + j * g->w;
                    for (int i = 0; i < g->w; i++) {
                        int xx = gx + i;
                        if (xx >= 0 && xx < W && src[i]) row[xx] = blend(row[xx], c, src[i]);
                    }
                }
            }
        }
        x += g->adv + (bold ? 1 : 0);
    }
    return x - x0;
}

// `s` cut to fit `maxw`: the end kept (paths) with "…" in front, or the start with "…" after.
static void fit(char* out, size_t outSize, const char* src, int size, int maxw, bool keepEnd) {
    char tmp[640];
    snprintf(tmp, sizeof tmp, "%s", src);        // (out and src may be the same buffer)
    const char* s = tmp;
    snprintf(out, outSize, "%s", s);
    if (textWidth(out, size) <= maxw) return;
    size_t n = strlen(s);
    if (keepEnd) {
        const char* p = s;
        while (*p) {
            utf8Next(&p);
            snprintf(out, outSize, "…%s", p);
            if (textWidth(out, size) <= maxw) return;
        }
    } else {
        while (n > 0) {
            do { n--; } while (n > 0 && (((const u8*)s)[n] & 0xC0) == 0x80);
            snprintf(out, outSize, "%.*s…", (int)n, s);
            if (textWidth(out, size) <= maxw) return;
        }
    }
}

//---------------------------------------------------------------------------
// Numbers
//---------------------------------------------------------------------------
static void human(char* out, size_t n, u64 b) {
    if (b >= (1ull << 30)) snprintf(out, n, "%.2f GiB", b / 1073741824.0);
    else if (b >= (1ull << 20)) snprintf(out, n, "%.1f MiB", b / 1048576.0);
    else if (b >= 1024) snprintf(out, n, "%.0f KiB", b / 1024.0);
    else snprintf(out, n, "%llu B", (unsigned long long)b);
}

static void duration(char* out, size_t n, u64 secs) {
    unsigned long long s = secs;
    if (s >= 3600) snprintf(out, n, "%llu:%02llu:%02llu", s / 3600, s / 60 % 60, s % 60);
    else snprintf(out, n, "%llu:%02llu", s / 60, s % 60);
}

static void checkSd(bool force) {
    u64 t = nowNs();
    if (!force && S.sdChecked && t - S.sdChecked < 3000000000ull) return;
    S.sdChecked = t;
    struct statvfs v;
    if (statvfs("sdmc:/", &v) == 0) {
        S.sdFree = (u64)v.f_bavail * v.f_frsize;
        S.sdTotal = (u64)v.f_blocks * v.f_frsize;
    }
}

//---------------------------------------------------------------------------
// The screen
//---------------------------------------------------------------------------
static void card(int x, int y, int w, int h, const char* title, u32 titleColor) {
    roundRect(x - 1, y - 1, w + 2, h + 2, 14, C_BORDER, 0);
    roundRect(x, y, w, h, 13, C_PANEL, 0);
    if (title) text(x + 22, y + 32, title, 16, titleColor, true);
}

//---------------------------------------------------------------------------
// Touch: every button on the screen leaves its rectangle here, with the pad button it stands for
//---------------------------------------------------------------------------
#define MAX_HITS 24
static struct { int x, y, w, h; u64 mask; } g_hits[MAX_HITS];
static int g_hitN;
static struct { int y, idx; } g_rowHits[8];
static int g_rowHitN;

static void hit(int x, int y, int w, int h, u64 mask) {
    if (g_hitN < MAX_HITS) { g_hits[g_hitN].x = x; g_hits[g_hitN].y = y; g_hits[g_hitN].w = w; g_hits[g_hitN].h = h; g_hits[g_hitN].mask = mask; g_hitN++; }
}

static u64 glyphMask(const char* g) {
    switch (g[0]) {
    case 'A': return HidNpadButton_A;
    case 'B': return HidNpadButton_B;
    case 'X': return HidNpadButton_X;
    case 'Y': return HidNpadButton_Y;
    case 'L': return HidNpadButton_L;
    case 'R': return HidNpadButton_R;
    case '+': return HidNpadButton_Plus;
    case '-': return HidNpadButton_Minus;
    }
    return 0;
}

// A button in its own box (it can be touched as well): the pad glyph in a chip and what it does. `y` is the
// box's top; returns its width.
#define BTN_H 42
static int button(int x, int y, const char* glyphText, const char* label) {
    int w = 12 + 30 + 10 + textWidth(label, 16) + 16;
    roundRect(x - 1, y - 1, w + 2, BTN_H + 2, 3, C_BORDER, 0);
    roundRect(x, y, w, BTN_H, 3, C_PANEL, 0);
    roundRect(x + 10, y + 7, 30, 28, 3, C_PANEL2, 0);
    int gw = textWidth(glyphText, 17);
    text(x + 25 - gw / 2, y + 28, glyphText, 17, C_ACC2, true);
    text(x + 52, y + 27, label, 16, C_TEXT, false);
    hit(x, y, w, BTN_H, glyphMask(glyphText));
    return w;
}

u64 uiTouchButton(int x, int y) {
    for (int i = g_hitN - 1; i >= 0; i--)
        if (x >= g_hits[i].x && x < g_hits[i].x + g_hits[i].w && y >= g_hits[i].y && y < g_hits[i].y + g_hits[i].h)
            return g_hits[i].mask;
    return 0;
}

static u32 kindColor(GameKind k) {
    switch (k) {
    case GK_NUP_NX2: return C_GOLD;
    case GK_NUP_NL:  return C_ACC2;
    case GK_DIR_NX2: return C_CYAN;
    default:         return C_PURPLE;
    }
}
static const char* kindName(GameKind k) {
    static const TextId ids[GK_COUNT] = { TX_K_NUP_NX2, TX_K_NUP_NL, TX_K_DIR_NX2, TX_K_DIR_NL };
    return k < GK_COUNT ? T(ids[k]) : "?";
}

static void blitIcon(int x, int y, const u32* icon) {
    for (int j = 0; j < GAME_ICON; j++) {
        int yy = y + j;
        if (yy < 0 || yy >= H) continue;
        u32* row = g_px + yy * g_stride;
        for (int i = 0; i < GAME_ICON; i++) {
            int xx = x + i;
            if (xx < 0 || xx >= W) continue;
            // rounded corners (radius 10)
            int dx = i < 10 ? 10 - i : (i >= GAME_ICON - 10 ? i - (GAME_ICON - 11) : 0);
            int dy = j < 10 ? 10 - j : (j >= GAME_ICON - 10 ? j - (GAME_ICON - 11) : 0);
            if (dx * dx + dy * dy > 100) continue;
            row[xx] = icon[j * GAME_ICON + i];
        }
    }
}

static void dim(void) {   // darkens the whole frame under a dialog
    for (int y = 0; y < H; y++) {
        u32* row = g_px + y * g_stride;
        for (int x = 0; x < W; x++) row[x] = blend(row[x], RGB(0, 0, 0), 150);
    }
}

static void drawTabs(void) {
    const char* names[2] = { T(TX_TAB_MTP), T(TX_TAB_GAMES) };
    int x = 40;
    for (int i = 0; i < 2; i++) {
        int w = textWidth(names[i], 17) + (int)strlen(names[i]) + 44;
        bool on = (int)S.tab == i;
        if (on) roundRect(x, 102, w, 36, 18, C_ACC, C_ACC2);
        else { roundRect(x - 1, 101, w + 2, 38, 19, C_BORDER, 0); roundRect(x, 102, w, 36, 18, C_PANEL, 0); }
        text(x + 22, 126, names[i], 17, on ? C_BG : C_MUTED, true);
        if (!on) hit(x, 102, w, 36, i == UI_TAB_MTP ? HidNpadButton_L : HidNpadButton_R);   // (touching the other one)
        x += w + 12;
    }
}

static void drawMtp(void) {
    char buf[640], a[32], b[32], c[32];
    const int o = 40;   // below the tabs

    // Status
    card(40, 112 + o, 1200, 96, NULL, 0);
    circle(82, 160 + o, 13, S.statusColor);
    circle(82, 160 + o, 6, C_PANEL);
    fit(buf, sizeof buf, S.status, 28, 760, false);
    text(112, 156 + o, buf, 28, C_TEXT, true);
    fit(buf, sizeof buf, S.saves ? T(TX_SHOWING_SAVES) : T(TX_SHOWING_SD), 17, 760, false);
    text(113, 186 + o, buf, 17, C_MUTED, false);
    if (S.connected && S.speed[0]) {
        int sw = textWidth(S.speed, 18) + (int)strlen(S.speed) + 32;   // bold: one pixel more per glyph
        roundRect(1240 - 24 - sw, 142 + o, sw, 36, 18, C_PANEL2, 0);
        text(1240 - 24 - sw + 16, 167 + o, S.speed, 18, C_GOLD, true);
    }

    // Transfer
    const int ty = 224 + o;
    card(40, ty, 1200, 180, T(TX_TRANSFER), C_GOLD);
    if (S.dir == UI_IDLE) {
        const char* msg = S.hadTransfer ? (S.lastOk ? T(TX_LAST_OK) : T(TX_LAST_FAIL)) : T(TX_NO_TRANSFER);
        text(62, ty + 74, msg, 24, S.hadTransfer && !S.lastOk ? C_RED2 : C_TEXT, true);
        if (S.hadTransfer && S.file[0]) {
            fit(buf, sizeof buf, S.file, 18, 1150, true);
            text(62, ty + 106, buf, 18, C_MUTED, false);
        }
        if (!S.connected) text(62, ty + 152, T(TX_HINT_CONNECT), 17, C_MUTED, false);
    } else {
        text(62, ty + 64, S.dir == UI_RECV ? T(TX_RECEIVING) : T(TX_SENDING), 18, S.dir == UI_RECV ? C_LIME : C_GOLD, true);
        fit(buf, sizeof buf, S.file, 22, 1000, true);
        text(62, ty + 96, buf, 22, C_TEXT, true);
        bool known = S.total != UINT64_MAX && S.total > 0;
        float frac = known ? (float)((double)S.done / (double)S.total) : 0;
        if (frac > 1) frac = 1;
        roundRect(62, ty + 114, 1156, 20, 10, C_PANEL2, 0);
        // in blocks, like a terminal: ██████░░░░
        int fillw = (int)(1156 * frac);
        for (int bx = 0; bx + 12 <= fillw; bx += 15) fillRect(62 + bx, ty + 114, 12, 20, mix(C_ACC, C_ACC2, bx / 1156.0f));
        human(a, sizeof a, S.done);
        if (known) {
            human(b, sizeof b, S.total);
            u64 left = (S.mibs > 0.1) ? (u64)(((double)(S.total - (S.done < S.total ? S.done : S.total))) / 1048576.0 / S.mibs) : 0;
            duration(c, sizeof c, left);
            snprintf(buf, sizeof buf, "%s / %s   ·   %.1f MiB/s   ·   %s %s", a, b, S.mibs, T(TX_LEFT), c);
            char pct[16];
            snprintf(pct, sizeof pct, "%d%%", (int)(frac * 100));
            text(1218 - textWidth(pct, 28), ty + 96, pct, 28, C_TEXT, true);
        } else {
            snprintf(buf, sizeof buf, "%s   ·   %.1f MiB/s", a, S.mibs);
        }
        text(62, ty + 162, buf, 18, C_MUTED, false);
    }

    // Session and SD card
    const int by = 420 + o;
    card(40, by, 400, 186, T(TX_SESSION), C_LIME);
    human(a, sizeof a, S.bytesIn);
    snprintf(buf, sizeof buf, "%s  %u  ·  %s", T(TX_RECEIVED), S.filesIn, a);
    text(62, by + 62, buf, 18, C_TEXT, false);
    human(a, sizeof a, S.bytesOut);
    snprintf(buf, sizeof buf, "%s  %u  ·  %s", T(TX_SENT), S.filesOut, a);
    text(62, by + 92, buf, 18, C_TEXT, false);
    if (S.sdTotal) {
        human(a, sizeof a, S.sdFree);
        human(b, sizeof b, S.sdTotal);
        snprintf(buf, sizeof buf, "%s  %s / %s", T(TX_SD_FREE), a, b);
        text(62, by + 134, buf, 18, C_TEXT, false);
        float used = 1.0f - (float)((double)S.sdFree / (double)S.sdTotal);
        roundRect(62, by + 150, 356, 12, 6, C_PANEL2, 0);
        if (used > 0) roundRect(62, by + 150, (int)(356 * used) < 12 ? 12 : (int)(356 * used), 12, 6,
                                used > 0.9f ? C_RED : C_GOLD, 0);
    }

    // Log
    card(460, by, 780, 186, T(TX_LOG), C_MUTED);
    int first = S.logCount > LOG_LINES - 1 ? S.logCount - (LOG_LINES - 1) : 0;
    int yy = by + 56;
    for (int i = first; i < S.logCount; i++) {
        fit(buf, sizeof buf, S.log[i % LOG_LINES], 15, 736, false);
        text(482, yy, buf, 15, i == S.logCount - 1 ? C_TEXT : C_MUTED, false);
        yy += 18;
    }
}

#define ROW_H    78
#define ROWS     6
#define LIST_Y   196

static void drawGames(void) {
    char buf[640], a[32];
    int n = gamesCount();
    // legend: the four formats, each in its colour, with how many there are
    int cnt[GK_COUNT] = {0};
    u64 markedBytes = 0;
    int marked = 0;
    for (int i = 0; i < n; i++) {
        Game* g = gamesAt(i);
        if (g->deleted) continue;
        cnt[g->kind]++;
        if (g->marked) { marked++; markedBytes += g->size; }
    }
    int lx = 40;
    for (int k = 0; k < GK_COUNT; k++) {
        snprintf(buf, sizeof buf, "%s  %d", kindName((GameKind)k), cnt[k]);
        int w = textWidth(buf, 15) + 40;
        roundRect(lx - 2, 152, w + 4, 30, 15, kindColor((GameKind)k), 0);
        roundRect(lx, 154, w, 26, 13, C_PANEL, 0);
        circle(lx + 16, 167, 6, kindColor((GameKind)k));
        text(lx + 30, 172, buf, 15, C_TEXT, false);
        lx += w + 14;
    }
    human(a, sizeof a, markedBytes);
    snprintf(buf, sizeof buf, "%s  %d  ·  %s", T(TX_MARKED), marked, a);
    text(1240 - textWidth(buf, 17) - (int)strlen(buf), 173, buf, 17, marked ? C_GOLD : C_MUTED, true);

    // the list
    int shown = 0;
    for (int i = 0; i < n; i++) if (!gamesAt(i)->deleted) shown++;
    if (!shown && !S.busy[0]) {
        card(40, LIST_Y, 1200, 120, NULL, 0);
        text(64, LIST_Y + 68, T(TX_NO_GAMES), 20, C_MUTED, false);
    }
    if (S.sel < S.top) S.top = S.sel;
    if (S.sel >= S.top + ROWS) S.top = S.sel - ROWS + 1;
    if (S.top < 0) S.top = 0;
    int row = 0;
    for (int i = S.top; i < n && row < ROWS; i++) {
        Game* g = gamesAt(i);
        if (g->deleted) continue;
        int y = LIST_Y + row * ROW_H;
        bool cur = i == S.sel;
        if (g_rowHitN < 8) { g_rowHits[g_rowHitN].y = y; g_rowHits[g_rowHitN].idx = i; g_rowHitN++; }
        u32 kc = kindColor(g->kind);
        roundRect(40, y, 1200, ROW_H - 8, 14, cur ? C_HEAD : kc, 0);
        roundRect(43, y + 3, 1194, ROW_H - 14, 12, cur ? C_PANEL2 : C_PANEL, 0);
        roundRect(43, y + 3, 8, ROW_H - 14, 4, kc, 0);     // the format's colour on the left edge
        // checkbox
        roundRect(68, y + 22, 26, 26, 6, g->marked ? C_ACC2 : C_BORDER, 0);
        if (!g->marked) roundRect(70, y + 24, 22, 22, 5, C_PANEL, 0);
        else text(73, y + 43, "✓", 20, C_BG, true);
        // icon
        if (g->icon) blitIcon(108, y + 3, g->icon);
        else { roundRect(108, y + 3, GAME_ICON, GAME_ICON, 10, C_PANEL2, 0); }
        // title and the line under it
        fit(buf, sizeof buf, g->title, 22, 760, false);
        text(190, y + 32, buf, 22, C_TEXT, true);
        human(a, sizeof a, g->size);
        int x2 = 190 + text(190, y + 58, kindName(g->kind), 16, kc, true) + 14;
        snprintf(buf, sizeof buf, "%016llX", (unsigned long long)g->tid);
        x2 += text(x2, y + 58, g->tid ? buf : "—", 16, C_MUTED, false) + 14;
        if (g->nextra) {
            snprintf(buf, sizeof buf, T(TX_WITH_NSP), g->nextra);
            text(x2, y + 58, buf, 16, C_MUTED, false);
        }
        int sx = 1212 - textWidth(a, 22);
        text(sx, y + 44, a, 22, C_TEXT, true);
        if (g->inPlace) {                                  // its files are in a donor's place: locked
            int bw = textWidth(T(TX_IN_USE), 15) + (int)strlen(T(TX_IN_USE)) + 24;
            roundRect(sx - bw - 16, y + 24, bw, 28, 14, C_ORANGE, 0);
            text(sx - bw - 4, y + 44, T(TX_IN_USE), 15, C_BG, true);
        }
        row++;
    }
    // scroll bar
    if (shown > ROWS) {
        int track = ROWS * ROW_H - 8;
        int pos = 0;
        for (int i = 0; i < S.top; i++) if (!gamesAt(i)->deleted) pos++;
        int barH = track * ROWS / shown;
        int barY = LIST_Y + (track - barH) * pos / (shown - ROWS > 0 ? shown - ROWS : 1);
        roundRect(1250, LIST_Y, 6, track, 3, C_PANEL2, 0);
        roundRect(1250, barY, 6, barH, 3, C_MUTED, 0);
    }
}

int uiTouchRow(int x, int y) {
    if (x < 40 || x >= 1240) return -1;
    for (int i = 0; i < g_rowHitN; i++)
        if (y >= g_rowHits[i].y && y < g_rowHits[i].y + ROW_H - 8) return g_rowHits[i].idx;
    return -1;
}

static void drawDialogs(void) {
    char buf[256], a[32];
    if (S.busy[0] || S.dlgTitle[0] || S.confirmN) g_hitN = g_rowHitN = 0;   // under a dialog nothing else answers
    if (S.busy[0]) {
        dim();
        card(290, 270, 700, 150, NULL, 0);
        text(330, 336, S.busyTitle[0] ? S.busyTitle : T(S.busyDeleting ? TX_DELETING : TX_SCANNING), 26, C_TEXT, true);
        fit(buf, sizeof buf, S.busy, 16, 620, true);
        text(330, 372, buf, 16, C_MUTED, false);
    } else if (S.dlgTitle[0]) {
        dim();
        card(240, 230, 800, 250, NULL, 0);
        roundRect(240, 230, 800, 6, 3, C_ACC, C_ACC2);
        fit(buf, sizeof buf, S.dlgTitle, 26, 720, false);
        text(280, 294, buf, 26, C_TEXT, true);
        fit(buf, sizeof buf, S.dlgLine1, 18, 720, false);
        text(280, 334, buf, 18, C_TEXT, false);
        fit(buf, sizeof buf, S.dlgLine2, 17, 720, false);
        text(280, 366, buf, 17, S.dlgColor, true);
        int bw = button(280, 420, "A", S.dlgYes);
        button(280 + bw + 16, 420, "B", T(TX_BTN_NO));
    } else if (S.confirmN) {
        dim();
        card(290, 230, 700, 250, NULL, 0);
        roundRect(290, 230, 700, 6, 3, C_ACC, C_ACC2);
        snprintf(buf, sizeof buf, T(TX_CONFIRM_TITLE), S.confirmN);
        text(330, 296, buf, 28, C_TEXT, true);
        human(a, sizeof a, S.confirmBytes);
        snprintf(buf, sizeof buf, T(TX_CONFIRM_FREES), a);
        text(330, 336, buf, 20, C_TEXT, false);
        text(330, 368, T(TX_CONFIRM_SAVES), 18, C_GREEN, true);
        int bw = button(330, 420, "A", T(TX_BTN_YES));
        button(330 + bw + 16, 420, "B", T(TX_BTN_NO));
    }
}

static void draw(void) {
    fillRect(0, 0, W, H, C_BG);
    char buf[64];

    // Header: the mark, the name and the clock
    fillRect(0, 0, W, 86, C_PANEL);
    roundRect(0, 86, W, 4, 0, C_ACC, C_ACC2);
    // the mark: a chip (pins on its four sides) with an N, as NUP Studio's
    for (int k = 0; k < 4; k++) {
        int px = 46 + k * 9, py = 28 + k * 9;
        fillRect(px, 14, 3, 8, C_ACC2); fillRect(px, 64, 3, 8, C_ACC2);    // top and bottom
        fillRect(32, py, 8, 3, C_ACC2); fillRect(82, py, 8, 3, C_ACC2);    // left and right
    }
    fillRect(40, 22, 42, 42, C_ACC2);
    fillRect(42, 24, 38, 38, C_PANEL2);
    fillRect(45, 27, 4, 4, C_ACC2);
    text(52, 54, "N", 24, C_ACC2, true);
    text(104, 44, "NUP Uplink", 28, C_TEXT, true);
    text(106, 70, T(TX_SUBTITLE), 17, C_MUTED, false);
    time_t now = time(NULL);
    struct tm tm;
    localtime_r(&now, &tm);
    snprintf(buf, sizeof buf, "%02d:%02d", tm.tm_hour, tm.tm_min);
    text(W - 40 - textWidth(buf, 26), 50, buf, 26, C_TEXT, true);
    snprintf(buf, sizeof buf, "v%s  ·  %s", APP_VERSION_STR, T(TX_CREDIT));
    text(W - 40 - textWidth(buf, 14), 72, buf, 14, C_MUTED, false);

    g_hitN = 0;
    g_rowHitN = 0;
    drawTabs();
    if (S.tab == UI_TAB_GAMES) {
        // next to the tabs: a note, or the game in a donor's place, or that USB is paused (never over anything)
        uint64_t donor = 0;
        char line[640];
        u32 lc = C_MUTED;
        bool bold = false;
        if (S.gamesNote[0]) { snprintf(line, sizeof line, "%s", S.gamesNote); lc = S.gamesNoteColor; }
        else if (gamesLayeredBusy(&donor)) {
            snprintf(line, sizeof line, T(TX_IN_USE_BANNER), (unsigned long long)donor);
            lc = C_ORANGE;
            bold = true;
        } else snprintf(line, sizeof line, "%s", T(TX_USB_PAUSED));
        char shown[640];
        fit(shown, sizeof shown, line, 15, 800, false);       // (fit needs its own buffer)
        int sw = textWidth(shown, 15) + (bold ? (int)strlen(shown) : 0);   // (bold is a pixel wider a letter)
        text(1240 - sw, 126, shown, 15, lc, bold);
        drawGames();
    } else {
        drawMtp();
    }

    // Buttons, each in its own box (they can be touched too)
    int bx = 40, by = H - BTN_H - 12;
    #define BTN(g, l) do { bx += button(bx, by, (g), (l)) + 10; } while (0)
    if (S.tab == UI_TAB_GAMES) {
        BTN("A", T(TX_BTN_MARK));
        BTN("Y", T(TX_BTN_ALL));
        BTN("X", T(TX_BTN_DELETE));
        if (gamesLayeredBusy(NULL)) BTN("B", T(TX_BTN_FREE));
        BTN("L", T(TX_TAB_MTP));
        BTN("+", T(TX_BTN_EXIT));
    } else {
        BTN("Y", T(TX_BTN_RESTART));
        BTN("X", S.saves ? T(TX_BTN_SD) : T(TX_BTN_SAVES));
        BTN("R", T(TX_TAB_GAMES));
        BTN("+", T(TX_BTN_EXIT));
    }
    #undef BTN
    drawDialogs();
}

//---------------------------------------------------------------------------
// Code rain (Matrix): characters falling behind everything. The screen is drawn into a base frame; the rain goes
// only where that frame shows the plain background, at a distance from every card, text and button.
//---------------------------------------------------------------------------
#define RAIN_STEP  20          // column width and character height (px)
#define RAIN_SIZE  17
#define RAIN_COLS  (W / RAIN_STEP)
#define RAIN_LEN   26
#define RAIN_MX    14          // margin kept around everything (px)
#define RAIN_MY    10
static u32* g_base;            // the screen without the rain
static u8* g_free;             // 1: plain background, far enough from everything
static u8* g_tmp;
static u64 g_rainT;
static u32 g_rainSeed = 0x9E3779B9u;
static u32 g_rainCp[64];
static int g_rainCpN;
typedef struct { bool on; float y, speed; u8 len; u8 ch[RAIN_LEN]; } RainCol;
static RainCol g_rain[RAIN_COLS];

static u32 rnd(void) { g_rainSeed ^= g_rainSeed << 13; g_rainSeed ^= g_rainSeed >> 17; g_rainSeed ^= g_rainSeed << 5; return g_rainSeed; }

static void rainReset(RainCol* c, bool start) {
    c->on = rnd() % 100 < 55;
    c->len = 8 + rnd() % (RAIN_LEN - 8);
    c->y = start ? (float)(rnd() % H) : -(float)(rnd() % (H / 2));
    c->speed = RAIN_STEP * (0.35f + (rnd() % 65) / 100.0f);
    for (int k = 0; k < RAIN_LEN; k++) c->ch[k] = g_rainCpN ? rnd() % g_rainCpN : 0;
}

static void rainInit(void) {
    g_base = malloc(W * H * sizeof(u32));
    g_free = malloc(W * H);
    g_tmp = malloc(W * H);
    if (!g_base || !g_free || !g_tmp) { free(g_base); free(g_free); free(g_tmp); g_base = NULL; g_free = g_tmp = NULL; return; }
    memset(g_free, 0, W * H);
    g_rainSeed ^= (u32)nowNs();
    // half-width katakana and digits: those the font has (the console's has them; the fallback, only the digits)
    for (u32 cp = 0xFF66; cp <= 0xFF9D && g_rainCpN < 54; cp++)
        if (stbtt_FindGlyphIndex(&g_font, (int)cp)) g_rainCp[g_rainCpN++] = cp;
    for (u32 cp = '0'; cp <= '9'; cp++) g_rainCp[g_rainCpN++] = cp;
    for (int i = 0; i < RAIN_COLS; i++) rainReset(&g_rain[i], true);
}

// g_free from the base frame: background pixels with no card, text or button within RAIN_MX x RAIN_MY
static void rainMask(void) {
    if (!g_base) return;
    for (int y = 0; y < H; y++) {                      // rows: is anything within ±MX?
        const u32* row = g_base + y * W;
        u8* out = g_tmp + y * W;
        int busy = 0;
        for (int x = 0; x < RAIN_MX && x < W; x++) busy += row[x] != C_BG;
        for (int x = 0; x < W; x++) {
            if (x + RAIN_MX < W) busy += row[x + RAIN_MX] != C_BG;
            if (x - RAIN_MX - 1 >= 0) busy -= row[x - RAIN_MX - 1] != C_BG;
            out[x] = busy > 0;
        }
    }
    for (int x = 0; x < W; x++) {                      // columns: and within ±MY?
        int busy = 0;
        for (int y = 0; y < RAIN_MY && y < H; y++) busy += g_tmp[y * W + x];
        for (int y = 0; y < H; y++) {
            if (y + RAIN_MY < H) busy += g_tmp[(y + RAIN_MY) * W + x];
            if (y - RAIN_MY - 1 >= 0) busy -= g_tmp[(y - RAIN_MY - 1) * W + x];
            g_free[y * W + x] = busy == 0;
        }
    }
    memset(g_free + (H - BTN_H - 24) * W, 0, (BTN_H + 24) * W);   // (nor among the buttons at the bottom)
}

static void rainGlyph(u32* fb, u32 stride, u32 cp, int x, int y, u32 color) {
    Glyph* g = glyph(cp, RAIN_SIZE);
    if (!g || !g->bmp) return;
    int ox = x + (RAIN_STEP - g->adv) / 2 + g->xoff, oy = y + RAIN_SIZE + g->yoff;
    for (int j = 0; j < g->h; j++) {
        int py = oy + j;
        if (py < 0 || py >= H) continue;
        for (int i = 0; i < g->w; i++) {
            int px = ox + i;
            if (px < 0 || px >= W || !g_free[py * W + px]) continue;
            u8 a = g->bmp[j * g->w + i];
            if (a) fb[py * stride + px] = blend(fb[py * stride + px], color, a);
        }
    }
}

// the base frame to the screen, with the rain on top of the background
static void present(void) {
    u32 stride;
    u32* fb = (u32*)framebufferBegin(&g_fb, &stride);
    stride /= sizeof(u32);
    for (int y = 0; y < H; y++) memcpy(fb + y * stride, g_base + y * W, W * sizeof(u32));
    if (g_rainCpN) {
        for (int i = 0; i < RAIN_COLS; i++) {
            RainCol* c = &g_rain[i];
            if (!c->on) continue;
            int head = (int)c->y / RAIN_STEP * RAIN_STEP;
            for (int k = 0; k < c->len; k++) {
                int y = head - k * RAIN_STEP;
                if (y < -RAIN_STEP || y >= H) continue;
                float f = k ? 1.0f - (float)k / c->len : 1.0f;
                u32 col = k ? mix(C_BG, C_ACC2, 0.85f * f * f) : C_HEAD;
                rainGlyph(fb, stride, g_rainCp[c->ch[k] % g_rainCpN], i * RAIN_STEP, y, col);
            }
        }
    }
    framebufferEnd(&g_fb);
}

static void rainStep(void) {
    for (int i = 0; i < RAIN_COLS; i++) {
        RainCol* c = &g_rain[i];
        c->y += c->speed;
        if (rnd() % 4 == 0) c->ch[rnd() % RAIN_LEN] = rnd() % g_rainCpN;   // one changes on the way
        if (c->y - c->len * RAIN_STEP > H) rainReset(c, false);
    }
}


void uiRedraw(void) {
    if (!g_fbOk) return;
    checkSd(false);
    if (g_base) {                                     // into the base frame, then to the screen with the rain
        g_px = g_base;
        g_stride = W;
        draw();
        rainMask();
        present();
        g_rainT = nowNs();
    } else {                                          // (no memory for it: straight to the screen, no rain)
        g_px = (u32*)framebufferBegin(&g_fb, &g_stride);
        g_stride /= sizeof(u32);
        draw();
        framebufferEnd(&g_fb);
    }
    S.dirty = false;
    S.lastDraw = nowNs();
}

void uiFrame(void) {
    u64 t = nowNs();
    if (S.dirty ? t - S.lastDraw >= 100000000ull : t - S.lastDraw >= 1000000000ull) {
        uiRedraw();
        return;
    }
    // the rain moves on its own: 12 steps a second, 4 while a file is going (the USB comes first)
    u64 every = S.dir != UI_IDLE ? 250000000ull : 83000000ull;
    if (g_base && t - g_rainT >= every) {
        rainStep();
        present();
        g_rainT = t;
    }
}

//---------------------------------------------------------------------------
// State changes
//---------------------------------------------------------------------------
void uiSetStatus(const char* s, u32 color) { snprintf(S.status, sizeof S.status, "%s", s); S.statusColor = color; S.dirty = true; }
void uiSetConnected(bool on, const char* speed) { S.connected = on; snprintf(S.speed, sizeof S.speed, "%s", speed ? speed : ""); S.dirty = true; }
void uiSetMode(bool saves) { S.saves = saves; S.dirty = true; }

static const char* shownPath(const char* p) { return strncmp(p, "sdmc:", 5) == 0 ? p + 5 : p; }

void uiTransferBegin(UiDir dir, const char* path, u64 size) {
    S.dir = dir;
    snprintf(S.file, sizeof S.file, "%s", shownPath(path));
    S.done = 0; S.total = size; S.mibs = 0; S.t0 = nowNs();
    S.dirty = true;
    uiRedraw();
}

void uiTransferProgress(u64 done, u64 total, double mibs) {
    S.done = done;
    if (total != UINT64_MAX) S.total = total;
    S.mibs = mibs;
    S.dirty = true;
    uiFrame();
}

void uiTransferEnd(bool ok) {
    if (S.dir == UI_RECV) { if (ok) S.filesIn++; S.bytesIn += S.done; }
    else if (S.dir == UI_SEND) { if (ok) S.filesOut++; S.bytesOut += S.done; }
    if (S.dir != UI_IDLE) { S.hadTransfer = true; S.lastOk = ok; }
    S.dir = UI_IDLE;
    S.dirty = true;
    checkSd(true);
}

void uiSetTab(UiTab tab) { S.tab = tab; S.dirty = true; }
void uiGamesCursor(int sel) { S.sel = sel; S.dirty = true; }
void uiGamesBusyTitle(const char* t) { snprintf(S.busyTitle, sizeof S.busyTitle, "%s", t ? t : ""); S.dirty = true; }
void uiGamesBusy(const char* t) {
    S.busyDeleting = t && t[0] == '\x01';                    // "\x01path": deleting; otherwise scanning
    snprintf(S.busy, sizeof S.busy, "%s", t ? (S.busyDeleting ? t + 1 : t) : "");
    S.dirty = true;
}
void uiDialog(const char* title, const char* l1, const char* l2, u32 color, const char* yes) {
    snprintf(S.dlgTitle, sizeof S.dlgTitle, "%s", title ? title : "");
    snprintf(S.dlgLine1, sizeof S.dlgLine1, "%s", l1 ? l1 : "");
    snprintf(S.dlgLine2, sizeof S.dlgLine2, "%s", l2 ? l2 : "");
    snprintf(S.dlgYes, sizeof S.dlgYes, "%s", yes ? yes : "");
    S.dlgColor = color;
    S.dirty = true;
}
void uiGamesConfirm(int n, u64 bytes) { S.confirmN = n; S.confirmBytes = bytes; S.dirty = true; }
void uiGamesNote(const char* t, u32 color) {
    snprintf(S.gamesNote, sizeof S.gamesNote, "%s", t);
    S.gamesNoteColor = color;
    S.sdChecked = 0;                                          // the free space changed
    S.dirty = true;
}

void uiLog(const char* line) {
    char* dst = S.log[S.logCount % LOG_LINES];
    snprintf(dst, LOG_LEN, "%s", line);
    size_t n = strlen(dst);
    while (n && (dst[n - 1] == '\n' || dst[n - 1] == '\r')) dst[--n] = 0;
    if (!n) return;
    S.logCount++;
    S.dirty = true;
}

//---------------------------------------------------------------------------
bool uiInit(void) {
    memset(&S, 0, sizeof S);
    S.statusColor = C_MUTED;
    S.dirty = true;
    textInit();
    // The console's font; DejaVu Sans Bold (in the NRO) if pl cannot give it.
    PlFontData fd;
    if (R_SUCCEEDED(plInitialize(PlServiceType_User))) {
        g_plOn = true;
        if (R_SUCCEEDED(plGetSharedFontByType(&fd, PlSharedFontType_Standard)) && fd.address &&
            stbtt_InitFont(&g_font, fd.address, stbtt_GetFontOffsetForIndex(fd.address, 0)))
            g_fontOk = true;
    }
    if (!g_fontOk && stbtt_InitFont(&g_font, fallback_ttf, stbtt_GetFontOffsetForIndex(fallback_ttf, 0)))
        g_fontOk = true;
    if (R_FAILED(framebufferCreate(&g_fb, nwindowGetDefault(), W, H, PIXEL_FORMAT_RGBA_8888, 2))) return false;
    if (R_FAILED(framebufferMakeLinear(&g_fb))) { framebufferClose(&g_fb); return false; }
    g_fbOk = true;
    rainInit();
    checkSd(true);
    uiRedraw();
    return true;
}

void uiExit(void) {
    free(g_base); free(g_free); free(g_tmp);
    g_base = NULL; g_free = g_tmp = NULL;
    if (g_fbOk) framebufferClose(&g_fb);
    g_fbOk = false;
    for (int i = 0; i < GCACHE; i++) { free(g_cache[i].bmp); g_cache[i].bmp = NULL; g_cache[i].size = 0; }
    if (g_plOn) plExit();
}
