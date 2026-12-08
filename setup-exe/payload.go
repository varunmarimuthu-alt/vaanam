// Vaanam Setup (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
package main

import (
	"archive/zip"
	"bytes"
	"crypto"
	"crypto/rsa"
	"crypto/sha256"
	"encoding/base64"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"math/big"
	"os"
	"path"
	"path/filepath"
	"strings"
)

// release is the verified content of the embedded Vaanam zip.
type release struct {
	zr      *zip.Reader
	root    string // top folder inside the zip, e.g. "Vaanam-0.15.0/"
	version string
	hashes  map[string]string // relative path -> SHA-256 (upper hex), from the signed manifest
}

func publicKey() (*rsa.PublicKey, error) {
	m, err := base64.StdEncoding.DecodeString(releaseModulus)
	if err != nil {
		return nil, err
	}
	e, err := base64.StdEncoding.DecodeString(releaseExponent)
	if err != nil {
		return nil, err
	}
	return &rsa.PublicKey{N: new(big.Int).SetBytes(m), E: int(new(big.Int).SetBytes(e).Int64())}, nil
}

func readZipFile(f *zip.File) ([]byte, error) {
	rc, err := f.Open()
	if err != nil {
		return nil, err
	}
	defer rc.Close()
	return io.ReadAll(rc)
}

// openRelease checks the signature of the file list and the SHA-256 of every file in the payload.
func openRelease(data []byte) (*release, error) {
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return nil, fmt.Errorf("installer payload is damaged: %v", err)
	}
	r := &release{zr: zr, hashes: map[string]string{}}
	files := map[string]*zip.File{}
	for _, f := range zr.File {
		name := f.Name
		if r.root == "" {
			if i := strings.Index(name, "/"); i > 0 {
				r.root = name[:i+1]
			}
		}
		files[name] = f
	}
	if r.root == "" {
		return nil, errors.New("installer payload has no release folder")
	}
	man, ok1 := files[r.root+"installer/release.manifest"]
	sig, ok2 := files[r.root+"installer/release.manifest.sig"]
	if !ok1 || !ok2 {
		return nil, errors.New("the signed file list is missing from the installer")
	}
	manData, err := readZipFile(man)
	if err != nil {
		return nil, err
	}
	sigData, err := readZipFile(sig)
	if err != nil {
		return nil, err
	}
	sigBytes, err := base64.StdEncoding.DecodeString(strings.TrimSpace(string(sigData)))
	if err != nil {
		return nil, errors.New("release signature is unreadable")
	}
	pub, err := publicKey()
	if err != nil {
		return nil, err
	}
	digest := sha256.Sum256(manData)
	if err := rsa.VerifyPKCS1v15(pub, crypto.SHA256, digest[:], sigBytes); err != nil {
		return nil, errors.New("release signature is NOT valid - the installer was changed or damaged")
	}
	for _, line := range strings.Split(string(manData), "\n") {
		line = strings.TrimRight(line, "\r")
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		parts := strings.SplitN(line, "\t", 2)
		if len(parts) == 2 {
			r.hashes[parts[1]] = strings.ToUpper(parts[0])
		}
	}
	for rel, want := range r.hashes {
		f, ok := files[r.root+rel]
		if !ok {
			return nil, fmt.Errorf("file missing from the installer: %s", rel)
		}
		b, err := readZipFile(f)
		if err != nil {
			return nil, err
		}
		h := sha256.Sum256(b)
		if strings.ToUpper(hex.EncodeToString(h[:])) != want {
			return nil, fmt.Errorf("file changed since it was signed: %s", rel)
		}
		if rel == "VERSION" {
			r.version = strings.TrimSpace(string(b))
		}
	}
	return r, nil
}

// codeDirs are replaced completely on update (old files removed); user_data is never touched.
var codeDirs = []string{"wildsort", "vaanam", "vanam", "installer", "assets", "config", "docs", "tests"}

// extract writes the release into target. Existing user files (user_data, .venv, python) stay.
func (r *release) extract(target string, logf func(string)) error {
	if err := os.MkdirAll(target, 0o755); err != nil {
		return fmt.Errorf("cannot create %s: %v", target, err)
	}
	for _, d := range codeDirs {
		p := filepath.Join(target, d)
		if _, err := os.Stat(p); err == nil {
			if err := os.RemoveAll(p); err != nil {
				return fmt.Errorf("cannot replace %s (is Vaanam still open? close it and try again): %v", p, err)
			}
		}
	}
	for _, old := range []string{"WildSort.bat", "wildsort.sh", "Vaanam.bat", "vanam.sh", "Install Vaanam.bat"} { // earlier names
		_ = os.Remove(filepath.Join(target, old))
	}
	n := 0
	for _, f := range r.zr.File {
		if !strings.HasPrefix(f.Name, r.root) {
			continue
		}
		rel := strings.TrimPrefix(f.Name, r.root)
		if rel == "" || strings.Contains(rel, "..") {
			continue
		}
		dest := filepath.Join(target, filepath.FromSlash(rel))
		if strings.HasSuffix(f.Name, "/") {
			if err := os.MkdirAll(dest, 0o755); err != nil {
				return err
			}
			continue
		}
		if strings.HasPrefix(rel, "user_data/") {
			if _, err := os.Stat(dest); err == nil {
				continue // never overwrite the user's own data
			}
		}
		if err := os.MkdirAll(filepath.Dir(dest), 0o755); err != nil {
			return err
		}
		b, err := readZipFile(f)
		if err != nil {
			return err
		}
		if err := os.WriteFile(dest, b, 0o644); err != nil {
			return fmt.Errorf("cannot write %s (is Vaanam still open?): %v", dest, err)
		}
		n++
	}
	logf(fmt.Sprintf("Copied %d program files to %s.", n, target))
	return nil
}

// copyTree copies src into dst without overwriting anything that already exists (bringing settings,
// life list and AI models over from an earlier installation).
func copyTree(src, dst string, skip func(rel string) bool, logf func(string)) (int, error) {
	count := 0
	err := filepath.Walk(src, func(p string, info os.FileInfo, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(src, p)
		if rel == "." {
			return nil
		}
		if skip != nil && skip(filepath.ToSlash(rel)) {
			if info.IsDir() {
				return filepath.SkipDir
			}
			return nil
		}
		out := filepath.Join(dst, rel)
		if info.IsDir() {
			return os.MkdirAll(out, 0o755)
		}
		if _, err := os.Stat(out); err == nil {
			return nil
		}
		in, err := os.Open(p)
		if err != nil {
			return nil
		}
		defer in.Close()
		o, err := os.Create(out)
		if err != nil {
			return err
		}
		if _, err := io.Copy(o, in); err != nil {
			o.Close()
			return err
		}
		count++
		if count%200 == 0 {
			logf(fmt.Sprintf("  ... %d files", count))
		}
		return o.Close()
	})
	return count, err
}

// pythonTools extracts the "tools/" folder of the python.org NuGet package (a complete Python) to dst.
func pythonTools(nupkg []byte, dst string) error {
	zr, err := zip.NewReader(bytes.NewReader(nupkg), int64(len(nupkg)))
	if err != nil {
		return fmt.Errorf("the Python download is damaged: %v", err)
	}
	found := false
	for _, f := range zr.File {
		if !strings.HasPrefix(f.Name, "tools/") || strings.HasSuffix(f.Name, "/") || strings.Contains(f.Name, "..") {
			continue
		}
		rel := strings.TrimPrefix(f.Name, "tools/")
		out := filepath.Join(dst, filepath.FromSlash(path.Clean(rel)))
		if err := os.MkdirAll(filepath.Dir(out), 0o755); err != nil {
			return err
		}
		b, err := readZipFile(f)
		if err != nil {
			return err
		}
		if err := os.WriteFile(out, b, 0o644); err != nil {
			return err
		}
		if strings.EqualFold(rel, "python.exe") {
			found = true
		}
	}
	if !found {
		return errors.New("python.exe not found in the Python download")
	}
	return nil
}

// stageFor maps setup.bat's "[n/5]" lines to overall progress (percent).
func stageFor(line string) (int, bool) {
	for i, pct := range []int{0, 22, 30, 62, 80, 86} {
		if i > 0 && strings.Contains(line, fmt.Sprintf("[%d/5]", i)) {
			return pct, true
		}
	}
	return 0, false
}
