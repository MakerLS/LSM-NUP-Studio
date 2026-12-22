// SPDX-License-Identifier: MIT
// NUP Uplink: freeing a donor. A game started by N Launcher / NX2-Flow through kaiHEN's LayeredFS has its code and
// files moved into sdmc:/kaihen/contents/<donor's folder>/; N Launcher puts them back the next time it opens. This
// does the same from here, as N Launcher does it (its state file sdmc:/nx2-flow/.layered), for the case where the
// donor's saves were not swapped (the stand-in serves the game's saves from the card, kaiHEN 20261201+). When they
// were, or the game was put there by nx2-layered, it does nothing and says to open N Launcher.
#pragma once
#include <stdbool.h>
#include <stdint.h>

typedef enum {
    PB_NONE,        // no game in a donor's place
    PB_DONE,        // put back: the donor is free
    PB_CONFLICT,    // the game's folder has its own copy already: call again with discardDonorCopy to keep that one
    PB_REFUSED,     // not this tool's to do (saves swapped, nx2-layered, unreadable state): see why
    PB_FAILED,      // not everything could be moved back: see why and the log
} PutBack;

typedef struct {
    bool present;
    char home[512];          // the game's folder
    uint64_t folder;         // the donor's folder in kaiHEN's (its title id)
    bool savesSwapped;
    bool otherProgram;       // put there by nx2-layered (sdmc:/nx2/.layered)
} LayeredState;

bool layeredRead(LayeredState* st);
PutBack layeredPutBack(bool discardDonorCopy, void (*report)(const char* line), char* why, int whySize);
