// Vaanam Setup (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
package main

import "fmt"

type hardware struct {
	gpu       string // card name ("" if none found)
	kind      string // nvidia | intel | none
	vramGB    float64
	capMajor  int
	ramGB     float64
	threads   int
	recommend string // hybrid | online
	why       string
}

// recommend picks the installation type for this PC (the user can still choose the other one).
func recommend(h hardware) (string, string) {
	switch {
	case h.ramGB > 0 && h.ramGB < 7.5:
		return "online", fmt.Sprintf("only %.0f GB memory - the offline AI needs about 8 GB", h.ramGB)
	case h.kind == "none" && (h.threads <= 4 || (h.ramGB > 0 && h.ramGB < 12)):
		return "online", "no graphics card the AI can use and a modest processor - the offline AI would be slow (Hybrid still works, in light mode)"
	case h.kind == "nvidia" && h.capMajor > 0 && h.capMajor < 7:
		return "hybrid", "older NVIDIA card - the compatible CUDA build is installed"
	case h.kind == "nvidia" || h.kind == "intel":
		return "hybrid", "the AI will use the graphics card"
	}
	return "hybrid", "the AI runs on the processor"
}

func (h hardware) summary() string {
	gpu := "no graphics card the AI can use"
	if h.kind != "none" {
		gpu = h.gpu
		if h.vramGB > 0 {
			gpu += fmt.Sprintf(" (%.0f GB)", h.vramGB)
		}
	}
	rec := map[string]string{"hybrid": "Hybrid recommended", "online": "Online only recommended"}[h.recommend]
	return fmt.Sprintf("This PC: %s, %.0f GB memory, %d processor threads.  %s: %s.", gpu, h.ramGB, h.threads, rec, h.why)
}
