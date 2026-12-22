// SPDX-License-Identifier: MIT
// NUP Uplink: freeing a donor (see layered.h). Written for this tool, after how N Launcher puts a game back.
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <sys/stat.h>
#include <unistd.h>
#include "layered.h"

#define FLOW_STATE "sdmc:/nx2-flow/.layered"
#define NX2_STATE  "sdmc:/nx2/.layered"
#define OLD_STATE  "sdmc:/nx2-relink/.layered"
#define CONTENTS   "sdmc:/kaihen/contents"
#define PATCHES    "sdmc:/kaihen/exefs_patches/nx2-flow"
#define P 1024   // home (< 512) + "/" + a name (< 64): never cut short
// (the compiler can't see those bounds: every path built here is checked to fit by the lengths above)
#pragma GCC diagnostic ignored "-Wformat-truncation"

static void (*g_say)(const char*);
static void say(const char* fmt, const char* a, const char* b) {
    char line[1400];
    snprintf(line, sizeof line, fmt, a, b ? b : "");
    if (g_say) g_say(line);
}

static bool exists(const char* p) { struct stat st; return stat(p, &st) == 0; }
static bool isDir(const char* p) { struct stat st; return stat(p, &st) == 0 && S_ISDIR(st.st_mode); }

// Is `name` one of the entries `dir` lists (a stat can miss what a listing still has)?
static bool listedIn(const char* dir, const char* name) {
    DIR* d = opendir(dir);
    if (!d) return false;
    struct dirent* e;
    bool found = false;
    while (!found && (e = readdir(d))) found = !strcmp(e->d_name, name);
    closedir(d);
    return found;
}

// Removes a tree; only inside kaiHEN's contents/ and exefs_patches/ (what a start put there).
static bool rmTree(const char* path, int depth) {
    if (depth > 24 || (strncasecmp(path, CONTENTS "/", strlen(CONTENTS) + 1) &&
                       strncasecmp(path, PATCHES, strlen(PATCHES))) || strstr(path, "/.."))
        return false;
    struct stat st;
    if (stat(path, &st) != 0) return true;
    if (!S_ISDIR(st.st_mode)) return unlink(path) == 0;
    bool ok = true;
    DIR* d = opendir(path);
    if (d) {
        struct dirent* e;
        char p[P];
        while ((e = readdir(d))) {
            if (!strcmp(e->d_name, ".") || !strcmp(e->d_name, "..")) continue;
            int k = snprintf(p, sizeof p, "%s/%s", path, e->d_name);
            if (k < 0 || k >= (int)sizeof p) { ok = false; continue; }
            ok = rmTree(p, depth + 1) && ok;
        }
        closedir(d);
    }
    return rmdir(path) == 0 && ok;
}

//---------------------------------------------------------------------------
typedef struct {
    char home[512], slot[512], mods[512], patches[512];
    uint64_t folder, donor;
    int kept, saves, romfsDir;
} Flow;

static int readFlow(Flow* s) {     // 1 read, 0 none, -1 unreadable
    memset(s, 0, sizeof *s);
    FILE* f = fopen(FLOW_STATE, "r");
    if (!f) return 0;
    char line[700];
    int got = 0;
    while (fgets(line, sizeof line, f)) {
        line[strcspn(line, "\r\n")] = 0;
        char* v = strchr(line, '\t');
        if (!v) continue;
        *v++ = 0;
        if (!strcmp(line, "home") && strlen(v) < sizeof s->home - 1) { snprintf(s->home, sizeof s->home, "%s", v); got |= 1; }
        else if (!strcmp(line, "folder")) { s->folder = strtoull(v, NULL, 16); got |= 2; }
        else if (!strcmp(line, "kept")) s->kept = atoi(v);
        else if (!strcmp(line, "donor")) s->donor = strtoull(v, NULL, 16);
        else if (!strcmp(line, "saves")) s->saves = atoi(v);
        else if (!strcmp(line, "slot")) snprintf(s->slot, sizeof s->slot, "%s", v);
        else if (!strcmp(line, "mods")) snprintf(s->mods, sizeof s->mods, "%s", v);
        else if (!strcmp(line, "patches")) snprintf(s->patches, sizeof s->patches, "%s", v);
        else if (!strcmp(line, "romfs_dir")) s->romfsDir = atoi(v);
    }
    fclose(f);
    size_t n = strlen(s->home);
    while (n && s->home[n - 1] == '/') s->home[--n] = 0;
    return got == 3 ? 1 : -1;
}

bool layeredRead(LayeredState* st) {
    memset(st, 0, sizeof *st);
    Flow s;
    int r = readFlow(&s);
    if (r == 1) {
        st->present = true;
        snprintf(st->home, sizeof st->home, "%s", s.home);
        st->folder = s.folder;
        st->savesSwapped = s.saves != 0;
    } else if (r < 0) {
        st->present = true;
    }
    if (exists(NX2_STATE) || exists(OLD_STATE)) { st->present = true; st->otherProgram = true; }
    return st->present;
}

// What a start added to the game's code, taken out before the code goes home (as N Launcher does): the sdk it swapped
// in (back to home/ngc-sdk.nso, the game's own sdk.nx2 back as sdk), the main.npdm it made (marked main.npdm.nx2), the
// game's own main.npdm set aside as main.npdm.game.nx2, the main.npdm.srs.<hex> marks, and a module put in a subsdk slot
// whose stub was set aside as <slot>.stub.nx2.
static void startAdditionsOut(const char* exefs, const char* home) {
    char sdk[P], aside[P], kept[P];
    snprintf(sdk, sizeof sdk, "%s/sdk", exefs);
    snprintf(aside, sizeof aside, "%s/sdk.nx2", exefs);
    snprintf(kept, sizeof kept, "%s/ngc-sdk.nso", home);
    if (exists(aside)) {
        if (exists(sdk) && (exists(kept) ? remove(sdk) : rename(sdk, kept))) say("  %s not moved back to %s\n", sdk, kept);
        if (rename(aside, sdk)) say("  %s not put back as %s\n", aside, sdk);
    }
    char made[P], mark[P];
    snprintf(made, sizeof made, "%s/main.npdm", exefs);
    snprintf(mark, sizeof mark, "%s/main.npdm.nx2", exefs);
    if (exists(mark)) {
        if (exists(made) && remove(made)) say("  %s not removed\n", made, NULL);
        else remove(mark);
    }
    snprintf(mark, sizeof mark, "%s/main.npdm.game.nx2", exefs);
    if (exists(mark) && !exists(made) && rename(mark, made)) say("  %s not put back as %s\n", mark, made);
    DIR* d = opendir(exefs);
    if (!d) return;
    char names[16][64];
    int n = 0;
    struct dirent* e;
    while ((e = readdir(d)) && n < 16) {
        size_t len = strlen(e->d_name);
        if (len < 64 && ((len > 9 && !strcmp(e->d_name + len - 9, ".stub.nx2")) || !strncmp(e->d_name, "main.npdm.srs.", 14)))
            snprintf(names[n++], sizeof names[0], "%s", e->d_name);
    }
    closedir(d);
    for (int k = 0; k < n; k++) {
        char from[P], to[P];
        snprintf(from, sizeof from, "%s/%s", exefs, names[k]);
        if (!strncmp(names[k], "main.npdm.srs.", 14)) { remove(from); continue; }
        size_t len = strlen(names[k]);
        snprintf(to, sizeof to, "%s/%.*s", exefs, (int)(len - 9), names[k]);        // the module ("subsdk9")
        if (exists(to) && remove(to)) { say("  %s not removed\n", to, NULL); continue; }
        snprintf(to, sizeof to, "%s/%.*s", exefs, (int)(len - 4), names[k]);        // its stub ("subsdk9.stub")
        if (rename(from, to)) say("  %s not put back as %s\n", from, to);
    }
}

static const char* const k_moved[] = { "exefs", "exefs.nsp", "romfs.bin", "romfs.layer.bin", NULL };

PutBack layeredPutBack(bool discard, void (*report)(const char*), char* why, int whySize) {
    g_say = report;
    why[0] = 0;
    if (exists(NX2_STATE) || exists(OLD_STATE)) {
        snprintf(why, whySize, "nx2-layered");
        return PB_REFUSED;
    }
    Flow s;
    int r = readFlow(&s);
    if (r == 0) return PB_NONE;
    if (r < 0) { snprintf(why, whySize, "%s", FLOW_STATE); return PB_REFUSED; }
    if (s.saves) { snprintf(why, whySize, "saves"); return PB_REFUSED; }
    if (strncasecmp(s.home, "sdmc:/", 6) || strstr(s.home, "/..")) { snprintf(why, whySize, "%s", s.home); return PB_REFUSED; }

    char at[P], from[P], to[P];
    snprintf(at, sizeof at, CONTENTS "/%016llx", (unsigned long long)s.folder);
    // nothing of it in the donor's place (put back already, by hand or by another program): only the record goes
    if (!isDir(at) && !listedIn(CONTENTS, at + strlen(CONTENTS "/"))) {
        say("%s: nothing of it is in the donor's place: only the record goes\n", s.home, NULL);
        remove(FLOW_STATE);
        return PB_DONE;
    }
    // the game's folder has its own copy already (copied again while the game was in the donor's place)
    bool clash = false;
    for (int i = 0; k_moved[i]; i++) {
        snprintf(from, sizeof from, "%s/%s", at, k_moved[i]);
        snprintf(to, sizeof to, "%s/%s", s.home, k_moved[i]);
        if (exists(from) && exists(to)) clash = true;
    }
    if (s.romfsDir) {
        snprintf(from, sizeof from, "%s/romfs", at);
        snprintf(to, sizeof to, "%s/romfs", s.home);
        if (exists(from) && exists(to)) clash = true;
    }
    if (clash && !discard) return PB_CONFLICT;

    snprintf(from, sizeof from, "%s/exefs", at);
    startAdditionsOut(from, s.home);
    bool bad = false;
    for (int i = 0; k_moved[i]; i++) {
        snprintf(from, sizeof from, "%s/%s", at, k_moved[i]);
        snprintf(to, sizeof to, "%s/%s", s.home, k_moved[i]);
        if (!exists(from)) continue;
        if (exists(to)) {                                   // keep the game folder's copy: the donor's one goes
            say("  %s: the game's folder has its own: the donor's copy is removed\n", from, NULL);
            if (!rmTree(from, 0)) { say("  %s not removed\n", from, NULL); bad = true; }
            continue;
        }
        if (rename(from, to)) { say("  %s not moved back to %s\n", from, to); bad = true; }
        else say("  %s -> %s\n", from, to);
    }
    snprintf(from, sizeof from, "%s/romfs.whole", at);      // an empty mark
    snprintf(to, sizeof to, "%s/romfs.whole", s.home);
    if (exists(from)) {
        if (exists(to)) remove(from);
        else if (rename(from, to)) { say("  %s not moved back to %s\n", from, to); bad = true; }
    }
    static const char* const made[] = { "romfs.replace", "nx2.ini", NULL };   // made by the start: only taken out
    for (int i = 0; made[i]; i++) {
        snprintf(from, sizeof from, "%s/%s", at, made[i]);
        if (exists(from) && remove(from)) { say("  %s not removed\n", from, NULL); bad = true; }
    }
    snprintf(from, sizeof from, "%s/romfs", at);
    if (s.romfsDir) {
        snprintf(to, sizeof to, "%s/romfs", s.home);
        if (exists(from)) {
            if (exists(to)) { if (!rmTree(from, 0)) bad = true; }
            else if (rename(from, to)) { say("  %s not moved back to %s\n", from, to); bad = true; }
        }
    } else if (s.mods[0] && exists(from) && !rmTree(from, 0)) {   // a copy of the mods (the set itself never moved)
        say("  the copy of the mods, %s, could not all be deleted\n", from, NULL);
        bad = true;
    }
    if (s.patches[0] && isDir(PATCHES)) rmTree(PATCHES, 0);          // a copy too
    if (listedIn(at, "exefs") || listedIn(at, "romfs.bin") || listedIn(at, "exefs.nsp")) {
        say("  %s still holds the game's code or files\n", at, NULL);
        bad = true;
    }
    if (!bad) {
        rmdir(at);
        if (s.kept) {                                       // the donor's own mods, set aside by the start
            snprintf(from, sizeof from, "%s.kept", at);
            if (exists(from) && rename(from, at)) { say("  the donor's own mods, %s, not put back as %s\n", from, at); bad = true; }
        }
    }
    if (bad) {
        snprintf(why, whySize, "%s", at);
        return PB_FAILED;
    }
    remove(FLOW_STATE);
    say("%s: moved back, the donor is free\n", s.home, NULL);
    return PB_DONE;
}
