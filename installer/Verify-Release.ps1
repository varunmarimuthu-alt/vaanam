# Vaanam (c) 2026 Varun Marimuthu - free software under the GNU GPL v3 or later, no warranty (see LICENSE). SPDX-License-Identifier: GPL-3.0-or-later
# Vaanam release check: is every file exactly as published?
# installer\release.manifest lists a SHA-256 for every file of the release and is signed with the
# Vaanam release key (RSA-3072, SHA-256). This script checks the signature with the public key below,
# then checks every file. Exit code 0 = all good, 1 = damaged or changed, 2 = no manifest.
param([string]$Root = '', [switch]$Quiet)
if (-not $Root) { $Root = Split-Path -Parent $PSScriptRoot }
$Root = $Root.TrimEnd('\')

$PublicModulus  = 'u1hek2mvyofRoAsj9sPhbzyZTpHcpnqLKLnlFJZt8xgiZDWPUbqS7VvDvEh6ZQK+DQLjZgyIOtw9B8SwhdIvZofo4WxzMdczy2XMptnW7gqq9PU1qqF8MjhSGKoHGBIglyXuVJHAmvMFydlShMCx3Ta1uEO6H7rCYA7NeJC4aldjdcW9Qx8bRUVKzjwoGz5NQQeOF0D0GcLS0jrHgmwEUUHXC/pj0H46N2dttTZiQ0OVa72FwUUlTa/wDBMQH0IcsNAWS3CcPJz6CcVW1i9jzM8RLS0NfcaiDwtSgI3MAnt4TsVZYqlcDa0691tEu8mvgrxnZxUsDGUnKb63KC29EZifVIwjMiu4P7vp8MEWsf/UblTyCw9G3dDAJsuFAbgF4i3fWXXqlxhGp9od9HQohSviEHL/jvmtvIoBG5ASXpwJCkredCsmuHeC7rBmXIJ9cYz4qx8sVOYnvVzk+M4/P/D8qvCsIlU2CSrzdk2O4bBM6Pnxehp5dbZoMH09qi45'
$PublicExponent = 'AQAB'
$Fingerprint    = '8651 4316 0DE0 E85F CB2B F8EF 8DE3 3B08'

function Say($text) { if (-not $Quiet) { Write-Host $text } }

$manifest = Join-Path $Root 'installer\release.manifest'
$sigFile  = Join-Path $Root 'installer\release.manifest.sig'
if (-not (Test-Path -LiteralPath $manifest) -or -not (Test-Path -LiteralPath $sigFile)) {
    Say ' Release check: no signed file list found.'
    exit 2
}
$bytes = [System.IO.File]::ReadAllBytes($manifest)
$sig = [Convert]::FromBase64String(([System.IO.File]::ReadAllText($sigFile)).Trim())
$params = New-Object System.Security.Cryptography.RSAParameters
$params.Modulus = [Convert]::FromBase64String($PublicModulus)
$params.Exponent = [Convert]::FromBase64String($PublicExponent)
$ok = $false
try {
    $rsa = New-Object System.Security.Cryptography.RSACng
    $rsa.ImportParameters($params)
    $ok = $rsa.VerifyData($bytes, $sig, [System.Security.Cryptography.HashAlgorithmName]::SHA256,
                          [System.Security.Cryptography.RSASignaturePadding]::Pkcs1)
} catch {
    $csp = New-Object System.Security.Cryptography.RSACryptoServiceProvider
    $csp.ImportParameters($params)
    $ok = $csp.VerifyData($bytes, 'SHA256', $sig)
}
if (-not $ok) {
    Say ' Release check FAILED: the file list does not carry a valid Vaanam signature.'
    exit 1
}
$bad = @()
$count = 0
foreach ($line in [System.Text.Encoding]::UTF8.GetString($bytes) -split "`n") {
    $line = $line.TrimEnd("`r")
    if (-not $line -or $line.StartsWith('#')) { continue }
    $parts = $line.Split("`t", 2)
    if ($parts.Count -ne 2) { continue }
    $want = $parts[0].ToUpperInvariant()
    $path = Join-Path $Root ($parts[1] -replace '/', '\')
    $count++
    if (-not (Test-Path -LiteralPath $path)) { $bad += "missing: $($parts[1])"; continue }
    $have = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash
    if ($have -ne $want) { $bad += "changed: $($parts[1])" }
}
if ($bad.Count -gt 0) {
    Say (' Release check FAILED: ' + $bad.Count + ' of ' + $count + ' files differ from the signed list:')
    $bad | Select-Object -First 15 | ForEach-Object { Say ('    ' + $_) }
    exit 1
}
Say (' Release check: signature valid (Vaanam release key ' + $Fingerprint + '), ' + $count + ' files verified.')
exit 0
