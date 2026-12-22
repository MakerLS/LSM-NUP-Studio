// SPDX-License-Identifier: MIT
// NUP Uplink: the screen. A 1280x720 framebuffer drawn by hand in the colours of
// NUP Studio (dark panels, the flag's red and gold), with the console's own font.
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <switch.h>

typedef enum { UI_IDLE, UI_SEND, UI_RECV } UiDir;   // console -> PC is SEND, PC -> console is RECV

bool uiInit(void);
void uiExit(void);

/// The line under the title: what the app is waiting for or doing.
void uiSetStatus(const char* text, uint32_t color);
void uiSetConnected(bool on, const char* speed);
void uiSetMode(bool saves);
/// A transfer starts (name shown without "sdmc:"); size UINT64_MAX when unknown.
void uiTransferBegin(UiDir dir, const char* path, uint64_t size);
void uiTransferProgress(uint64_t done, uint64_t total, double mibPerSec);
void uiTransferEnd(bool ok);
/// One line of the log panel (a copy is kept; '\n' at the end is dropped).
void uiLog(const char* line);

// The second section: the games on the SD card (sdgames.h)
typedef enum { UI_TAB_MTP, UI_TAB_GAMES } UiTab;
void uiSetTab(UiTab tab);
void uiGamesCursor(int sel);
/// Over the list: a message while scanning, or "\x01<path>" while deleting ("" hides it).
void uiGamesBusy(const char* text);
/// The big line of that message (default: scanning / deleting).
void uiGamesBusyTitle(const char* text);
/// The confirmation before deleting: n entries, bytes they free (n 0 hides it).
void uiGamesConfirm(int n, uint64_t bytes);
/// A yes / no question over the screen (title "" hides it).
void uiDialog(const char* title, const char* line1, const char* line2, uint32_t line2Color, const char* yes);
/// One line under the list (what the last deletion did).
void uiGamesNote(const char* text, uint32_t color);

/// Draws a frame if something changed (or every second for the clock/free space).
void uiFrame(void);
/// Draws a frame now.
void uiRedraw(void);
/// Touch: the pad button that a touch at (x, y) stands for (0: none), and the game row under it (-1: none).
uint64_t uiTouchButton(int x, int y);
int uiTouchRow(int x, int y);

// Colours (RGBA8888 as the framebuffer takes them: 0xAABBGGRR).
#define RGB(r, g, b) (0xFF000000u | ((uint32_t)(b) << 16) | ((uint32_t)(g) << 8) | (uint32_t)(r))
#define C_BG      RGB(0x01, 0x08, 0x03)
#define C_PANEL   RGB(0x04, 0x12, 0x08)
#define C_PANEL2  RGB(0x07, 0x1c, 0x0d)
#define C_BORDER  RGB(0x0f, 0x4a, 0x22)
#define C_TEXT    RGB(0x5c, 0xff, 0x86)
#define C_MUTED   RGB(0x2a, 0xa0, 0x4d)
#define C_RED     RGB(0xe8, 0x45, 0x30)   // errors
#define C_RED2    RGB(0xff, 0x6a, 0x4a)
#define C_ORANGE  RGB(0xff, 0xb0, 0x20)   // warnings (amber)
#define C_GOLD    RGB(0xb8, 0xff, 0x3c)
#define C_GREEN   RGB(0x39, 0xff, 0x6a)
#define C_CYAN    RGB(0x2b, 0xe8, 0xc8)
#define C_ACC     RGB(0x0f, 0x9e, 0x3c)   // accent (dark → bright green)
#define C_ACC2    RGB(0x39, 0xff, 0x6a)
#define C_LIME    RGB(0xb8, 0xff, 0x3c)   // section titles
#define C_HEAD    RGB(0xc8, 0xff, 0xd4)   // the bright head of the code rain
#define C_PURPLE  RGB(0x7a, 0xd6, 0xff)
