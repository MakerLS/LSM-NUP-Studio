// SPDX-License-Identifier: MIT
// NUP Uplink: the games on the SD card, by format, and deleting them.
//
// Four formats, one entry each time a game is there (a game in three formats is three entries):
//   NUP in nx2-flow's games folder        /nx2-flow/games/<…>.nup (file, .001… parts or a .nup/ folder of 00, 01…)
//   NUP in N Launcher's games folder      the folder in /switch/n-launcher/menu.cfg (games=), /switch/n-launcher/input
//   NX2-Flow folder                       /nx2-flow/games/<name>/ with info.txt and exefs/
//   N Launcher folder                     /switch/n-launcher/<titleid>/game/ (+ aoc/), and that game's NSP/NSZ/XCI/XCZ
//                                         in N Launcher's games folder (base, update, DLC)
//
// Deleting an entry removes the game in that format and what belongs to it alone: for a NUP, N Launcher's cache of
// its decompressed files (/switch/n-launcher/content/<sha256>/, unless another NUP uses it). When no entry of that
// game is left, also its icon in N Launcher's cache, its N Launcher settings (game.cfg, mods, …) and its NX2-Flow
// covers. Saves are never touched: N Launcher's save*/ and lfs-save*, /nx2/ (donor saves) and the whole
// /nx2-flow/<titleid>/ folder (nx2-flow's saves, modsets and logs) stay.
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef enum { GK_NUP_NX2, GK_NUP_NL, GK_DIR_NX2, GK_DIR_NL, GK_COUNT } GameKind;

#define GAME_ICON 64          // icons are kept decoded at 64x64 (RGBA)
#define GAME_PATH 768         // longest path kept; a longer one is left out (never cut short)
#define GAME_MAX_SHA 64
#define GAME_MAX_EXTRA 16

typedef struct {
    GameKind kind;
    uint64_t tid;             // the application's title id (0 if unknown)
    char title[160];
    char path[GAME_PATH];           // the NUP (first part, or its .nup/ folder), or the game's folder
    char parts[8][GAME_PATH];       // a NUP in numbered parts beside each other: every part (path is parts[0])
    int nparts;
    char extra[GAME_MAX_EXTRA][GAME_PATH];   // N Launcher folder: that game's NSP/XCI files in N Launcher's games folder
    int nextra;
    uint8_t sha[GAME_MAX_SHA][32];     // NUP: SHA-256 of its compressed files (N Launcher caches them by it)
    int nsha;
    uint64_t size;
    uint32_t* icon;           // GAME_ICON*GAME_ICON pixels, or NULL
    bool marked;
    bool deleted;
    bool inPlace;             // N Launcher / NX2-Flow moved its code and files into a donor's folder in kaiHEN's:
                              // it cannot be deleted until they open again and put them back
} Game;

/// Looks for the games again. Returns how many there are.
int  gamesScan(void);
void gamesClear(void);
int  gamesCount(void);
Game* gamesAt(int i);
const char* gamesKindName(GameKind k);

/// A game is still in a donor's place (sdmc:/nx2-flow/.layered or sdmc:/nx2/.layered is there): until N Launcher
/// or NX2-Flow opens again and puts it back, folders are not deleted (that game's, or every folder if it cannot be
/// told which). The donor's title id, 0 if unknown.
bool gamesLayeredBusy(uint64_t* donor);

/// Deletes one entry (see above). Refused (false) for a game in a donor's place. `report` gets each path as it goes (for the screen). False if something could
/// not be removed; what could, is.
bool gamesDelete(int i, void (*report)(const char* path));
