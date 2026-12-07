#pragma once
#include <stdint.h>

// Maps a small window and tracks wp_presentation feedback on a background thread.
// Returns 0 once presentation timestamps are flowing, -1 on failure.
int wlv_start(void);
// Timestamp (CLOCK_MONOTONIC, ms) and period (ms) of the latest presented frame.
void wlv_get(double *last_ms, double *refresh_ms);
// Frames presented so far.
uint64_t wlv_frames(void);
