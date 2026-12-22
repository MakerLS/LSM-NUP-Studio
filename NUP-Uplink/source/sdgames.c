// SPDX-License-Identifier: MIT
// NUP Uplink: the games on the SD card, by format, and deleting them (see sdgames.h).
#define _GNU_SOURCE
#pragma GCC diagnostic ignored "-Wunused-function"   // (stb_image: only the JPEG decoder is used)
#pragma GCC diagnostic ignored "-Wformat-truncation" // (every path is checked with fits() before use)
#include <ctype.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>
#include "sdgames.h"

#define STBI_ONLY_JPEG
#define STBI_NO_STDIO
#define STBI_NO_LINEAR
#define STBI_NO_HDR
#define STB_IMAGE_STATIC
#define STB_IMAGE_IMPLEMENTATION
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-function"
#include "stb_image.h"
#pragma GCC diagnostic pop

#define NX2_HOME   "sdmc:/nx2-flow"
#define NX2_GAMES  "sdmc:/nx2-flow/games"
#define NL_HOME    "sdmc:/switch/n-launcher"
#define NL_GAMES   "sdmc:/switch/n-launcher/input"
#define MAX_GAMES  256

static Game* g_games;
static int g_count;
// What N Launcher / NX2-Flow left in a donor's place (their state file): the game's folder and the donor
#define FLOW_STATE  "sdmc:/nx2-flow/.layered"
#define NX2_STATE   "sdmc:/nx2/.layered"
#define OLD_STATE   "sdmc:/nx2-relink/.layered"
static bool g_busy;
static char g_busyHome[512];
static uint64_t g_busyDonor;

// out = a/b; false (and an empty out) if it does not fit: a path cut short could name another file.
static bool join(char* out, size_t n, const char* a, const char* b) {
    int k = snprintf(out, n, "%s/%s", a, b);
    if (k < 0 || (size_t)k >= n) { out[0] = 0; return false; }
    return true;
}
static bool fits(const char* s, size_t n) { return strlen(s) < n - 1; }
#define COPY(dst, src) (fits((src), sizeof(dst)) ? (snprintf((dst), sizeof(dst), "%s", (src)), true) : false)

int gamesCount(void) { return g_count; }
Game* gamesAt(int i) { return (i >= 0 && i < g_count) ? &g_games[i] : NULL; }

const char* gamesKindName(GameKind k) {
    switch (k) {
    case GK_NUP_NX2: return "NUP · NX2-Flow";
    case GK_NUP_NL:  return "NUP · N Launcher";
    case GK_DIR_NX2: return "Carpeta NX2-Flow";
    case GK_DIR_NL:  return "Carpeta N Launcher";
    default:         return "?";
    }
}

void gamesClear(void) {
    for (int i = 0; i < g_count; i++) free(g_games[i].icon);
    free(g_games);
    g_games = NULL;
    g_count = 0;
}

static Game* add(GameKind k, const char* path) {
    if (g_count >= MAX_GAMES || !fits(path, GAME_PATH)) return NULL;
    Game* g = &g_games[g_count++];
    memset(g, 0, sizeof(*g));
    g->kind = k;
    snprintf(g->path, sizeof g->path, "%s", path);
    return g;
}

//---------------------------------------------------------------------------
// Files
//---------------------------------------------------------------------------
static bool isDir(const char* p) { struct stat st; return stat(p, &st) == 0 && S_ISDIR(st.st_mode); }
static bool isFile(const char* p) { struct stat st; return stat(p, &st) == 0 && S_ISREG(st.st_mode); }
static uint64_t fileSize(const char* p) { struct stat st; return stat(p, &st) == 0 ? (uint64_t)st.st_size : 0; }


static uint64_t treeSize(const char* path) {
    struct stat st;
    if (stat(path, &st) != 0) return 0;
    if (!S_ISDIR(st.st_mode)) return (uint64_t)st.st_size;
    uint64_t total = 0;
    DIR* d = opendir(path);
    if (!d) return 0;
    struct dirent* e;
    char p[1024];
    while ((e = readdir(d))) {
        if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
        if (join(p, sizeof p, path, e->d_name)) total += treeSize(p);
    }
    closedir(d);
    return total;
}

static uint8_t* readAll(const char* path, size_t max, size_t* outLen) {
    FILE* f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END);
    long n = ftell(f);
    fseek(f, 0, SEEK_SET);
    if (n <= 0 || (size_t)n > max) { fclose(f); return NULL; }
    uint8_t* b = malloc(n);
    if (b && fread(b, 1, n, f) != (size_t)n) { free(b); b = NULL; }
    fclose(f);
    if (b) *outLen = (size_t)n;
    return b;
}

// Only inside the folders this tool manages; never the SD card's root nor the Nintendo folder.
static bool deletable(const char* p) {
    static const char* const roots[] = { NX2_GAMES "/", NL_HOME "/", NULL };
    if (strstr(p, "/..") || strcasestr(p, "sdmc:/Nintendo")) return false;
    for (int i = 0; roots[i]; i++)
        if (!strncasecmp(p, roots[i], strlen(roots[i])) && strlen(p) > strlen(roots[i])) return true;
    return false;
}
static char g_extraRoot[512];   // N Launcher's games folder, if it is somewhere else
static bool deletableExtra(const char* p) {
    size_t n = strlen(g_extraRoot);
    return n > 6 && !strncasecmp(p, g_extraRoot, n) && p[n] == '/' && !strstr(p, "/..") && strlen(p) > n + 1;
}

static bool rmTree(const char* path, void (*report)(const char*)) {
    if (!path[0] || !fits(path, 1024) || (!deletable(path) && !deletableExtra(path))) return false;
    struct stat st;
    if (stat(path, &st) != 0) return true;                 // already gone
    if (report) report(path);
    if (!S_ISDIR(st.st_mode)) return unlink(path) == 0;
    bool ok = true;
    DIR* d = opendir(path);
    if (d) {
        struct dirent* e;
        char p[1024];
        while ((e = readdir(d))) {
            if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
            if (!join(p, sizeof p, path, e->d_name)) { ok = false; continue; }
            ok = rmTree(p, report) && ok;
        }
        closedir(d);
    }
    return rmdir(path) == 0 && ok;
}

//---------------------------------------------------------------------------
// Settings files (key=value) and info.txt
//---------------------------------------------------------------------------
static bool keyValue(const char* path, const char* key, char* out, size_t n) {
    FILE* f = fopen(path, "r");
    if (!f) return false;
    char line[600];
    size_t kl = strlen(key);
    bool found = false;
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, key, kl) && line[kl] == '=') {
            char* v = line + kl + 1;
            v[strcspn(v, "\r\n")] = 0;
            snprintf(out, n, "%s", v);
            found = true;
            break;
        }
    }
    fclose(f);
    return found;
}

static uint64_t hexId(const char* s) {
    uint64_t v = 0;
    int n = 0;
    for (; *s && n < 16; s++, n++) {
        int c = tolower((unsigned char)*s);
        if (c >= '0' && c <= '9') v = v * 16 + (c - '0');
        else if (c >= 'a' && c <= 'f') v = v * 16 + (c - 'a' + 10);
        else return 0;
    }
    return n == 16 ? v : 0;
}

//---------------------------------------------------------------------------
// Icons: a JPEG decoded and scaled to GAME_ICON x GAME_ICON
//---------------------------------------------------------------------------
static uint32_t* iconFromJpeg(const uint8_t* data, size_t len) {
    int w = 0, h = 0, ch = 0;
    stbi_uc* px = stbi_load_from_memory(data, (int)len, &w, &h, &ch, 4);
    if (!px || w <= 0 || h <= 0) { if (px) stbi_image_free(px); return NULL; }
    uint32_t* out = malloc(GAME_ICON * GAME_ICON * 4);
    if (out) {
        for (int y = 0; y < GAME_ICON; y++)
            for (int x = 0; x < GAME_ICON; x++) {
                // box filter over the source pixels that fall in this one
                int x0 = x * w / GAME_ICON, x1 = (x + 1) * w / GAME_ICON;
                int y0 = y * h / GAME_ICON, y1 = (y + 1) * h / GAME_ICON;
                if (x1 <= x0) x1 = x0 + 1;
                if (y1 <= y0) y1 = y0 + 1;
                uint32_t r = 0, g = 0, b = 0, n = 0;
                for (int yy = y0; yy < y1 && yy < h; yy++)
                    for (int xx = x0; xx < x1 && xx < w; xx++) {
                        const stbi_uc* p = px + (yy * w + xx) * 4;
                        r += p[0]; g += p[1]; b += p[2]; n++;
                    }
                if (!n) n = 1;
                out[y * GAME_ICON + x] = 0xFF000000u | ((b / n) << 16) | ((g / n) << 8) | (r / n);
            }
    }
    stbi_image_free(px);
    return out;
}

static uint32_t* iconFromFile(const char* path) {
    size_t n;
    uint8_t* b = readAll(path, 4u << 20, &n);
    if (!b) return NULL;
    uint32_t* ic = iconFromJpeg(b, n);
    free(b);
    return ic;
}

//---------------------------------------------------------------------------
// NUP (format v1): title, title id, icon and the SHA-256 of its compressed files
//---------------------------------------------------------------------------
typedef struct { FILE* f[8]; uint64_t start[8], size[8]; int n; uint64_t total; } Multi;

static bool multiOpen(Multi* m, char parts[][GAME_PATH], int n) {
    memset(m, 0, sizeof *m);
    for (int i = 0; i < n && i < 8; i++) {
        m->f[i] = fopen(parts[i], "rb");
        if (!m->f[i]) return false;
        m->size[i] = fileSize(parts[i]);
        m->start[i] = m->total;
        m->total += m->size[i];
        m->n++;
    }
    return m->n > 0;
}

static void multiClose(Multi* m) { for (int i = 0; i < m->n; i++) if (m->f[i]) fclose(m->f[i]); }

static bool multiRead(Multi* m, uint64_t off, void* dst, size_t len) {
    uint8_t* out = dst;
    while (len) {
        int i = 0;
        while (i < m->n && off >= m->start[i] + m->size[i]) i++;
        if (i >= m->n) return false;
        uint64_t in = off - m->start[i];
        size_t take = (size_t)((m->size[i] - in) < len ? (m->size[i] - in) : len);
        if (fseeko(m->f[i], (off_t)in, SEEK_SET) || fread(out, 1, take, m->f[i]) != take) return false;
        out += take; off += take; len -= take;
    }
    return true;
}

static uint16_t rd16(const uint8_t* p) { return p[0] | (p[1] << 8); }
static uint32_t rd32(const uint8_t* p) { return p[0] | (p[1] << 8) | (p[2] << 16) | ((uint32_t)p[3] << 24); }
static uint64_t rd64(const uint8_t* p) { return rd32(p) | ((uint64_t)rd32(p + 4) << 32); }

static void readNupMeta(Game* g, const uint8_t* m, uint32_t len) {
    uint32_t pos = 0;
    while (pos + 8 <= len) {
        uint16_t t = rd16(m + pos);
        uint32_t sz = rd32(m + pos + 4);
        pos += 8;
        if (sz > len - pos) break;
        const uint8_t* p = m + pos;
        if (t == 0x0005 && sz)                          // title (in place of the file's name)
            snprintf(g->title, sizeof g->title, "%.*s", (int)(sz < sizeof g->title - 1 ? sz : sizeof g->title - 1), p);
        else if (t == 0x0003 && sz && !g->icon)         // icon (JPEG)
            g->icon = iconFromJpeg(p, sz);
        pos += sz;
    }
}

static void readNup(Game* g) {
    Multi m;
    for (int i = 0; i < g->nparts; i++) g->size += fileSize(g->parts[i]);
    if (!multiOpen(&m, g->parts, g->nparts)) { multiClose(&m); return; }
    uint8_t sb[0x80];
    if (!multiRead(&m, 0, sb, sizeof sb) || memcmp(sb, "NUP\x01", 4)) { multiClose(&m); return; }
    uint64_t tocOff = rd64(sb + 8), tocSize = rd64(sb + 16);
    if (tocSize < 0x30 || tocSize > (64u << 20) || tocOff + tocSize > m.total) { multiClose(&m); return; }
    uint8_t* toc = malloc((size_t)tocSize);
    if (!toc || !multiRead(&m, tocOff, toc, (size_t)tocSize) || memcmp(toc, "TOC\x01", 4)) {
        free(toc); multiClose(&m); return;
    }
    uint32_t npkg = rd32(toc + 4);
    uint64_t ndirs = rd64(toc + 8), nfiles = rd64(toc + 16);
    uint64_t pkgs = 0x30, files = pkgs + (uint64_t)npkg * 0x40 + ndirs * 0x18;
    if (npkg && pkgs + (uint64_t)npkg * 0x40 <= tocSize) {
        int pick = 0;                                     // the base package, or the first
        for (uint32_t i = 0; i < npkg; i++) if (toc[pkgs + i * 0x40 + 24] == 0) { pick = (int)i; break; }
        const uint8_t* p = toc + pkgs + pick * 0x40;
        g->tid = rd64(p);
        uint64_t mo = rd64(p + 32);
        uint32_t ms = rd32(p + 40);
        if (mo && ms && ms < (8u << 20) && mo + ms <= m.total) {
            uint8_t* meta = malloc(ms);
            if (meta && multiRead(&m, mo, meta, ms)) readNupMeta(g, meta, ms);
            free(meta);
        }
    }
    if (files + nfiles * 0x50 <= tocSize) {
        for (uint64_t i = 0; i < nfiles && g->nsha < GAME_MAX_SHA; i++) {
            const uint8_t* f = toc + files + i * 0x50;
            uint64_t size = rd64(f + 8);
            if (f[64] != 0 && size > (64u << 20))       // compressed and large: N Launcher caches it on the card
                memcpy(g->sha[g->nsha++], f + 32, 32);
        }
    }
    free(toc);
    multiClose(&m);
}

// "Game.nup" / "Game.nup.001…" / "Game.nup.part1…" / "Game.nu0…": the stem and the part number, or -1.
static int nupPart(const char* name, char* stem, size_t n) {
    size_t len = strlen(name);
    const char* dot = NULL;
    for (const char* p = name; (p = strcasestr(p, ".nup")); p++) dot = p;
    if (dot && !dot[4]) { snprintf(stem, n, "%.*s", (int)(dot - name), name); return 0; }
    if (dot && dot[4] == '.') {
        const char* s = dot + 5;
        if (!strncasecmp(s, "part", 4)) s += 4;
        if (*s && strspn(s, "0123456789") == strlen(s)) { snprintf(stem, n, "%.*s", (int)(dot - name), name); return atoi(s); }
        if (strlen(s) == 2 && isalpha((unsigned char)s[0]) && isalpha((unsigned char)s[1])) {
            snprintf(stem, n, "%.*s", (int)(dot - name), name);
            return (tolower((unsigned char)s[0]) - 'a') * 26 + tolower((unsigned char)s[1]) - 'a';
        }
    }
    if (len > 4 && !strncasecmp(name + len - 4, ".nu", 3) && isdigit((unsigned char)name[len - 1])) {
        snprintf(stem, n, "%.*s", (int)(len - 4), name);
        return name[len - 1] - '0';
    }
    return -1;
}

static void scanNups(const char* dir, GameKind kind) {
    DIR* d = opendir(dir);
    if (!d) return;
    typedef struct { char stem[256]; char name[256]; int idx; } Part;
    Part* parts = calloc(1024, sizeof(Part));
    int np = 0;
    struct dirent* e;
    char p[1024];
    while ((e = readdir(d)) && parts) {
        if (e->d_name[0] == '.' || !join(p, sizeof p, dir, e->d_name)) continue;
        char stem[256];
        size_t len = strlen(e->d_name);
        if (isDir(p)) {
            if (len > 4 && !strcasecmp(e->d_name + len - 4, ".nup")) {     // a .nup folder of 00, 01, …
                Game* g = add(kind, p);
                if (!g) continue;
                for (int i = 0; i < 8; i++) {
                    char q[1024], nn[4];
                    snprintf(nn, sizeof nn, "%02d", i);
                    if (!join(q, sizeof q, p, nn) || !isFile(q) || !COPY(g->parts[g->nparts], q)) break;
                    g->nparts++;
                }
                if (!g->nparts) { g_count--; continue; }
                snprintf(g->title, sizeof g->title, "%.*s", (int)(len - 4), e->d_name);
                readNup(g);
                g->size = treeSize(p);
            }
            continue;
        }
        int idx = nupPart(e->d_name, stem, sizeof stem);
        if (idx >= 0 && np < 1024) {
            snprintf(parts[np].stem, 256, "%s", stem);
            snprintf(parts[np].name, 256, "%s", e->d_name);
            parts[np].idx = idx;
            np++;
        }
    }
    closedir(d);
    // group the parts by stem, in order
    for (int i = 0; i < np; i++) {
        if (!parts[i].name[0]) continue;
        Part grp[8];
        int ng = 0;
        for (int j = i; j < np && ng < 8; j++)
            if (parts[j].name[0] && !strcasecmp(parts[j].stem, parts[i].stem)) { grp[ng++] = parts[j]; parts[j].name[0] = 0; }
        for (int a = 0; a < ng; a++)
            for (int b = a + 1; b < ng; b++)
                if (grp[b].idx < grp[a].idx) { Part t = grp[a]; grp[a] = grp[b]; grp[b] = t; }
        if (!join(p, sizeof p, dir, grp[0].name)) continue;
        Game* g = add(kind, p);
        if (!g) continue;
        bool whole = true;
        for (int k = 0; k < ng; k++) {
            if (!join(g->parts[g->nparts], GAME_PATH, dir, grp[k].name)) { whole = false; break; }
            g->nparts++;
        }
        if (!whole) { g_count--; continue; }
        snprintf(g->title, sizeof g->title, "%s", grp[0].stem);
        readNup(g);
    }
    free(parts);
}

//---------------------------------------------------------------------------
// Folders
//---------------------------------------------------------------------------
static void titleFromInfo(Game* g, const char* info) {
    char v[300];
    if (keyValue(info, "title_id", v, sizeof v)) g->tid = hexId(v);
    if (keyValue(info, "title", v, sizeof v) && v[0]) snprintf(g->title, sizeof g->title, "%s", v);
}

static void scanNx2Folders(void) {
    DIR* d = opendir(NX2_GAMES);
    if (!d) return;
    struct dirent* e;
    char p[1024], q[1100];
    while ((e = readdir(d))) {
        if (e->d_name[0] == '.' || !join(p, sizeof p, NX2_GAMES, e->d_name)) continue;
        size_t len = strlen(e->d_name);
        if (!isDir(p) || (len > 4 && !strcasecmp(e->d_name + len - 4, ".nup"))) continue;
        // (info.txt is enough: while the game is in a donor's place its exefs/ and romfs.bin are not here)
        if (!join(q, sizeof q, p, "info.txt") || !isFile(q)) continue;
        Game* g = add(GK_DIR_NX2, p);
        if (!g) continue;
        snprintf(g->title, sizeof g->title, "%s", e->d_name);
        titleFromInfo(g, q);
        join(q, sizeof q, p, "icon.jpg");
        g->icon = iconFromFile(q);
        g->size = treeSize(p);
    }
    closedir(d);
}

// Title id of an NSP/NSZ (its ticket's name), or from "[0100…]" in the file's name; the application it belongs to.
static uint64_t containerApp(const char* path, const char* name) {
    uint64_t tid = 0;
    FILE* f = fopen(path, "rb");
    if (f) {
        uint8_t h[16];
        if (fread(h, 1, 16, f) == 16 && !memcmp(h, "PFS0", 4)) {
            uint32_t n = rd32(h + 4), strSize = rd32(h + 8);
            if (n && n < 1000 && strSize < 0x10000) {
                size_t len = n * 24 + strSize;
                uint8_t* b = malloc(len);
                if (b && fread(b, 1, len, f) == len) {
                    for (uint32_t i = 0; i < n && !tid; i++) {
                        uint32_t no = rd32(b + i * 24 + 16);
                        if (no >= strSize) continue;
                        const char* s = (const char*)b + n * 24 + no;
                        size_t sl = strnlen(s, strSize - no);
                        if (sl == 36 && !strncasecmp(s + 32, ".tik", 4)) tid = hexId(s);
                    }
                }
                free(b);
            }
        }
        fclose(f);
    }
    if (!tid) {
        const char* b = strchr(name, '[');
        while (b && !tid) { tid = hexId(b + 1); if (b[17] != ']') tid = 0; b = strchr(b + 1, '['); }
    }
    if (!tid) return 0;
    if ((tid & 0xFFF) == 0x800) return tid & ~0xFFFull;                  // update
    if ((tid & 0xFFF) || (tid & 0x1000)) return (tid & ~0xFFFull) - 0x1000;   // DLC
    return tid;
}

static bool hasExt(const char* n, const char* ext) {
    size_t a = strlen(n), b = strlen(ext);
    return a > b && !strcasecmp(n + a - b, ext);
}

static void scanNlFolders(const char* nlGames) {
    DIR* d = opendir(NL_HOME);
    if (!d) return;
    struct dirent* e;
    char p[1024], q[1100];
    while ((e = readdir(d))) {
        uint64_t tid = hexId(e->d_name);
        if (strlen(e->d_name) != 16 || !tid) continue;
        if (!join(p, sizeof p, NL_HOME, e->d_name) || !join(q, sizeof q, p, "game/info.txt") || !isFile(q))
            continue;                                // (no exefs/ check: see scanNx2Folders)
        Game* g = add(GK_DIR_NL, p);
        if (!g) continue;
        g->tid = tid;
        snprintf(g->title, sizeof g->title, "%016llx", (unsigned long long)tid);
        titleFromInfo(g, q);
        char ic[1100];
        snprintf(ic, sizeof ic, "%s/cache/%s.jpg", NL_HOME, e->d_name);
        g->icon = iconFromFile(ic);
        if (!g->icon) { join(ic, sizeof ic, p, "game/icon.jpg"); g->icon = iconFromFile(ic); }
        join(q, sizeof q, p, "game");
        g->size = treeSize(q);
        join(q, sizeof q, p, "aoc");
        g->size += treeSize(q);
    }
    closedir(d);
    // that game's NSP/NSZ/XCI/XCZ in N Launcher's games folder go with its folder
    DIR* gd = opendir(nlGames);
    if (!gd) return;
    while ((e = readdir(gd))) {
        if (e->d_name[0] == '.') continue;
        if (!hasExt(e->d_name, ".nsp") && !hasExt(e->d_name, ".nsz") && !hasExt(e->d_name, ".xci") &&
            !hasExt(e->d_name, ".xcz"))
            continue;
        if (!join(p, sizeof p, nlGames, e->d_name)) continue;
        char first[1100];
        snprintf(first, sizeof first, "%s", p);
        if (isDir(p)) join(first, sizeof first, p, "00");            // split into a folder of 00, 01, …
        uint64_t app = containerApp(first, e->d_name);
        if (!app) continue;
        for (int i = 0; i < g_count; i++) {
            Game* g = &g_games[i];
            if (g->kind == GK_DIR_NL && g->tid == app && g->nextra < GAME_MAX_EXTRA && COPY(g->extra[g->nextra], p)) {
                g->nextra++;
                g->size += treeSize(p);
                break;
            }
        }
    }
    closedir(gd);
}

//---------------------------------------------------------------------------
// A game in a donor's place
//---------------------------------------------------------------------------
static void readLayeredState(void) {
    g_busy = false;
    g_busyHome[0] = 0;
    g_busyDonor = 0;
    if (isFile(FLOW_STATE)) {
        g_busy = true;
        FILE* f = fopen(FLOW_STATE, "r");
        char line[600];
        while (f && fgets(line, sizeof line, f)) {
            line[strcspn(line, "\r\n")] = 0;
            char* v = strchr(line, '\t');
            if (!v) continue;
            *v++ = 0;
            if (!strcmp(line, "home") && fits(v, sizeof g_busyHome)) snprintf(g_busyHome, sizeof g_busyHome, "%s", v);
            else if (!strcmp(line, "folder")) g_busyDonor = strtoull(v, NULL, 16);
        }
        if (f) fclose(f);
    }
    if (isFile(NX2_STATE) || isFile(OLD_STATE)) { g_busy = true; g_busyHome[0] = 0; }   // (nx2-layered: which, unknown)
    if (!g_busy) return;
    size_t hl = strlen(g_busyHome);
    while (hl && g_busyHome[hl - 1] == '/') g_busyHome[--hl] = 0;
    for (int i = 0; i < g_count; i++) {
        Game* g = &g_games[i];
        if (g->kind != GK_DIR_NL && g->kind != GK_DIR_NX2) continue;
        if (!hl) { g->inPlace = true; continue; }                      // cannot tell which: every folder
        char home[1100];
        if (g->kind == GK_DIR_NL) join(home, sizeof home, g->path, "game");
        else snprintf(home, sizeof home, "%s", g->path);
        if (!strcasecmp(home, g_busyHome)) g->inPlace = true;
    }
}

bool gamesLayeredBusy(uint64_t* donor) {
    if (donor) *donor = g_busyDonor;
    return g_busy;
}

//---------------------------------------------------------------------------
int gamesScan(void) {
    gamesClear();
    g_games = calloc(MAX_GAMES, sizeof(Game));
    if (!g_games) return 0;
    // N Launcher's games folder: the one chosen in its menu (games=/…), else its default
    char v[400], nlGames[512];
    snprintf(nlGames, sizeof nlGames, "%s", NL_GAMES);
    if (keyValue(NL_HOME "/menu.cfg", "games", v, sizeof v) && v[0] == '/' && strlen(v) < sizeof nlGames - 8)
        snprintf(nlGames, sizeof nlGames, "sdmc:%s", v);
    size_t n = strlen(nlGames);
    while (n > 6 && nlGames[n - 1] == '/') nlGames[--n] = 0;
    g_extraRoot[0] = 0;
    if (strncasecmp(nlGames, NX2_GAMES, strlen(NX2_GAMES)) && strncasecmp(nlGames, NL_HOME, strlen(NL_HOME)))
        snprintf(g_extraRoot, sizeof g_extraRoot, "%s", nlGames);
    scanNups(NX2_GAMES, GK_NUP_NX2);
    if (strcasecmp(nlGames, NX2_GAMES)) scanNups(nlGames, GK_NUP_NL);   // (the same folder: shown once, as nx2-flow's)
    scanNx2Folders();
    scanNlFolders(nlGames);
    readLayeredState();
    // by name, then by format
    for (int a = 0; a < g_count; a++)
        for (int b = a + 1; b < g_count; b++) {
            int c = strcasecmp(g_games[a].title, g_games[b].title);
            if (c > 0 || (c == 0 && g_games[b].kind < g_games[a].kind)) { Game t = g_games[a]; g_games[a] = g_games[b]; g_games[b] = t; }
        }
    return g_count;
}

//---------------------------------------------------------------------------
// Deleting
//---------------------------------------------------------------------------
static bool othersOf(int self, uint64_t tid, int kindMask) {
    for (int i = 0; i < g_count; i++)
        if (i != self && !g_games[i].deleted && g_games[i].tid == tid && (kindMask & (1 << g_games[i].kind)))
            return true;
    return false;
}

static bool shaUsedElsewhere(int self, const uint8_t* sha) {
    for (int i = 0; i < g_count; i++) {
        if (i == self || g_games[i].deleted) continue;
        for (int k = 0; k < g_games[i].nsha; k++) if (!memcmp(g_games[i].sha[k], sha, 32)) return true;
    }
    return false;
}

static bool rmFile(const char* p, void (*report)(const char*)) {
    if (!isFile(p)) return true;
    return rmTree(p, report);
}

bool gamesDelete(int i, void (*report)(const char*)) {
    Game* g = gamesAt(i);
    if (!g || g->deleted) return true;
    if (g->inPlace) return false;                    // its files are in a donor's place: N Launcher must put them back
    bool ok = true;
    char p[1100];
    switch (g->kind) {
    case GK_NUP_NX2:
    case GK_NUP_NL:
        if (isDir(g->path)) ok = rmTree(g->path, report);
        else for (int k = 0; k < g->nparts; k++) ok = rmTree(g->parts[k], report) && ok;
        for (int k = 0; k < g->nsha; k++) {          // N Launcher's cache of its decompressed files
            if (shaUsedElsewhere(i, g->sha[k])) continue;
            char hex[65];
            for (int b = 0; b < 32; b++) sprintf(hex + b * 2, "%02x", g->sha[k][b]);
            snprintf(p, sizeof p, "%s/content/%s", NL_HOME, hex);
            ok = rmTree(p, report) && ok;
            snprintf(p, sizeof p, "%s/content/%s.partial", NL_HOME, hex);
            ok = rmTree(p, report) && ok;
        }
        break;
    case GK_DIR_NX2:
        ok = rmTree(g->path, report);
        break;
    case GK_DIR_NL:
        join(p, sizeof p, g->path, "game");
        ok = rmTree(p, report);
        join(p, sizeof p, g->path, "aoc");
        ok = rmTree(p, report) && ok;
        for (int k = 0; k < g->nextra; k++) ok = rmTree(g->extra[k], report) && ok;
        break;
    default:
        return false;
    }
    g->deleted = true;
    if (!g->tid) return ok;
    char tid[17], TID[17];
    snprintf(tid, sizeof tid, "%016llx", (unsigned long long)g->tid);
    snprintf(TID, sizeof TID, "%016llX", (unsigned long long)g->tid);
    // nx2-flow's covers, when no copy of the game is left for NX2-Flow
    if (!othersOf(i, g->tid, (1 << GK_NUP_NX2) | (1 << GK_DIR_NX2))) {
        snprintf(p, sizeof p, "%s/covers/%s.jpg", NX2_HOME, TID);
        if (isFile(p) && report) report(p);
        if (isFile(p)) ok = (unlink(p) == 0) && ok;
        snprintf(p, sizeof p, "%s/covers/full/%s.jpg", NX2_HOME, TID);
        if (isFile(p) && report) report(p);
        if (isFile(p)) ok = (unlink(p) == 0) && ok;
    }
    // N Launcher's icon and settings, when no copy of the game is left at all; its saves stay
    if (!othersOf(i, g->tid, 0xF)) {
        snprintf(p, sizeof p, "%s/cache/%s.jpg", NL_HOME, tid);
        ok = rmFile(p, report) && ok;
        static const char* const own[] = { "game.cfg", "game.cfg.profile-backup", "told", "debug", "mods", "logs", NULL };
        for (int k = 0; own[k]; k++) {
            snprintf(p, sizeof p, "%s/%s/%s", NL_HOME, tid, own[k]);
            ok = rmTree(p, report) && ok;
        }
        snprintf(p, sizeof p, "%s/%s", NL_HOME, tid);
        rmdir(p);                                    // only if nothing (no saves) is left in it
    }
    return ok;
}
