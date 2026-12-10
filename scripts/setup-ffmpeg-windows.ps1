# Install the Windows tools used by the capture and broadcast probes.
[CmdletBinding()]
param(
    [string]$InstallRoot = $env:RUNNER_TEMP,
    [string]$PathFile = $env:GITHUB_PATH
)

$ErrorActionPreference = 'Stop'
if (-not $InstallRoot -or -not $PathFile) {
    throw 'InstallRoot and PathFile must be set.'
}

$version = '9.1'
$package = "ffmpeg-$version-essentials_build"
$url = "https://github.com/GyanD/codexffmpeg/releases/download/$version/$package.zip"
$expectedDigest = 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' # pragma: allowlist secret (public release SHA-256)
$archive = Join-Path $InstallRoot "$package.zip"
Invoke-WebRequest -Uri $url -OutFile $archive
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expectedDigest) {
    throw "Invalid digest for $package."
}

Expand-Archive -LiteralPath $archive -DestinationPath $InstallRoot -Force
$bin = Join-Path $InstallRoot "$package/bin"
foreach ($tool in 'ffmpeg', 'ffprobe') {
    & (Join-Path $bin "$tool.exe") -version
    if ($LASTEXITCODE -ne 0) { throw "$tool failed its version check." }
}
Add-Content -LiteralPath $PathFile -Encoding utf8 -Value $bin
