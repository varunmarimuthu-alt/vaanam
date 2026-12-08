// Vaanam Setup (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
//go:build windows

// Vaanam Setup: a small native Windows installer (no .NET, no PowerShell window).
// It verifies the signed release inside itself, lets you choose the drive and folder and the
// installation type, then installs Python and the packages with live progress.
package main

import (
	"bufio"
	_ "embed"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"
	"unsafe"
)

//go:embed payload.zip
var payload []byte

const pythonVersion = "3.12.10"

var (
	user32   = syscall.NewLazyDLL("user32.dll")
	gdi32    = syscall.NewLazyDLL("gdi32.dll")
	kernel32 = syscall.NewLazyDLL("kernel32.dll")
	comctl32 = syscall.NewLazyDLL("comctl32.dll")
	shell32  = syscall.NewLazyDLL("shell32.dll")
	ole32    = syscall.NewLazyDLL("ole32.dll")

	pRegisterClassEx   = user32.NewProc("RegisterClassExW")
	pCreateWindowEx    = user32.NewProc("CreateWindowExW")
	pDefWindowProc     = user32.NewProc("DefWindowProcW")
	pGetMessage        = user32.NewProc("GetMessageW")
	pTranslateMessage  = user32.NewProc("TranslateMessage")
	pDispatchMessage   = user32.NewProc("DispatchMessageW")
	pIsDialogMessage   = user32.NewProc("IsDialogMessageW")
	pPostQuitMessage   = user32.NewProc("PostQuitMessage")
	pSendMessage       = user32.NewProc("SendMessageW")
	pPostMessage       = user32.NewProc("PostMessageW")
	pShowWindow        = user32.NewProc("ShowWindow")
	pUpdateWindow      = user32.NewProc("UpdateWindow")
	pMessageBox        = user32.NewProc("MessageBoxW")
	pSetWindowText     = user32.NewProc("SetWindowTextW")
	pGetWindowText     = user32.NewProc("GetWindowTextW")
	pGetWindowTextLen  = user32.NewProc("GetWindowTextLengthW")
	pEnableWindow      = user32.NewProc("EnableWindow")
	pLoadIcon          = user32.NewProc("LoadIconW")
	pLoadImage         = user32.NewProc("LoadImageW")
	pLoadCursor        = user32.NewProc("LoadCursorW")
	pBeginPaint        = user32.NewProc("BeginPaint")
	pEndPaint          = user32.NewProc("EndPaint")
	pFillRect          = user32.NewProc("FillRect")
	pDrawText          = user32.NewProc("DrawTextW")
	pDrawIconEx        = user32.NewProc("DrawIconEx")
	pGetClientRect     = user32.NewProc("GetClientRect")
	pGetDpiForSystem   = user32.NewProc("GetDpiForSystem")
	pSetDpiAwareness   = user32.NewProc("SetProcessDpiAwarenessContext")
	pGetSystemMetrics  = user32.NewProc("GetSystemMetrics")
	pDestroyWindow     = user32.NewProc("DestroyWindow")
	pInvalidateRect    = user32.NewProc("InvalidateRect")
	pCreateFont        = gdi32.NewProc("CreateFontW")
	pCreateSolidBrush  = gdi32.NewProc("CreateSolidBrush")
	pSetTextColor      = gdi32.NewProc("SetTextColor")
	pSetBkMode         = gdi32.NewProc("SetBkMode")
	pSelectObject      = gdi32.NewProc("SelectObject")
	pGetModuleHandle   = kernel32.NewProc("GetModuleHandleW")
	pGetLogicalDrives  = kernel32.NewProc("GetLogicalDrives")
	pGetDriveType      = kernel32.NewProc("GetDriveTypeW")
	pGetDiskFreeSpace  = kernel32.NewProc("GetDiskFreeSpaceExW")
	pGlobalMemStatus   = kernel32.NewProc("GlobalMemoryStatusEx")
	pInitCommonCtrls   = comctl32.NewProc("InitCommonControlsEx")
	pSHBrowseForFolder = shell32.NewProc("SHBrowseForFolderW")
	pSHGetPathFromID   = shell32.NewProc("SHGetPathFromIDListW")
	pShellExecute      = shell32.NewProc("ShellExecuteW")
	pCoInitializeEx    = ole32.NewProc("CoInitializeEx")
	pCoTaskMemFree     = ole32.NewProc("CoTaskMemFree")
)

const (
	wsOverlapped   = 0x00000000
	wsCaption      = 0x00C00000
	wsSysMenu      = 0x00080000
	wsMinimizeBox  = 0x00020000
	wsChild        = 0x40000000
	wsVisible      = 0x10000000
	wsTabStop      = 0x00010000
	wsGroup        = 0x00020000
	wsVScroll      = 0x00200000
	wsBorder       = 0x00800000
	wsExClientEdge = 0x00000200

	esAutoHScroll = 0x0080
	esMultiline   = 0x0004
	esReadOnly    = 0x0800
	esAutoVScroll = 0x0040

	bsPushButton    = 0x0000
	bsDefPushButton = 0x0001
	bsAutoCheckBox  = 0x0003
	bsAutoRadio     = 0x0009
	cbsDropDownList = 0x0003
	ssLeft          = 0x0000

	wmDestroy        = 0x0002
	wmPaint          = 0x000F
	wmClose          = 0x0010
	wmSetFont        = 0x0030
	wmCommand        = 0x0111
	wmCtlColorStatic = 0x0138
	wmCtlColorBtn    = 0x0135
	wmApp            = 0x8000

	bmGetCheck  = 0x00F0
	bmSetCheck  = 0x00F1
	cbAddString = 0x0143
	cbSetCurSel = 0x014E
	cbGetCurSel = 0x0147
	emSetSel    = 0x00B1
	emReplace   = 0x00C2
	emLimitText = 0x00C5
	pbmSetRange = 0x0406
	pbmSetPos   = 0x0402

	bnClicked    = 0
	cbnSelChange = 1
	enChange     = 0x0300

	mbOK        = 0x0000
	mbYesNo     = 0x0004
	mbIconError = 0x0010
	mbIconQ     = 0x0020
	mbIconInfo  = 0x0040
	idYes       = 6
)

type wndClassEx struct {
	cbSize        uint32
	style         uint32
	lpfnWndProc   uintptr
	cbClsExtra    int32
	cbWndExtra    int32
	hInstance     uintptr
	hIcon         uintptr
	hCursor       uintptr
	hbrBackground uintptr
	lpszMenuName  *uint16
	lpszClassName *uint16
	hIconSm       uintptr
}

type point struct{ x, y int32 }
type msgT struct {
	hwnd    uintptr
	message uint32
	wParam  uintptr
	lParam  uintptr
	time    uint32
	pt      point
	private uint32
}
type rect struct{ left, top, right, bottom int32 }
type paintStruct struct {
	hdc         uintptr
	fErase      int32
	rcPaint     rect
	fRestore    int32
	fIncUpdate  int32
	rgbReserved [32]byte
}
type initCommonControlsEx struct{ dwSize, dwICC uint32 }
type browseInfo struct {
	hwndOwner      uintptr
	pidlRoot       uintptr
	pszDisplayName *uint16
	lpszTitle      *uint16
	ulFlags        uint32
	lpfn           uintptr
	lParam         uintptr
	iImage         int32
}

// control ids
const (
	idDrive = 100 + iota
	idFolder
	idBrowse
	idHybrid
	idOnline
	idModels
	idDesktop
	idImport
	idInstall
	idCancel
	idLog
	idProgress
	idStatus
	idSpace
	idExisting
	idHardware
)

type ui struct {
	hwnd, hInst, font, fontBold, fontMono, fontTitle, white, green uintptr
	icon, bigIcon                                                  uintptr
	ctl                                                            map[int]uintptr
	dpi                                                            int
	drives                                                         []string
	existing                                                       *existingInstall
	rel                                                            *release
	relErr                                                         error
	busy, done                                                     bool
	target                                                         string
	cmd                                                            *exec.Cmd
	mu                                                             sync.Mutex
	cancelled                                                      bool
	finishErr                                                      error
	hw                                                             hardware
}

var app = &ui{ctl: map[int]uintptr{}}

func u16(s string) *uint16 { p, _ := syscall.UTF16PtrFromString(s); return p }
func up(s string) uintptr  { return uintptr(unsafe.Pointer(u16(s))) }

func (a *ui) px(v int) int32 { return int32(v * a.dpi / 96) }

func send(h uintptr, m uint32, w, l uintptr) uintptr {
	r, _, _ := pSendMessage.Call(h, uintptr(m), w, l)
	return r
}

func setText(h uintptr, s string) { pSetWindowText.Call(h, up(s)) }

func getText(h uintptr) string {
	n, _, _ := pGetWindowTextLen.Call(h)
	buf := make([]uint16, n+1)
	pGetWindowText.Call(h, uintptr(unsafe.Pointer(&buf[0])), n+1)
	return syscall.UTF16ToString(buf)
}

func enable(h uintptr, on bool) {
	v := uintptr(0)
	if on {
		v = 1
	}
	pEnableWindow.Call(h, v)
}

func checked(h uintptr) bool { return send(h, bmGetCheck, 0, 0) == 1 }
func setCheck(h uintptr, on bool) {
	v := uintptr(0)
	if on {
		v = 1
	}
	send(h, bmSetCheck, v, 0)
}

func msgBox(owner uintptr, text, title string, flags uintptr) uintptr {
	r, _, _ := pMessageBox.Call(owner, up(text), up(title), flags)
	return r
}

func (a *ui) child(class, text string, style uint32, id int, x, y, w, h int) uintptr {
	hwnd, _, _ := pCreateWindowEx.Call(0, up(class), up(text), uintptr(wsChild|wsVisible|style),
		uintptr(a.px(x)), uintptr(a.px(y)), uintptr(a.px(w)), uintptr(a.px(h)), a.hwnd, uintptr(id), a.hInst, 0)
	send(hwnd, wmSetFont, a.font, 1)
	if id != 0 {
		a.ctl[id] = hwnd
	}
	return hwnd
}

func (a *ui) label(text string, x, y, w, h int, bold bool) uintptr {
	hw := a.child("STATIC", text, ssLeft, 0, x, y, w, h)
	if bold {
		send(hw, wmSetFont, a.fontBold, 1)
	}
	return hw
}

// ------------------------------------------------------------------ facts about this PC

type existingInstall struct {
	name, path, version, mode string
	models                    bool
}

func regString(root syscall.Handle, key, name string) string {
	var h syscall.Handle
	if syscall.RegOpenKeyEx(root, u16(key), 0, syscall.KEY_READ, &h) != nil {
		return ""
	}
	defer syscall.RegCloseKey(h)
	var typ, size uint32
	if syscall.RegQueryValueEx(h, u16(name), nil, &typ, nil, &size) != nil || size == 0 {
		return ""
	}
	buf := make([]uint16, size/2+1)
	if syscall.RegQueryValueEx(h, u16(name), nil, &typ, (*byte)(unsafe.Pointer(&buf[0])), &size) != nil {
		return ""
	}
	return syscall.UTF16ToString(buf)
}

func findExisting() *existingInstall {
	for _, n := range []string{"Vaanam", "Vanam", "WildSort"} {
		loc := regString(syscall.HKEY_CURRENT_USER, `Software\Microsoft\Windows\CurrentVersion\Uninstall\`+n, "InstallLocation")
		if loc == "" {
			continue
		}
		v, err := os.ReadFile(filepath.Join(loc, "VERSION"))
		if err != nil {
			continue
		}
		e := &existingInstall{name: n, path: loc, version: strings.TrimSpace(string(v))}
		if m, err := os.ReadFile(filepath.Join(loc, "user_data", "install_mode.txt")); err == nil {
			e.mode = strings.ToLower(strings.TrimSpace(string(m)))
		}
		_, err = os.Stat(filepath.Join(loc, "user_data", "models", ".ready-0.2"))
		e.models = err == nil
		return e
	}
	return nil
}

func fixedDrives() []string {
	mask, _, _ := pGetLogicalDrives.Call()
	var out []string
	for i := 0; i < 26; i++ {
		if mask&(1<<uint(i)) == 0 {
			continue
		}
		root := fmt.Sprintf("%c:\\", 'A'+i)
		t, _, _ := pGetDriveType.Call(up(root))
		if t == 3 { // DRIVE_FIXED
			out = append(out, root[:2])
		}
	}
	return out
}

func freeGB(path string) float64 {
	root := filepath.VolumeName(path) + `\`
	var free, total, totalFree uint64
	r, _, _ := pGetDiskFreeSpace.Call(up(root), uintptr(unsafe.Pointer(&free)), uintptr(unsafe.Pointer(&total)),
		uintptr(unsafe.Pointer(&totalFree)))
	if r == 0 {
		return -1
	}
	return float64(free) / (1 << 30)
}

func bestDrive(drives []string) string {
	best, bestFree := "C:", -1.0
	for _, d := range drives {
		if strings.EqualFold(d, "C:") {
			continue
		}
		if f := freeGB(d + `\`); f > bestFree {
			best, bestFree = d, f
		}
	}
	return best
}

// ------------------------------------------------------------------ hardware check

func hiddenOutput(name string, args ...string) string {
	cmd := exec.Command(name, args...)
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000}
	out, err := cmd.Output()
	if err != nil {
		return ""
	}
	return strings.TrimSpace(string(out))
}

type memStatus struct {
	length, load                      uint32
	totalPhys, availPhys              uint64
	totalPage, availPage              uint64
	totalVirt, availVirt, availExtVrt uint64
}

func checkHardware() hardware {
	h := hardware{threads: runtime.NumCPU(), kind: "none"}
	var ms memStatus
	ms.length = uint32(unsafe.Sizeof(ms))
	if r, _, _ := pGlobalMemStatus.Call(uintptr(unsafe.Pointer(&ms))); r != 0 {
		h.ramGB = float64(ms.totalPhys) / (1 << 30)
	}
	if out := hiddenOutput("nvidia-smi", "--query-gpu=name,memory.total,compute_cap", "--format=csv,noheader,nounits"); out != "" && !strings.Contains(strings.ToLower(out), "not a valid") {
		parts := strings.Split(strings.Split(out, "\n")[0], ",")
		h.kind, h.gpu = "nvidia", strings.TrimSpace(parts[0])
		if len(parts) > 1 {
			var mb float64
			fmt.Sscanf(strings.TrimSpace(parts[1]), "%f", &mb)
			h.vramGB = mb / 1024
		}
		if len(parts) > 2 {
			fmt.Sscanf(strings.TrimSpace(parts[2]), "%d", &h.capMajor)
		}
	} else if out := hiddenOutput("powershell", "-NoProfile", "-Command", "(Get-CimInstance Win32_VideoController).Name"); out != "" {
		names := strings.Split(strings.ReplaceAll(out, "\r", ""), "\n")
		h.gpu = strings.TrimSpace(names[0])
		for _, n := range names {
			low := strings.ToLower(n)
			if strings.Contains(low, "nvidia") {
				h.kind, h.gpu = "nvidia", strings.TrimSpace(n)
				break
			}
			if strings.Contains(low, "intel") && strings.Contains(low, "arc") {
				h.kind, h.gpu = "intel", strings.TrimSpace(n)
			}
		}
	}
	h.recommend, h.why = recommend(h)
	return h
}

// ------------------------------------------------------------------ window

func main() {
	runtime.LockOSThread()
	pSetDpiAwareness.Call(^uintptr(1)) // DPI_AWARENESS_CONTEXT_SYSTEM_AWARE (-2): sharp text; ignored on old Windows
	pCoInitializeEx.Call(0, 2)         // COINIT_APARTMENTTHREADED, for the folder picker
	icc := initCommonControlsEx{dwSize: 8, dwICC: 0x20 | 0x4000 | 0xFF}
	pInitCommonCtrls.Call(uintptr(unsafe.Pointer(&icc)))

	a := app
	a.dpi = 96
	if d, _, _ := pGetDpiForSystem.Call(); d >= 96 {
		a.dpi = int(d)
	}
	a.hInst, _, _ = pGetModuleHandle.Call(0)
	a.icon, _, _ = pLoadIcon.Call(a.hInst, 1)
	a.white, _, _ = pCreateSolidBrush.Call(0xFFFFFF)
	a.green, _, _ = pCreateSolidBrush.Call(rgb(11, 42, 82))
	mk := func(pt int, weight int, face string) uintptr {
		h, _, _ := pCreateFont.Call(uintptr(-int32(pt*a.dpi/72)), 0, 0, 0, uintptr(weight), 0, 0, 0, 1, 0, 0, 5, 0, up(face))
		return h
	}
	a.font, a.fontBold, a.fontMono, a.fontTitle = mk(9, 400, "Segoe UI"), mk(9, 700, "Segoe UI"), mk(8, 400, "Consolas"), mk(22, 300, "Segoe UI Light")

	a.rel, a.relErr = openRelease(payload)
	a.existing = findExisting()
	a.hw = checkHardware()
	a.drives = fixedDrives()

	cls := u16("VaanamSetup")
	cursor, _, _ := pLoadCursor.Call(0, 32512)
	wc := wndClassEx{lpfnWndProc: syscall.NewCallback(wndProc), hInstance: a.hInst, hIcon: a.icon, hCursor: cursor,
		hbrBackground: a.white, lpszClassName: cls, hIconSm: a.icon}
	wc.cbSize = uint32(unsafe.Sizeof(wc))
	pRegisterClassEx.Call(uintptr(unsafe.Pointer(&wc)))

	title := "Vaanam Setup"
	if a.rel != nil {
		title += " " + a.rel.version
	}
	w, h := a.px(700), a.px(730)
	sw, _, _ := pGetSystemMetrics.Call(0)
	sh, _, _ := pGetSystemMetrics.Call(1)
	x, y := (int32(sw)-w)/2, (int32(sh)-h)/2
	if y < 0 {
		y = 0
	}
	a.hwnd, _, _ = pCreateWindowEx.Call(0, uintptr(unsafe.Pointer(cls)), up(title), uintptr(wsOverlapped|wsCaption|wsSysMenu|wsMinimizeBox),
		uintptr(x), uintptr(y), uintptr(w), uintptr(h), 0, 0, a.hInst, 0)
	a.build()
	pShowWindow.Call(a.hwnd, 1)
	pUpdateWindow.Call(a.hwnd)

	if a.relErr != nil {
		msgBox(a.hwnd, "This installer failed its own signature check:\n\n"+a.relErr.Error()+
			"\n\nDownload Vaanam Setup again. Nothing was installed.", "Vaanam Setup", mbOK|mbIconError)
	}

	var m msgT
	for {
		r, _, _ := pGetMessage.Call(uintptr(unsafe.Pointer(&m)), 0, 0, 0)
		if int32(r) <= 0 {
			break
		}
		if d, _, _ := pIsDialogMessage.Call(a.hwnd, uintptr(unsafe.Pointer(&m))); d != 0 {
			continue
		}
		pTranslateMessage.Call(uintptr(unsafe.Pointer(&m)))
		pDispatchMessage.Call(uintptr(unsafe.Pointer(&m)))
	}
}

func rgb(r, g, b byte) uintptr { return uintptr(r) | uintptr(g)<<8 | uintptr(b)<<16 }

func (a *ui) build() {
	y := 100
	if a.rel != nil {
		a.label(fmt.Sprintf("\u2714 Signed release verified - %d files checked (Vaanam release key %s).",
			len(a.rel.hashes), releaseFingerprint), 20, y, 650, 18, false)
	} else {
		a.label("\u2716 Release check failed - download the installer again.", 20, y, 650, 18, true)
	}
	y += 28
	if e := a.existing; e != nil {
		name := "Vaanam " + e.version
		if e.name != "Vaanam" {
			name = e.name + " " + e.version + " (Vaanam's earlier name)"
		}
		a.child("STATIC", fmt.Sprintf("%s is installed in %s. Installing to the same folder updates it "+
			"(settings, life list and AI models are kept).", name, e.path), ssLeft, idExisting, 20, y, 650, 34)
		y += 40
	}
	a.label("Install to", 20, y, 300, 18, true)
	y += 22
	a.label("Drive", 20, y+3, 40, 18, false)
	combo := a.child("COMBOBOX", "", cbsDropDownList|wsTabStop|wsVScroll, idDrive, 62, y, 170, 300)
	target := ""
	if a.existing != nil {
		target = a.existing.path
	} else {
		target = bestDrive(a.drives) + `\Vaanam`
	}
	sel := 0
	for i, d := range a.drives {
		f := freeGB(d + `\`)
		send(combo, cbAddString, 0, up(fmt.Sprintf("%s   %.0f GB free", d, f)))
		if strings.EqualFold(d, filepath.VolumeName(target)) {
			sel = i
		}
	}
	send(combo, cbSetCurSel, uintptr(sel), 0)
	a.label("Folder", 250, y+3, 45, 18, false)
	a.child("EDIT", target, esAutoHScroll|wsTabStop|wsBorder, idFolder, 298, y, 270, 24)
	a.child("BUTTON", "Browse...", bsPushButton|wsTabStop, idBrowse, 576, y-1, 94, 26)
	y += 30
	a.child("STATIC", "", ssLeft, idSpace, 20, y, 650, 18)
	y += 28

	a.label("Installation type", 20, y, 300, 18, true)
	y += 22
	a.child("STATIC", a.hw.summary(), ssLeft, idHardware, 20, y, 650, 34)
	y += 38
	a.child("BUTTON", "Hybrid (recommended) - offline AI on this PC + cloud AI when you add a key.  About 12 GB.",
		bsAutoRadio|wsTabStop|wsGroup, idHybrid, 30, y, 640, 22)
	y += 24
	a.child("BUTTON", "Online only - cloud AI (Gemini / Claude) only; needs internet and a key.  About 0.6 GB.",
		bsAutoRadio, idOnline, 30, y, 640, 22)
	y += 30
	switch {
	case a.existing != nil && a.existing.mode == "online":
		setCheck(a.ctl[idOnline], true)
	case a.existing != nil && a.existing.mode != "":
		setCheck(a.ctl[idHybrid], true)
	case a.hw.recommend == "online":
		setCheck(a.ctl[idOnline], true)
	default:
		setCheck(a.ctl[idHybrid], true)
	}
	a.child("BUTTON", "Download the offline AI models now (about 5 GB; otherwise on first use)",
		bsAutoCheckBox|wsTabStop|wsGroup, idModels, 30, y, 640, 22)
	setCheck(a.ctl[idModels], true)
	y += 24
	a.child("BUTTON", "Desktop shortcut (Start-menu entries are always created)", bsAutoCheckBox|wsTabStop, idDesktop, 30, y, 640, 22)
	setCheck(a.ctl[idDesktop], true)
	y += 24
	a.child("BUTTON", "Bring settings, life list and AI models from the existing installation",
		bsAutoCheckBox|wsTabStop, idImport, 30, y, 640, 22)
	setCheck(a.ctl[idImport], true)
	y += 32

	a.child("STATIC", "Choose the folder and type, then press Install.", ssLeft, idStatus, 20, y, 650, 18)
	y += 22
	pb := a.child("msctls_progress32", "", 0, idProgress, 20, y, 650, 20)
	send(pb, pbmSetRange, 0, 1000<<16)
	y += 28
	log := a.child("EDIT", "", esMultiline|esReadOnly|esAutoVScroll|wsVScroll|wsBorder, idLog, 20, y, 650, 150)
	send(log, wmSetFont, a.fontMono, 1)
	send(log, emLimitText, 0, 0)
	y += 160
	a.label("\u00a9 2026 Varun Marimuthu  \u00b7  free software (GNU GPL v3)", 20, y+7, 420, 18, false)
	a.child("BUTTON", "Install", bsDefPushButton|wsTabStop, idInstall, 440, y, 110, 30)
	a.child("BUTTON", "Cancel", bsPushButton|wsTabStop, idCancel, 560, y, 110, 30)
	enable(a.ctl[idInstall], a.rel != nil)
	a.refresh()
}

// refresh keeps the options consistent with the choices made.
func (a *ui) refresh() {
	if a.busy || a.done {
		return
	}
	target := strings.TrimRight(strings.TrimSpace(getText(a.ctl[idFolder])), `\`)
	online := checked(a.ctl[idOnline])
	sameAsExisting := a.existing != nil && strings.EqualFold(filepath.Clean(target), filepath.Clean(a.existing.path))
	enable(a.ctl[idImport], a.existing != nil && !sameAsExisting)
	if a.existing == nil {
		pShowWindow.Call(a.ctl[idImport], 0)
	}
	haveModels := a.existing != nil && a.existing.models && (sameAsExisting || checked(a.ctl[idImport]))
	enable(a.ctl[idModels], !online && !haveModels)
	if haveModels {
		setText(a.ctl[idModels], "Offline AI models: already downloaded - nothing to fetch")
	} else {
		setText(a.ctl[idModels], "Download the offline AI models now (about 5 GB; otherwise on first use)")
	}
	need := 12.0
	if online {
		need = 1
	} else if haveModels {
		need = 7
	}
	free := freeGB(target)
	switch {
	case len(target) < 3 || target[1] != ':':
		setText(a.ctl[idSpace], "Type a full folder path, e.g. D:\\Vaanam, or press Browse.")
	case free < 0:
		setText(a.ctl[idSpace], "That drive was not found.")
	case free < need:
		setText(a.ctl[idSpace], fmt.Sprintf("Only %.0f GB free on %s - about %.0f GB is needed. Choose another drive.",
			free, filepath.VolumeName(target), need))
	default:
		note := ""
		if strings.EqualFold(filepath.VolumeName(target), "C:") && bestDrive(a.drives) != "C:" {
			note = "  Tip: another drive has more room for the AI models."
		}
		setText(a.ctl[idSpace], fmt.Sprintf("%.0f GB free on %s - about %.0f GB needed.%s", free,
			filepath.VolumeName(target), need, note))
	}
}

func (a *ui) browse() {
	bi := browseInfo{hwndOwner: a.hwnd, lpszTitle: u16("Choose where to install Vaanam (a \"Vaanam\" folder is made inside a folder that is not empty)"),
		ulFlags: 0x0001 | 0x0040 | 0x0010} // RETURNONLYFSDIRS | NEWDIALOGSTYLE | EDITBOX
	pidl, _, _ := pSHBrowseForFolder.Call(uintptr(unsafe.Pointer(&bi)))
	if pidl == 0 {
		return
	}
	defer pCoTaskMemFree.Call(pidl)
	buf := make([]uint16, 1024)
	if r, _, _ := pSHGetPathFromID.Call(pidl, uintptr(unsafe.Pointer(&buf[0]))); r == 0 {
		return
	}
	p := strings.TrimRight(syscall.UTF16ToString(buf), `\`)
	if len(p) <= 2 {
		p += `\Vaanam`
	} else if _, err := os.Stat(filepath.Join(p, "VERSION")); err != nil && !strings.EqualFold(filepath.Base(p), "Vaanam") {
		if entries, _ := os.ReadDir(p); len(entries) > 0 {
			p = filepath.Join(p, "Vaanam")
		}
	}
	setText(a.ctl[idFolder], p)
	for i, d := range a.drives {
		if strings.EqualFold(d, filepath.VolumeName(p)) {
			send(a.ctl[idDrive], cbSetCurSel, uintptr(i), 0)
		}
	}
	a.refresh()
}

func (a *ui) driveChanged() {
	i := int(send(a.ctl[idDrive], cbGetCurSel, 0, 0))
	if i < 0 || i >= len(a.drives) {
		return
	}
	cur := getText(a.ctl[idFolder])
	rest := `\Vaanam`
	if len(cur) > 2 && cur[1] == ':' {
		rest = cur[2:]
	}
	if !strings.HasPrefix(rest, `\`) {
		rest = `\` + rest
	}
	setText(a.ctl[idFolder], a.drives[i]+rest)
	a.refresh()
}

// ------------------------------------------------------------------ messages

const (
	wmLog  = wmApp + 1
	wmDone = wmApp + 2
)

var (
	logMu      sync.Mutex
	logPending []string
)

func (a *ui) logf(s string) {
	logMu.Lock()
	logPending = append(logPending, s)
	logMu.Unlock()
	pPostMessage.Call(a.hwnd, wmLog, 0, 0)
}

func (a *ui) flushLog() {
	logMu.Lock()
	lines := logPending
	logPending = nil
	logMu.Unlock()
	if len(lines) == 0 {
		return
	}
	h := a.ctl[idLog]
	send(h, emSetSel, ^uintptr(0), ^uintptr(0))
	send(h, emReplace, 0, up(strings.Join(lines, "\r\n")+"\r\n"))
}

func (a *ui) status(s string) { setText(a.ctl[idStatus], s) }
func (a *ui) progress(pct float64) {
	if pct > 100 {
		pct = 100
	}
	send(a.ctl[idProgress], pbmSetPos, uintptr(pct*10), 0)
}

func wndProc(hwnd uintptr, msg uint32, wParam, lParam uintptr) uintptr {
	a := app
	switch msg {
	case wmPaint:
		var ps paintStruct
		hdc, _, _ := pBeginPaint.Call(hwnd, uintptr(unsafe.Pointer(&ps)))
		var rc rect
		pGetClientRect.Call(hwnd, uintptr(unsafe.Pointer(&rc)))
		band := rect{0, 0, rc.right, a.px(86)}
		pFillRect.Call(hdc, uintptr(unsafe.Pointer(&band)), a.green)
		if a.icon != 0 {
			if a.bigIcon == 0 {
				a.bigIcon, _, _ = pLoadImage.Call(a.hInst, 1, 1, uintptr(a.px(56)), uintptr(a.px(56)), 0)
				if a.bigIcon == 0 {
					a.bigIcon = a.icon
				}
			}
			big := a.bigIcon
			pDrawIconEx.Call(hdc, uintptr(a.px(18)), uintptr(a.px(15)), big, uintptr(a.px(56)), uintptr(a.px(56)), 0, 0, 3)
		}
		pSetBkMode.Call(hdc, 1)
		old, _, _ := pSelectObject.Call(hdc, a.fontTitle)
		pSetTextColor.Call(hdc, rgb(242, 247, 252))
		t := rect{a.px(88), a.px(12), rc.right, a.px(52)}
		pDrawText.Call(hdc, up("Vaanam"), ^uintptr(0), uintptr(unsafe.Pointer(&t)), 0x20)
		pSelectObject.Call(hdc, a.font)
		pSetTextColor.Call(hdc, rgb(124, 200, 255))
		ver := "\u0bb5\u0bbe\u0ba9\u0bae\u0bcd  -  wildlife RAW photo sorter"
		if a.rel != nil {
			ver += "  -  version " + a.rel.version
		}
		t = rect{a.px(90), a.px(54), rc.right, a.px(80)}
		pDrawText.Call(hdc, up(ver), ^uintptr(0), uintptr(unsafe.Pointer(&t)), 0x20)
		pSelectObject.Call(hdc, old)
		pEndPaint.Call(hwnd, uintptr(unsafe.Pointer(&ps)))
		return 0
	case wmCtlColorStatic, wmCtlColorBtn:
		pSetBkMode.Call(wParam, 1)
		return a.white
	case wmLog:
		a.flushLog()
		return 0
	case wmDone:
		a.flushLog()
		a.mu.Lock()
		err := a.finishErr
		a.mu.Unlock()
		a.finished(err)
		return 0
	case wmCommand:
		id, code := int(wParam&0xFFFF), int((wParam>>16)&0xFFFF)
		switch {
		case id == idBrowse && code == bnClicked:
			a.browse()
		case id == idDrive && code == cbnSelChange:
			a.driveChanged()
		case id == idFolder && code == enChange:
			a.refresh()
		case (id == idHybrid || id == idOnline || id == idImport) && code == bnClicked:
			a.refresh()
		case id == idInstall && code == bnClicked:
			a.installClicked()
		case id == idCancel && code == bnClicked:
			a.cancelClicked()
		}
		return 0
	case wmClose:
		if a.busy {
			a.cancelClicked()
			return 0
		}
		pDestroyWindow.Call(hwnd)
		return 0
	case wmDestroy:
		pPostQuitMessage.Call(0)
		return 0
	}
	r, _, _ := pDefWindowProc.Call(hwnd, uintptr(msg), wParam, lParam)
	return r
}

// ------------------------------------------------------------------ installing

func (a *ui) installClicked() {
	if a.done {
		a.launch()
		return
	}
	target := strings.TrimRight(strings.TrimSpace(getText(a.ctl[idFolder])), `\`)
	if len(target) < 3 || target[1] != ':' {
		msgBox(a.hwnd, "Please choose a full folder path such as D:\\Vaanam.", "Vaanam Setup", mbOK|mbIconInfo)
		return
	}
	if freeGB(target) < 0 {
		msgBox(a.hwnd, "Drive "+filepath.VolumeName(target)+" was not found.", "Vaanam Setup", mbOK|mbIconError)
		return
	}
	if len(target) == 3 {
		target += "Vaanam"
	}
	opts := installOptions{
		target:  target,
		mode:    map[bool]string{true: "online", false: "hybrid"}[checked(a.ctl[idOnline])],
		models:  checked(a.ctl[idModels]),
		desktop: checked(a.ctl[idDesktop]),
	}
	if a.existing != nil && !strings.EqualFold(filepath.Clean(target), filepath.Clean(a.existing.path)) && checked(a.ctl[idImport]) {
		opts.importFrom = a.existing.path
	}
	if opts.mode == "online" {
		opts.models = false
	}
	a.busy = true
	a.target = target
	for _, id := range []int{idDrive, idFolder, idBrowse, idHybrid, idOnline, idModels, idDesktop, idImport, idInstall} {
		enable(a.ctl[id], false)
	}
	a.status("Installing...")
	go func() {
		err := a.install(opts)
		a.mu.Lock()
		a.finishErr = err
		a.mu.Unlock()
		pPostMessage.Call(a.hwnd, wmLog, 0, 0)
		pPostMessage.Call(a.hwnd, wmDone, 0, 0) // the result is shown by the window's own thread
	}()
}

func (a *ui) cancelClicked() {
	if !a.busy {
		pDestroyWindow.Call(a.hwnd)
		return
	}
	if msgBox(a.hwnd, "Stop the installation? You can run Vaanam Setup again later to finish it.",
		"Vaanam Setup", mbYesNo|mbIconQ) != idYes {
		return
	}
	a.mu.Lock()
	a.cancelled = true
	if a.cmd != nil && a.cmd.Process != nil {
		exec.Command("taskkill", "/T", "/F", "/PID", fmt.Sprint(a.cmd.Process.Pid)).Run()
	}
	a.mu.Unlock()
}

func (a *ui) finished(err error) {
	a.busy = false
	if err != nil {
		a.status("Installation stopped: " + err.Error())
		a.logf("ERROR: " + err.Error())
		enable(a.ctl[idInstall], true)
		for _, id := range []int{idDrive, idFolder, idBrowse, idHybrid, idOnline, idDesktop} {
			enable(a.ctl[id], true)
		}
		a.refresh()
		msgBox(a.hwnd, "The installation stopped:\n\n"+err.Error()+"\n\nThe log in the window shows the details. "+
			"Fix the problem and press Install again - finished steps are not repeated.", "Vaanam Setup", mbOK|mbIconError)
		return
	}
	a.done = true
	a.progress(100)
	a.status("Vaanam is installed in " + a.target + ".")
	setText(a.ctl[idInstall], "Start Vaanam")
	enable(a.ctl[idInstall], true)
	setText(a.ctl[idCancel], "Close")
	enable(a.ctl[idCancel], true)
}

func (a *ui) launch() {
	exe := filepath.Join(a.target, ".venv", "Scripts", "pythonw.exe")
	pShellExecute.Call(a.hwnd, up("open"), up(exe), up("-m wildsort"), up(a.target), 1)
	pDestroyWindow.Call(a.hwnd)
}

type installOptions struct {
	target, mode, importFrom string
	models, desktop          bool
}

func (a *ui) stopped() bool {
	a.mu.Lock()
	defer a.mu.Unlock()
	return a.cancelled
}

func (a *ui) install(o installOptions) error {
	if a.rel == nil {
		return a.relErr
	}
	a.progress(1)
	a.logf(fmt.Sprintf("Vaanam %s -> %s (%s installation)", a.rel.version, o.target, o.mode))
	if err := a.rel.extract(o.target, a.logf); err != nil {
		return err
	}
	a.progress(4)
	if o.importFrom != "" {
		a.status("Bringing settings, life list and AI models from " + o.importFrom + " ...")
		n, err := copyTree(filepath.Join(o.importFrom, "user_data"), filepath.Join(o.target, "user_data"),
			func(rel string) bool { return rel == "cache" || strings.HasPrefix(rel, "cache/") }, a.logf)
		if err != nil {
			return fmt.Errorf("copying from the earlier installation: %v", err)
		}
		a.logf(fmt.Sprintf("Copied %d files from the earlier installation.", n))
	}
	if a.stopped() {
		return fmt.Errorf("stopped")
	}
	if err := a.ensurePython(o.target); err != nil {
		return err
	}
	a.progress(22)
	if a.stopped() {
		return fmt.Errorf("stopped")
	}
	args := []string{"/c", "setup.bat", "--" + o.mode, "--quiet"}
	if o.mode != "online" {
		if o.models {
			args = append(args, "--models")
		} else {
			args = append(args, "--no-models")
		}
	}
	if !o.desktop {
		args = append(args, "--no-desktop")
	}
	a.status("Installing Python packages (the offline AI is a large download - this can take 10-30 minutes) ...")
	return a.runSetup(o.target, args)
}

func (a *ui) ensurePython(target string) error {
	if _, err := os.Stat(filepath.Join(target, ".venv", "Scripts", "python.exe")); err == nil {
		a.logf("Python environment already present - kept.")
		return nil
	}
	if _, err := os.Stat(filepath.Join(target, "python", "python.exe")); err == nil {
		a.logf("Private Python already present - kept.")
		return nil
	}
	url := "https://www.nuget.org/api/v2/package/python/" + pythonVersion
	a.status("Downloading Python " + pythonVersion + " (about 14 MB) ...")
	a.logf("Downloading " + url)
	client := &http.Client{Timeout: 10 * time.Minute}
	resp, err := client.Get(url)
	if err != nil {
		return fmt.Errorf("could not download Python (check the internet connection): %v", err)
	}
	defer resp.Body.Close()
	if resp.StatusCode != 200 {
		return fmt.Errorf("could not download Python: HTTP %d", resp.StatusCode)
	}
	var buf []byte
	total := resp.ContentLength
	chunk := make([]byte, 256*1024)
	for {
		n, err := resp.Body.Read(chunk)
		buf = append(buf, chunk[:n]...)
		if total > 0 {
			a.progress(5 + 15*float64(len(buf))/float64(total))
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return fmt.Errorf("Python download interrupted: %v", err)
		}
		if a.stopped() {
			return fmt.Errorf("stopped")
		}
	}
	a.logf(fmt.Sprintf("Downloaded %.1f MB; unpacking ...", float64(len(buf))/(1<<20)))
	if err := pythonTools(buf, filepath.Join(target, "python")); err != nil {
		return err
	}
	a.logf("Private Python ready in " + filepath.Join(target, "python"))
	return nil
}

func (a *ui) runSetup(target string, args []string) error {
	cmd := exec.Command(os.Getenv("ComSpec"), args...)
	if cmd.Path == "" {
		cmd = exec.Command("cmd.exe", args...)
	}
	cmd.Dir = target
	cmd.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: 0x08000000} // CREATE_NO_WINDOW
	cmd.Env = append(os.Environ(), "PYTHONUNBUFFERED=1", "PIP_PROGRESS_BAR=off", "VANAM_SETUP_GUI=1")
	out, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	cmd.Stderr = cmd.Stdout
	if err := cmd.Start(); err != nil {
		return fmt.Errorf("could not start setup: %v", err)
	}
	a.mu.Lock()
	a.cmd = cmd
	a.mu.Unlock()
	base, next, pct := 22.0, 30.0, 22.0
	lastErr := ""
	var lastStatus time.Time
	handle := func(line string, progressOnly bool) {
		line = strings.TrimRight(line, " \t")
		if strings.TrimSpace(line) == "" {
			return
		}
		if progressOnly { // download bars (carriage returns): show in the status line, not the log
			if time.Since(lastStatus) > 300*time.Millisecond {
				lastStatus = time.Now()
				a.status(strings.TrimSpace(line))
			}
			return
		}
		a.logf(line)
		if p, ok := stageFor(line); ok {
			base = float64(p)
			next = map[int]float64{22: 30, 30: 62, 62: 80, 80: 86, 86: 99}[p]
			pct = base
			a.status(strings.TrimSpace(line))
		} else if pct < next-0.5 {
			pct += (next - pct) * 0.02 // creep forward with every line of output
		}
		a.progress(pct)
		low := strings.ToLower(line)
		if strings.Contains(low, "error") || strings.Contains(low, "failed") {
			lastErr = strings.TrimSpace(line)
		}
	}
	rd := bufio.NewReaderSize(out, 64*1024)
	var cur []byte
	for {
		b, err := rd.ReadByte()
		if err != nil {
			handle(string(cur), false)
			break
		}
		switch b {
		case '\n':
			handle(string(cur), false)
			cur = cur[:0]
		case '\r':
			if nb, e := rd.Peek(1); e == nil && nb[0] == '\n' {
				continue // CRLF: the \n ends the line
			}
			handle(string(cur), true)
			cur = cur[:0]
		default:
			if len(cur) < 4096 {
				cur = append(cur, b)
			}
		}
	}
	err = cmd.Wait()
	a.mu.Lock()
	a.cmd = nil
	a.mu.Unlock()
	if a.stopped() {
		return fmt.Errorf("stopped")
	}
	if err != nil {
		if lastErr == "" {
			lastErr = err.Error()
		}
		return fmt.Errorf("setup did not finish (%s)", lastErr)
	}
	if _, err := os.Stat(filepath.Join(target, ".venv", "Scripts", "pythonw.exe")); err != nil {
		return fmt.Errorf("setup finished but Vaanam's Python environment is missing")
	}
	return nil
}
