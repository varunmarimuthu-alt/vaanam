# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
# Vaanam install manager (Windows PowerShell 5.1 + WinForms; nothing to install first).
# Collects: install folder, installation type, shortcuts, models, upgrade of an earlier WildSort / Vaanam,
# then runs install.bat with those options in its own window (so every step stays visible).
param([switch]$NoGui)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$Src = Split-Path -Parent $PSScriptRoot
$Version = (Get-Content -LiteralPath (Join-Path $Src 'VERSION') -TotalCount 1).Trim()

# Files from a downloaded zip carry the "came from the internet" mark: clear it so Windows does not
# stop each script with a security prompt (the release check below still verifies every file).
try { Get-ChildItem -LiteralPath $Src -Recurse -File | Unblock-File -ErrorAction SilentlyContinue } catch { }

# ------------------------------------------------------------------ facts about this PC
function Get-Existing {
    foreach ($name in 'Vaanam', 'WildSort') {
        $k = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$name"
        if (Test-Path $k) {
            $loc = (Get-ItemProperty $k).InstallLocation
            if ($loc -and (Test-Path -LiteralPath (Join-Path $loc 'VERSION'))) {
                $ver = (Get-Content -LiteralPath (Join-Path $loc 'VERSION') -TotalCount 1).Trim()
                $mode = ''
                $mf = Join-Path $loc 'user_data\install_mode.txt'
                if (Test-Path -LiteralPath $mf) { $mode = (Get-Content -LiteralPath $mf -TotalCount 1).Trim() }
                $models = Test-Path -LiteralPath (Join-Path $loc 'user_data\models\.ready-0.2')
                return [pscustomobject]@{ Name = $name; Path = $loc; Version = $ver; Mode = $mode; Models = $models }
            }
        }
    }
    return $null
}

function Get-BestDrive {
    try {
        $d = Get-CimInstance Win32_LogicalDisk -Filter 'DriveType=3' | Where-Object { $_.DeviceID -ne 'C:' } |
             Sort-Object FreeSpace -Descending | Select-Object -First 1
    } catch { $d = $null }
    if ($d) { return $d.DeviceID } else { return 'C:' }
}

function Get-FreeGB([string]$path) {
    try {
        $root = [System.IO.Path]::GetPathRoot($path)
        if (-not $root) { return -1 }
        return [math]::Round((New-Object System.IO.DriveInfo($root)).AvailableFreeSpace / 1GB, 1)
    } catch { return -1 }
}

function Get-GpuText {
    try { $names = (Get-CimInstance Win32_VideoController).Name } catch { $names = @() }
    $all = ($names -join ' | ')
    if ($all -match 'NVIDIA') { return "Graphics: $(@($names | Where-Object { $_ -match 'NVIDIA' })[0]) - the AI will use it (CUDA, half precision)." }
    if ($all -match 'Intel' -and $all -match 'Arc') { return "Graphics: Intel Arc - the AI will use it (Intel GPU build)." }
    if ($names.Count -gt 0) { return "Graphics: $($names[0]) - the AI will run on the processor (no supported GPU)." }
    return 'Graphics: not detected - the AI will run on the processor.'
}

$existing = Get-Existing
$ErrorActionPreference = 'Continue'
$check = & powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot 'Verify-Release.ps1') -Root $Src
$checkOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = 'Stop'
$checkText = (($check | Out-String).Trim())

# ------------------------------------------------------------------ window
$green = [System.Drawing.Color]::FromArgb(16, 48, 31)
$gold = [System.Drawing.Color]::FromArgb(233, 185, 73)
$font = New-Object System.Drawing.Font('Segoe UI', 9.5)
$bold = New-Object System.Drawing.Font('Segoe UI', 10, [System.Drawing.FontStyle]::Bold)

$form = New-Object System.Windows.Forms.Form
$form.Text = "Install Vaanam $Version"
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.ClientSize = New-Object System.Drawing.Size(660, 700)
$form.Font = $font
$form.BackColor = [System.Drawing.Color]::White
$ico = Join-Path $Src 'assets\vaanam.ico'
if (Test-Path -LiteralPath $ico) { $form.Icon = New-Object System.Drawing.Icon($ico) }

$banner = New-Object System.Windows.Forms.PictureBox
$banner.Location = New-Object System.Drawing.Point(0, 0)
$banner.Size = New-Object System.Drawing.Size(660, 110)
$banner.BackColor = $green
$banner.SizeMode = 'Normal'
$bannerFile = Join-Path $Src 'assets\installer-banner.png'
if (Test-Path -LiteralPath $bannerFile) { $banner.Image = [System.Drawing.Image]::FromFile($bannerFile) }
$form.Controls.Add($banner)

$y = 122
function Add-Label([string]$text, [int]$top, [System.Drawing.Font]$f = $font, [int]$height = 20, [int]$left = 20, [int]$width = 620) {
    $l = New-Object System.Windows.Forms.Label
    $l.Text = $text
    $l.Font = $f
    $l.Location = New-Object System.Drawing.Point($left, $top)
    $l.Size = New-Object System.Drawing.Size($width, $height)
    $form.Controls.Add($l)
    return $l
}

# release check
$sigLabel = Add-Label '' $y $font 34
if ($checkOk) {
    $sigLabel.Text = [string][char]0x2714 + ' ' + ($checkText -replace '^\s*Release check:\s*', 'Signed release: ')
    $sigLabel.ForeColor = [System.Drawing.Color]::FromArgb(30, 110, 50)
} else {
    $sigLabel.Text = [string][char]0x2716 + ' ' + $checkText + '  Download Vaanam again.'
    $sigLabel.ForeColor = [System.Drawing.Color]::FromArgb(180, 30, 30)
}
$y += 40

# existing installation
$rbUpdate = $null; $rbNew = $null; $cbImport = $null
if ($existing) {
    $label = if ($existing.Name -eq 'WildSort') { "WildSort $($existing.Version) (Vaanam's earlier name)" } else { "Vaanam $($existing.Version)" }
    Add-Label 'Existing installation' $y $bold | Out-Null
    $y += 24
    Add-Label "$label is installed in $($existing.Path)" $y | Out-Null
    $y += 24
    $rbUpdate = New-Object System.Windows.Forms.RadioButton
    $rbUpdate.Text = 'Update it in place - keeps settings, life list and downloaded AI models (recommended)'
    $rbUpdate.Location = New-Object System.Drawing.Point(30, $y); $rbUpdate.Size = New-Object System.Drawing.Size(610, 22)
    $rbUpdate.Checked = $true
    $form.Controls.Add($rbUpdate)
    $y += 24
    $rbNew = New-Object System.Windows.Forms.RadioButton
    $rbNew.Text = 'Install a new copy in the folder below'
    $rbNew.Location = New-Object System.Drawing.Point(30, $y); $rbNew.Size = New-Object System.Drawing.Size(610, 22)
    $form.Controls.Add($rbNew)
    $y += 24
    $cbImport = New-Object System.Windows.Forms.CheckBox
    $cbImport.Text = 'Bring settings, life list and AI models from it' + $(if ($existing.Models) { ' (saves a 5 GB download)' } else { '' })
    $cbImport.Location = New-Object System.Drawing.Point(50, $y); $cbImport.Size = New-Object System.Drawing.Size(590, 22)
    $cbImport.Checked = $true
    $form.Controls.Add($cbImport)
    $y += 32
}

# folder
Add-Label 'Install folder' $y $bold | Out-Null
$y += 24
$tbFolder = New-Object System.Windows.Forms.TextBox
$tbFolder.Location = New-Object System.Drawing.Point(20, $y); $tbFolder.Size = New-Object System.Drawing.Size(510, 24)
$tbFolder.Text = (Get-BestDrive) + '\Vaanam'
$form.Controls.Add($tbFolder)
$btnBrowse = New-Object System.Windows.Forms.Button
$btnBrowse.Text = 'Browse...'
$btnBrowse.Location = New-Object System.Drawing.Point(540, ($y - 1)); $btnBrowse.Size = New-Object System.Drawing.Size(100, 27)
$form.Controls.Add($btnBrowse)
$y += 30
$spaceLabel = Add-Label '' $y $font 20
$y += 30

# installation type
Add-Label 'Installation type' $y $bold | Out-Null
$y += 24
$types = @(
    @{ Key = 'hybrid';  Text = 'Hybrid (recommended) - offline AI on this PC + cloud AI when you add a key';                Gb = 12 },
    @{ Key = 'online';  Text = 'Online only - cloud AI (Gemini / Claude) only; small and quick, needs internet and a key';    Gb = 1 }
)
$typeButtons = @{}
foreach ($t in $types) {
    $rb = New-Object System.Windows.Forms.RadioButton
    $rb.Text = $t.Text
    $rb.Location = New-Object System.Drawing.Point(30, $y); $rb.Size = New-Object System.Drawing.Size(610, 22)
    $form.Controls.Add($rb)
    $typeButtons[$t.Key] = $rb
    $y += 24
}
$typeButtons['hybrid'].Checked = $true
if ($existing -and $existing.Mode) {
    $m = $existing.Mode.ToLower(); if ($m -eq 'full') { $m = 'hybrid' }
    if ($m -eq 'offline') { $m = 'hybrid' }
    if ($typeButtons.ContainsKey($m)) { $typeButtons[$m].Checked = $true }
}
$sizeNote = Add-Label 'Hybrid: about 12 GB (AI models about 5 GB). Online only: about 0.6 GB.' $y $font 20
$sizeNote.ForeColor = [System.Drawing.Color]::DimGray
$y += 22
$gpuLabel = Add-Label (Get-GpuText) $y $font 20
$gpuLabel.ForeColor = [System.Drawing.Color]::DimGray
$y += 32

# options
Add-Label 'Options' $y $bold | Out-Null
$y += 24
$cbDesktop = New-Object System.Windows.Forms.CheckBox
$cbDesktop.Text = 'Desktop shortcut (Start-menu entries are always created)'
$cbDesktop.Location = New-Object System.Drawing.Point(30, $y); $cbDesktop.Size = New-Object System.Drawing.Size(610, 22)
$cbDesktop.Checked = $true
$form.Controls.Add($cbDesktop)
$y += 24
$cbModels = New-Object System.Windows.Forms.CheckBox
$cbModels.Text = 'Download the offline AI models now (about 5 GB; otherwise on first use)'
$cbModels.Location = New-Object System.Drawing.Point(30, $y); $cbModels.Size = New-Object System.Drawing.Size(610, 22)
$cbModels.Checked = $true
$form.Controls.Add($cbModels)
$y += 24
$cbPython = New-Object System.Windows.Forms.CheckBox
$cbPython.Text = 'Private copy of Python inside the install folder (recommended: nothing goes on C:)'
$cbPython.Location = New-Object System.Drawing.Point(30, $y); $cbPython.Size = New-Object System.Drawing.Size(610, 22)
$cbPython.Checked = $true
$form.Controls.Add($cbPython)
$y += 36

$status = Add-Label '' $y $font 40
$status.ForeColor = [System.Drawing.Color]::DimGray

$btnInstall = New-Object System.Windows.Forms.Button
$btnInstall.Text = 'Install'
$btnInstall.Size = New-Object System.Drawing.Size(120, 34)
$btnInstall.Location = New-Object System.Drawing.Point(390, 650)
$btnInstall.BackColor = $green; $btnInstall.ForeColor = $gold; $btnInstall.FlatStyle = 'Flat'
$btnInstall.Font = $bold
$btnInstall.Enabled = $checkOk
$form.Controls.Add($btnInstall)
$btnCancel = New-Object System.Windows.Forms.Button
$btnCancel.Text = 'Cancel'
$btnCancel.Size = New-Object System.Drawing.Size(120, 34)
$btnCancel.Location = New-Object System.Drawing.Point(520, 650)
$form.Controls.Add($btnCancel)
$form.AcceptButton = $btnInstall
$form.CancelButton = $btnCancel

# ------------------------------------------------------------------ behaviour
function Get-Mode { foreach ($k in $typeButtons.Keys) { if ($typeButtons[$k].Checked) { return $k } }; return 'hybrid' }

function Get-Target {
    if ($rbUpdate -and $rbUpdate.Checked) { return $existing.Path }
    return $tbFolder.Text.Trim().TrimEnd('\')
}

function Update-State {
    $updating = ($rbUpdate -and $rbUpdate.Checked)
    $tbFolder.Enabled = -not $updating
    $btnBrowse.Enabled = -not $updating
    if ($cbImport) { $cbImport.Enabled = -not $updating }
    $mode = Get-Mode
    $cbModels.Enabled = ($mode -ne 'online')
    if ($existing -and $existing.Models -and ($updating -or ($cbImport -and $cbImport.Checked))) {
        $cbModels.Text = 'Offline AI models: already downloaded - nothing to fetch'
        $cbModels.Enabled = $false
    } else {
        $cbModels.Text = 'Download the offline AI models now (about 5 GB; otherwise on first use)'
    }
    $target = Get-Target
    $free = Get-FreeGB $target
    $need = if ($mode -eq 'online') { 1 } else { 12 }
    if ($existing -and $existing.Models -and ($updating -or ($cbImport -and $cbImport.Checked))) { $need = [math]::Max(1, $need - 5) }
    if ($free -lt 0) {
        $spaceLabel.Text = 'Choose a folder on a drive of this PC, e.g. D:\Vaanam'
        $spaceLabel.ForeColor = [System.Drawing.Color]::FromArgb(180, 30, 30)
    } else {
        $drive = [System.IO.Path]::GetPathRoot($target).TrimEnd('\')
        $txt = "$free GB free on $drive - about $need GB needed."
        if ($drive -ieq 'C:' -and (Get-BestDrive) -ne 'C:') { $txt += '  Tip: another drive has more room for the AI models.' }
        $spaceLabel.Text = $txt
        $spaceLabel.ForeColor = $(if ($free -lt $need) { [System.Drawing.Color]::FromArgb(180, 30, 30) } else { [System.Drawing.Color]::DimGray })
    }
}

$btnBrowse.Add_Click({
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = 'Choose where to install Vaanam (a "Vaanam" folder is created inside a folder that is not empty)'
    $dlg.ShowNewFolderButton = $true
    if (Test-Path -LiteralPath $tbFolder.Text) { $dlg.SelectedPath = $tbFolder.Text }
    if ($dlg.ShowDialog($form) -eq [System.Windows.Forms.DialogResult]::OK) {
        $p = $dlg.SelectedPath.TrimEnd('\')
        $isEmpty = -not (Get-ChildItem -LiteralPath $p -Force -ErrorAction SilentlyContinue | Select-Object -First 1)
        $isVaanam = Test-Path -LiteralPath (Join-Path $p 'VERSION')
        if ($p.Length -le 3) { $p = $p + '\Vaanam' } elseif (-not $isEmpty -and -not $isVaanam -and -not ($p -match '\\Vaanam$')) { $p = $p + '\Vaanam' }
        $tbFolder.Text = $p
    }
})
$tbFolder.Add_TextChanged({ Update-State })
foreach ($rb in $typeButtons.Values) { $rb.Add_CheckedChanged({ Update-State }) }
if ($rbUpdate) { $rbUpdate.Add_CheckedChanged({ Update-State }); $rbNew.Add_CheckedChanged({ Update-State }) }
if ($cbImport) { $cbImport.Add_CheckedChanged({ Update-State }) }
$btnCancel.Add_Click({ $form.Close() })

$script:proc = $null
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 700
$timer.Add_Tick({
    if ($script:proc -and $script:proc.HasExited) {
        $timer.Stop()
        $code = $script:proc.ExitCode
        $target = Get-Target
        $app = Join-Path $target '.venv\Scripts\pythonw.exe'
        if ($code -eq 0 -and (Test-Path -LiteralPath $app)) {
            $status.Text = "Vaanam is installed in $target."
            $r = [System.Windows.Forms.MessageBox]::Show($form, "Vaanam $Version is installed in`n$target`n`nStart Vaanam now?",
                    'Vaanam', [System.Windows.Forms.MessageBoxButtons]::YesNo, [System.Windows.Forms.MessageBoxIcon]::Information)
            if ($r -eq [System.Windows.Forms.DialogResult]::Yes) {
                Start-Process -FilePath $app -ArgumentList '-m', 'wildsort' -WorkingDirectory $target
            }
            $form.Close()
        } else {
            $status.Text = "Installation stopped (code $code). The setup window shows what went wrong; fix it and press Install again."
            $status.ForeColor = [System.Drawing.Color]::FromArgb(180, 30, 30)
            $btnInstall.Enabled = $true; $btnCancel.Enabled = $true
        }
    }
})

$btnInstall.Add_Click({
    $target = Get-Target
    if (-not $target -or $target.Length -lt 3 -or $target[1] -ne ':') {
        [System.Windows.Forms.MessageBox]::Show($form, 'Please choose a full folder path such as D:\Vaanam.', 'Vaanam') | Out-Null
        return
    }
    if (-not (Test-Path -LiteralPath ([System.IO.Path]::GetPathRoot($target)))) {
        [System.Windows.Forms.MessageBox]::Show($form, "Drive $([System.IO.Path]::GetPathRoot($target)) was not found.", 'Vaanam') | Out-Null
        return
    }
    $mode = Get-Mode
    $a = @('--target', "`"$target`"", '--mode', $mode, '--quiet')
    $a += @('--python', $(if ($cbPython.Checked) { 'yes' } else { 'no' }))
    if ($mode -ne 'online') { $a += @('--models', $(if ($cbModels.Checked -and $cbModels.Enabled) { 'yes' } else { 'no' })) }
    if (-not $cbDesktop.Checked) { $a += '--no-desktop' }
    if ($existing -and $rbNew -and $rbNew.Checked -and $cbImport.Checked) { $a += @('--import', "`"$($existing.Path)`"") }
    $bat = Join-Path $Src 'install.bat'
    $cmdLine = '/c ""' + $bat + '" ' + ($a -join ' ') + '"'
    $btnInstall.Enabled = $false; $btnCancel.Enabled = $false
    $status.Text = 'Installing... progress is shown in the setup window. The first installation takes 10-30 minutes.'
    $script:proc = Start-Process -FilePath $env:ComSpec -ArgumentList $cmdLine -WorkingDirectory $Src -PassThru
    $timer.Start()
})

Update-State
[void]$form.ShowDialog()
exit 0
