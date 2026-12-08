// Vaanam Setup (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
package main

import (
	"archive/zip"
	"bytes"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func loadPayload(t *testing.T) []byte {
	b, err := os.ReadFile("payload.zip")
	if err != nil || len(b) == 0 {
		t.Skip("no payload.zip (the release workflow builds the signed one)")
	}
	return b
}

func TestReleaseVerifiesAndExtracts(t *testing.T) {
	data := loadPayload(t)
	r, err := openRelease(data)
	if err != nil {
		t.Fatal(err)
	}
	if r.version == "" || len(r.hashes) < 50 {
		t.Fatalf("version %q, %d files", r.version, len(r.hashes))
	}
	dir := t.TempDir()
	os.MkdirAll(filepath.Join(dir, "user_data"), 0o755)
	os.WriteFile(filepath.Join(dir, "user_data", "settings.json"), []byte("{\"x\":1}"), 0o644)
	os.MkdirAll(filepath.Join(dir, "wildsort"), 0o755)
	os.WriteFile(filepath.Join(dir, "wildsort", "stale.py"), []byte("old"), 0o644)
	if err := r.extract(dir, func(string) {}); err != nil {
		t.Fatal(err)
	}
	if _, err := os.Stat(filepath.Join(dir, "wildsort", "stale.py")); err == nil {
		t.Fatal("stale code file kept")
	}
	if b, _ := os.ReadFile(filepath.Join(dir, "user_data", "settings.json")); string(b) != "{\"x\":1}" {
		t.Fatal("user settings overwritten")
	}
	if _, err := os.Stat(filepath.Join(dir, "setup.bat")); err != nil {
		t.Fatal("setup.bat missing")
	}
}

func TestTamperedPayloadIsRefused(t *testing.T) {
	data := loadPayload(t)
	bad := append([]byte(nil), data...)
	// flip a byte inside the compressed contents of a real file (not in a zip header, which carries no content)
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		t.Fatal(err)
	}
	flipped := false
	for _, f := range zr.File {
		if strings.HasSuffix(f.Name, ".py") && f.CompressedSize64 > 100 {
			off, err := f.DataOffset()
			if err != nil {
				t.Fatal(err)
			}
			bad[off+int64(f.CompressedSize64/2)] ^= 0xFF
			flipped = true
			break
		}
	}
	if !flipped {
		t.Fatal("no file to tamper with")
	}
	if _, err := openRelease(bad); err == nil {
		t.Fatal("tampered payload accepted")
	}
}

func TestStages(t *testing.T) {
	if p, ok := stageFor(" [3/5] Installing / updating app packages ..."); !ok || p != 62 {
		t.Fatal(p, ok)
	}
}

func TestRecommendation(t *testing.T) {
	cases := []struct {
		h    hardware
		want string
	}{
		{hardware{kind: "nvidia", ramGB: 32, threads: 16, capMajor: 12}, "hybrid"},
		{hardware{kind: "nvidia", ramGB: 16, threads: 8, capMajor: 6}, "hybrid"},
		{hardware{kind: "none", ramGB: 8, threads: 4}, "online"},
		{hardware{kind: "none", ramGB: 32, threads: 16}, "hybrid"},
		{hardware{kind: "intel", ramGB: 6, threads: 8}, "online"},
	}
	for _, c := range cases {
		if got, why := recommend(c.h); got != c.want || why == "" {
			t.Fatalf("%+v -> %s (%s)", c.h, got, why)
		}
	}
	c := hardware{kind: "nvidia", gpu: "RTX 5070 Ti", vramGB: 12, ramGB: 32, threads: 24}
	c.recommend, c.why = recommend(c)
	if s := c.summary(); !strings.Contains(s, "RTX 5070 Ti (12 GB)") || !strings.Contains(s, "Hybrid recommended") {
		t.Fatal(s)
	}
}
