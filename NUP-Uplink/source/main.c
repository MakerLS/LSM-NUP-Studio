// SPDX-License-Identifier: MIT
// NUP Uplink: the Switch 2's SD card (or its game saves) over USB as an MTP device,
// for NUP Studio to copy games to it. Based on ounce-mtp by asuasu (MIT): its USB
// and MTP code is kept as it is; the screen is NUP Studio's own (ui.c).
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <switch.h>
#include "log.h"
#include "mtp.h"
#include "saves.h"
#include "sdgames.h"
#include "layered.h"
#include "text.h"
#include "ui.h"
#include "usb.h"

static PadState g_pad;
static bool g_restartRequested;
static bool g_savesMode;   // showing the games' saves instead of the SD card
static bool g_askSaves;    // the warning before showing them is on the screen

// Runs while a transfer waits for the client: Y cancels the transfer and restarts USB,
// so the client sees a disconnect instead of a hung transfer.
static bool waitHook(void) {
    padUpdate(&g_pad);
    uiFrame();
    if (padGetButtonsDown(&g_pad) & HidNpadButton_Y) g_restartRequested = true;
    return g_restartRequested;
}

static void waiting(void) { uiSetStatus(T(TX_WAITING), C_GOLD); uiSetConnected(false, NULL); }

// X: show the games' saves, or the SD card again. True if the mode changed (USB must
// then restart, so the client reads the new storage).
static bool toggleSaves(void) {
    bool on = !g_savesMode;
    if (on) {
        logPrintf("%s\n", T(TX_READING_SAVES));
        uiRedraw();
        int n = savesScan();
        if (n <= 0) {
            logPrintf("%s\n", n < 0 ? T(TX_SAVES_FAILED) : T(TX_NO_SAVES));
            savesClear();
            return false;
        }
        logPrintf("saves: %d games, %d saves\n", savesGameCount(), n);
    } else {
        savesClear();
    }
    g_savesMode = on;
    mtpSetSavesMode(on);
    uiSetMode(on);
    logPrintf(on ? "showing game saves\n" : "showing the SD card\n");
    return true;
}

//---------------------------------------------------------------------------
// The second section: the games on the SD card
//---------------------------------------------------------------------------
static UiTab g_tab = UI_TAB_MTP;
static int g_sel;
static u64 g_lastMove, g_heldSince;

static int nextVisible(int from, int step) {
    int n = gamesCount();
    for (int i = from; i >= 0 && i < n; i += step) if (!gamesAt(i)->deleted) return i;
    return -1;
}

static void scanGames(void) {
    uiGamesBusy(T(TX_SCANNING));
    uiRedraw();
    int n = gamesScan();
    logPrintf("games on the SD: %d\n", n);
    uint64_t donor = 0;
    if (gamesLayeredBusy(&donor)) logPrintf("a game is in the donor %016llX's place\n", (unsigned long long)donor);
    uiGamesBusy("");
    g_sel = nextVisible(0, 1);
    if (g_sel < 0) g_sel = 0;
    uiGamesCursor(g_sel);
}

static void reportDelete(const char* path) {
    char b[300];
    snprintf(b, sizeof b, "\x01%s", strncmp(path, "sdmc:", 5) == 0 ? path + 5 : path);
    uiGamesBusy(b);
    uiFrame();
}

static void human(char* out, size_t n, u64 b) {
    if (b >= (1ull << 30)) snprintf(out, n, "%.2f GiB", b / 1073741824.0);
    else snprintf(out, n, "%.1f MiB", b / 1048576.0);
}

static void deleteMarked(void) {
    int n = gamesCount(), done = 0;
    u64 freed = 0;
    bool ok = true;
    for (int i = 0; i < n; i++) {
        Game* g = gamesAt(i);
        if (g->deleted || !g->marked || g->inPlace) continue;
        logPrintf("DELETE %s: %s\n", g->title, strncmp(g->path, "sdmc:", 5) == 0 ? g->path + 5 : g->path);
        u64 size = g->size;
        if (gamesDelete(i, reportDelete)) { done++; freed += size; }
        else { ok = false; logPrintf("  could not delete everything\n"); }
    }
    uiGamesBusy("");
    char a[32], note[160];
    human(a, sizeof a, freed);
    snprintf(note, sizeof note, T(TX_DELETED), done, a);
    uiGamesNote(ok ? note : T(TX_DELETE_ERRORS), ok ? C_GREEN : C_RED2);
    if (g_sel >= n || gamesAt(g_sel)->deleted) {
        int k = nextVisible(g_sel, 1);
        if (k < 0) k = nextVisible(g_sel < n ? g_sel : n - 1, -1);
        g_sel = k < 0 ? 0 : k;
    }
    uiGamesCursor(g_sel);
}

// Freeing a donor: the game N Launcher left in its place goes back to its folder (layered.h).
static void reportFree(const char* line) {
    logPrintf("%s", line);
    char b[300];
    snprintf(b, sizeof b, "\x01%s", line);
    size_t n = strlen(b);
    while (n && (b[n - 1] == '\n')) b[--n] = 0;
    uiGamesBusy(b);
    uiFrame();
}

static int freeDonor(bool discard) {   // the result (PutBack)
    char why[700];
    logPrintf("freeing the donor%s\n", discard ? " (keeping the game folder's copy)" : "");
    uiGamesBusyTitle(T(TX_FREEING));
    uiGamesBusy("\x01");
    uiRedraw();
    PutBack r = layeredPutBack(discard, reportFree, why, sizeof why);
    uiGamesBusy("");
    uiGamesBusyTitle("");
    switch (r) {
    case PB_DONE:     logPrintf("donor freed\n"); break;
    case PB_CONFLICT: logPrintf("the game's folder has its own copy\n"); break;
    case PB_REFUSED:  logPrintf("not done here: %s\n", why); break;
    case PB_FAILED:   logPrintf("not all put back: %s\n", why); break;
    default: break;
    }
    if (r == PB_DONE || r == PB_NONE) { scanGames(); uiGamesNote(T(TX_FREED), C_GREEN); }
    else if (r == PB_REFUSED)
        uiGamesNote(!strcmp(why, "saves") ? T(TX_FREE_SAVES) : !strcmp(why, "nx2-layered") ? T(TX_FREE_OTHER) : T(TX_FREE_STATE), C_RED2);
    else if (r == PB_FAILED) { scanGames(); uiGamesNote(T(TX_FREE_FAILED), C_RED2); }
    return r;
}

// Touch: a tap stands for the button it lands on (or picks the game row it lands on); dragging over the list
// moves through it, a row per row height.
#define TOUCH_SLOP 24          // a finger that moves less than this is a tap
#define TOUCH_ROW  78          // (the list's row height)
static bool g_touching, g_touchMoved;
static int g_touchX0, g_touchY0, g_touchX, g_touchY, g_touchDragY;
static int g_touchRow = -1, g_touchScroll;

static u64 touchInput(void) {
    HidTouchScreenState st = {0};
    u64 tap = 0;
    g_touchRow = -1;
    g_touchScroll = 0;
    bool now = hidGetTouchScreenStates(&st, 1) && st.count > 0;
    if (now) {
        int x = (int)st.touches[0].x, y = (int)st.touches[0].y;
        if (!g_touching) { g_touchX0 = x; g_touchY0 = y; g_touchDragY = y; g_touchMoved = false; }
        if (abs(x - g_touchX0) > TOUCH_SLOP || abs(y - g_touchY0) > TOUCH_SLOP) g_touchMoved = true;
        if (g_touchMoved && g_tab == UI_TAB_GAMES) {        // dragging up goes down the list, like a phone
            while (g_touchDragY - y >= TOUCH_ROW) { g_touchScroll++; g_touchDragY -= TOUCH_ROW; }
            while (y - g_touchDragY >= TOUCH_ROW) { g_touchScroll--; g_touchDragY += TOUCH_ROW; }
        }
        g_touchX = x; g_touchY = y;
    } else if (g_touching && !g_touchMoved) {               // lifted without moving: a tap
        tap = uiTouchButton(g_touchX, g_touchY);
        if (!tap && g_tab == UI_TAB_GAMES) g_touchRow = uiTouchRow(g_touchX, g_touchY);
    }
    g_touching = now;
    return tap;
}

// Returns true when the app must exit.
static bool gamesInput(u64 down, u64 held) {
    static bool confirming;
    static int asking;                 // 1: free the donor?  2: keep the game folder's copy?
    int n = gamesCount();
    if (asking) {
        if (down & HidNpadButton_A) {
            int which = asking;
            asking = 0;
            uiDialog("", "", "", 0, "");
            if (freeDonor(which == 2) == PB_CONFLICT) {
                asking = 2;
                uiDialog(T(TX_CLASH_TITLE), T(TX_CLASH_LINE), T(TX_CLASH_LINE2), C_MUTED, T(TX_CLASH_YES));
            }
        } else if (down & (HidNpadButton_B | HidNpadButton_Plus)) { asking = 0; uiDialog("", "", "", 0, ""); }
        return false;
    }
    if (confirming) {
        if (down & HidNpadButton_A) { confirming = false; uiGamesConfirm(0, 0); deleteMarked(); }
        else if (down & (HidNpadButton_B | HidNpadButton_Plus)) { confirming = false; uiGamesConfirm(0, 0); }
        return false;
    }
    if (down & HidNpadButton_Plus) return true;
    uint64_t donor = 0;
    if ((down & HidNpadButton_B) && gamesLayeredBusy(&donor)) {
        char title[160];
        snprintf(title, sizeof title, T(TX_FREE_TITLE), (unsigned long long)donor);
        asking = 1;
        uiDialog(title, T(TX_FREE_LINE), T(TX_CONFIRM_SAVES), C_GREEN, T(TX_FREE_YES));
        return false;
    }
    // up / down, repeating while held
    u64 now = armTicksToNs(armGetSystemTick());
    int step = 0;
    u64 dirs = HidNpadButton_AnyUp | HidNpadButton_AnyDown;
    if (down & dirs) { g_heldSince = now; g_lastMove = now; step = (down & HidNpadButton_AnyUp) ? -1 : 1; }
    else if ((held & dirs) && now - g_heldSince > 350000000ull && now - g_lastMove > 70000000ull) {
        g_lastMove = now; step = (held & HidNpadButton_AnyUp) ? -1 : 1;
    }
    if (g_touchScroll) step = g_touchScroll;
    while (step) {                                          // (a drag can move several rows at once)
        int dir = step > 0 ? 1 : -1;
        int k = nextVisible(g_sel + dir, dir);
        if (k < 0) break;
        g_sel = k;
        uiGamesCursor(g_sel);
        step -= dir;
    }
    if (g_touchRow >= 0 && !gamesAt(g_touchRow)->deleted) {   // a game touched: picked and marked (as A)
        g_sel = g_touchRow;
        uiGamesCursor(g_sel);
        down |= HidNpadButton_A;
    }
    Game* cur = gamesAt(g_sel);
    if ((down & HidNpadButton_A) && cur && !cur->deleted) {
        if (cur->inPlace) uiGamesNote(T(TX_IN_USE_NOTE), C_RED2);   // in a donor's place: cannot be deleted now
        else { cur->marked = !cur->marked; uiGamesCursor(g_sel); }
    }
    if (down & HidNpadButton_Y) {
        bool any = false;
        for (int i = 0; i < n; i++) if (!gamesAt(i)->deleted && !gamesAt(i)->inPlace && !gamesAt(i)->marked) any = true;
        for (int i = 0; i < n; i++) if (!gamesAt(i)->deleted && !gamesAt(i)->inPlace) gamesAt(i)->marked = any;
        uiGamesCursor(g_sel);
    }
    if (down & HidNpadButton_X) {
        int m = 0;
        u64 bytes = 0;
        for (int i = 0; i < n; i++) if (!gamesAt(i)->deleted && gamesAt(i)->marked) { m++; bytes += gamesAt(i)->size; }
        if (m) { confirming = true; uiGamesConfirm(m, bytes); }
    }
    return false;
}

static const char* speedName(void) {
    const char* s = usbMtpSpeedName();
    return s ? s : "";
}

int main(int argc, char** argv) {
    (void)argc; (void)argv;
    padConfigureInput(1, HidNpadStyleSet_NpadStandard);
    padInitializeDefault(&g_pad);
    hidInitializeTouchScreen();
    bool screen = uiInit();
    usbMtpSetWaitHook(waitHook);
    logOpen();
    logPrintf("NUP Uplink %s%s\n", APP_VERSION_STR, screen ? "" : " (no screen)");
    uiSetStatus(T(TX_WAITING), C_GOLD);

    bool ok = mtpInit();
    Result rc = ok ? usbMtpInit() : MAKERESULT(Module_Libnx, LibnxError_OutOfMemory);
    if (R_FAILED(rc)) {
        logPrintf("USB setup failed: 0x%x\n", rc);
        uiSetStatus(T(TX_USB_FAILED), C_RED);
        while (appletMainLoop()) {
            padUpdate(&g_pad);
            if (padGetButtonsDown(&g_pad) & HidNpadButton_Plus) break;
            uiFrame();
            svcSleepThread(16000000ull);
        }
        mtpExit();
        logClose();
        uiExit();
        return 0;
    }
    logPrintf("USB ready (%04x:%04x)\n", MTP_USB_VID, MTP_USB_PID);
    waiting();
    uiRedraw();

    bool wasConfigured = false;
    bool posted = false;
    u32 urb = 0;
    u8* cmd = mtpCommandBuffer();
    int lastState = -2;

    while (appletMainLoop()) {
        padUpdate(&g_pad);
        u64 down = padGetButtonsDown(&g_pad) | touchInput();    // the buttons, or the screen

        // The warning before the saves (X): A shows them, B (or +) goes back. Nothing else answers meanwhile.
        if (g_askSaves) {
            if (down & HidNpadButton_A) {
                g_askSaves = false;
                uiDialog("", "", "", 0, "");
                if (toggleSaves()) g_restartRequested = true;
            } else if (down & (HidNpadButton_B | HidNpadButton_Plus)) {
                g_askSaves = false;
                uiDialog("", "", "", 0, "");
            }
            down = 0;
        }

        // L / R: the other section. The games one pauses USB, so the PC does not see files go away under it.
        if (down & (HidNpadButton_L | HidNpadButton_R)) {
            if (g_tab == UI_TAB_MTP) {
                logPrintf("games section: USB paused\n");
                if (posted) usbMtpReadCancel();
                posted = false;
                mtpReset();
                usbMtpExit();
                wasConfigured = false;
                uiSetConnected(false, NULL);
                g_tab = UI_TAB_GAMES;
                uiSetTab(g_tab);
                scanGames();
            } else {
                gamesClear();
                g_tab = UI_TAB_MTP;
                uiSetTab(g_tab);
                Result urc = usbMtpInit();
                if (R_FAILED(urc)) { logPrintf("USB setup failed: 0x%x\n", urc); uiSetStatus(T(TX_USB_RETRY), C_RED); }
                else waiting();
                lastState = usbMtpState();
            }
            uiRedraw();
            continue;
        }
        if (g_tab == UI_TAB_GAMES) {
            if (gamesInput(down, padGetButtons(&g_pad))) break;
            uiFrame();
            svcSleepThread(16000000ull);
            continue;
        }
        if (down & HidNpadButton_Plus) break;

        // A cable pulled out (state Detached) leaves usb:ds unable to enumerate on the
        // next plug-in, so register the device again. Resets by the host go through
        // other states and need nothing.
        int state = usbMtpState();
        bool restart = (down & HidNpadButton_Y) != 0 || g_restartRequested;
        g_restartRequested = false;
        if (down & HidNpadButton_X) {
            if (g_savesMode) { if (toggleSaves()) restart = true; }      // back to the SD card: no question
            else {                                                       // to the saves: warn first
                g_askSaves = true;
                uiDialog(T(TX_SAVES_ASK), T(TX_SAVES_WARN1), T(TX_SAVES_WARN2), C_ORANGE, T(TX_SAVES_OK));
            }
        }
        if (state != lastState) {
            logPrintf("usb state %d -> %d\n", lastState, state);
            if (state == UsbState_Detached && lastState >= 0) restart = true;
            lastState = state;
        }
        if (restart) {
            logPrintf("restarting USB\n");
            uiSetStatus(T(TX_RESTARTING), C_ORANGE);
            uiRedraw();
            posted = false;
            mtpReset();
            usbMtpExit();
            Result urc = usbMtpInit();
            if (R_FAILED(urc)) {
                logPrintf("USB setup failed: 0x%x\n", urc);
                uiSetStatus(T(TX_USB_RETRY), C_RED);
                uiSetConnected(false, NULL);
            } else {
                waiting();
            }
            wasConfigured = false;
            lastState = usbMtpState();
            uiFrame();
            continue;
        }

        bool configured = usbMtpConfigured();
        if (configured != wasConfigured) {
            if (configured) {
                logPrintf("client connected, %s\n", speedName());
                uiSetStatus(T(TX_CONNECTED), C_GREEN);
                uiSetConnected(true, speedName());
            } else {
                logPrintf("client disconnected\n");
                waiting();
            }
            wasConfigured = configured;
            if (!configured) {
                if (posted) usbMtpReadCancel();
                posted = false;
                mtpReset();
            }
        }
        if (!configured) {
            uiFrame();
            svcSleepThread(50000000ull);
            continue;
        }

        if (!posted) {
            // One packet: a command container always fits in one.
            if (R_FAILED(usbMtpReadPost(cmd, usbMtpPacketSize(), &urb))) {
                svcSleepThread(50000000ull);
                continue;
            }
            posted = true;
        }

        Result rrc = 0;
        u32 got = 0;
        if (!usbMtpReadPoll(urb, 50000000ull, &rrc, &got)) {
            uiFrame();
            continue;
        }
        posted = false;
        if (R_FAILED(rrc)) continue;

        if (!mtpHandle(cmd, got)) {
            logPrintf("transfer failed, waiting for the client\n");
            mtpReset();
        }
        uiFrame();
    }

    if (g_tab == UI_TAB_MTP) usbMtpExit();
    gamesClear();
    savesClear();
    mtpExit();
    logClose();
    uiExit();
    return 0;
}
