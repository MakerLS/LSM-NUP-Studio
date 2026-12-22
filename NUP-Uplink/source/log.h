// SPDX-License-Identifier: MIT
// Lines for the screen's log panel that are also appended to
// sdmc:/switch/nup-uplink/nup-uplink.log (progress lines, which start with '\r', are
// left out: the screen shows progress itself). The previous run's log is kept as .log.1.
#pragma once
#include <switch.h>

void logOpen(void);
void logClose(void);
void logPrintf(const char* fmt, ...) __attribute__((format(printf, 1, 2)));
/// Log errno and what the FS service reports for a path whose stdio operation
/// failed. Read-only: it never retries the operation.
void logFsDiag(const char* what, const char* sdPath, const char* sdPath2);
