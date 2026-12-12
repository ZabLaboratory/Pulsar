#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$Ref,
    [Parameter(Mandatory = $true)][string]$Enc,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Tag,
    [string]$OutDir = "metrics",
    [double]$EncodeFps = 0,
    [string]$VmafModel = "",
    [string]$ResultsJson = "results_pc_windows.json"
)
$ErrorActionPreference = "Stop"
$Takes = @(300, 600)
$TextCrop = "crop=750:125:60:255"

if (-not (Test-Path $Ref)) { throw "Missing reference $Ref" }
if (-not (Test-Path $Enc)) { throw "Missing recording $Enc" }
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

function Get-PsnrStats {
    param([string]$FilterComplex, [string]$LogPath)
    if (Test-Path $LogPath) { Remove-Item $LogPath -Force }
    ffmpeg -nostdin -y -v error -i $Ref -i $Enc -filter_complex $FilterComplex -f null -
    if ($LASTEXITCODE) { throw 'PSNR failed' }
    $values = @()
    if (Test-Path $LogPath) {
        foreach ($line in (Get-Content $LogPath)) {
            if ($line -match 'n:(\d+).*psnr_y:([\d.]+)') {
                $values += [PSCustomObject]@{ N = [int]$Matches[1]; Psnr = [double]$Matches[2] }
            }
        }
    }
    if (!$values.Count) { throw 'No finite PSNR samples' }
    $avg = [math]::Round(($values | Measure-Object -Property Psnr -Average).Average, 2)
    $after = @{}
    foreach ($t in $Takes) {
        $sel = $values | Where-Object { $_.N -ge ($t + 1) -and $_.N -le ($t + 10) }
        if ($sel.Count -gt 0) { $after["$t"] = [math]::Round(($sel | Measure-Object -Property Psnr -Average).Average, 2) }
    }
    return [PSCustomObject]@{ Avg = $avg; AfterTake = $after }
}

# Compare every frame. FFmpeg would otherwise repeat the shorter input.
. (Join-Path $PSScriptRoot "read-keyframes.ps1")
$video = Read-VideoFrames $Enc
if ($video.Count -ne (Read-VideoFrames $Ref).Count) { throw 'Frame count mismatch' }
$duration = ffprobe -v error -show_entries format=duration -of default=nw=1:nk=1 -i $Enc
if ($LASTEXITCODE -or [double]$duration -le 0) { throw 'Missing video duration' }
$sizeBytes = (Get-Item -LiteralPath $Enc).Length
$bitrateKbps = [math]::Round($sizeBytes * 8 / [double]$duration / 1000, 1)
$keyframes = @($video.Keys)
$keyframes | Set-Content -Path "$OutDir/keyframes_$Tag.txt" -Encoding ascii
$graphDir = $OutDir.Replace('\','/').Replace(':','\:')
$psnrFull = Get-PsnrStats -FilterComplex "[0:v][1:v]psnr=stats_file='$graphDir/psnr_${Tag}_full.log'" -LogPath "$OutDir/psnr_${Tag}_full.log"
$psnrText = Get-PsnrStats -FilterComplex "[0:v]$TextCrop[r];[1:v]$TextCrop[e];[r][e]psnr=stats_file='$graphDir/psnr_${Tag}_text.log'" -LogPath "$OutDir/psnr_${Tag}_text.log"

ffmpeg -nostdin -y -v error -i $Ref -i $Enc -filter_complex "[0:v][1:v]ssim=stats_file='$graphDir/ssim_$Tag.log'" -f null -
if ($LASTEXITCODE) { throw 'SSIM failed' }
$samples = @(foreach ($line in (Get-Content -LiteralPath "$OutDir/ssim_$Tag.log")) {
    if ($line -match 'All:([-\d.]+)') { [double]$Matches[1] }
})
if ($samples.Count -ne $video.Count) { throw 'Incomplete SSIM results' }
$ssimAll = [Math]::Round(($samples | Measure-Object -Average).Average,6)

$vmafMean = $null
$vmafMin = $null
if ($VmafModel) {
    if (!(Test-Path -LiteralPath $VmafModel)) { throw "Missing VMAF model $VmafModel" }
    $modelEsc = $VmafModel.Replace('\','/').Replace(':','\:')
    $lavfi = "[0:v][1:v]libvmaf=model=path='$modelEsc':log_fmt=json:log_path='$graphDir/vmaf_$Tag.json'"
    ffmpeg -nostdin -y -v error -i $Enc -i $Ref -filter_complex $lavfi -f null -
    if ($LASTEXITCODE) { throw 'VMAF failed. Check filter support and model.' }
    $scores = (Get-Content -LiteralPath "$OutDir/vmaf_$Tag.json" -Raw | ConvertFrom-Json).pooled_metrics.vmaf
    if ($null -eq $scores.mean -or $null -eq $scores.min) { throw 'Incomplete VMAF results' }
    $vmafMean = [math]::Round([double]$scores.mean,2)
    $vmafMin = [math]::Round([double]$scores.min,2)
}

$result = [PSCustomObject]@{
    bitrate_kbps          = $bitrateKbps
    size_kb               = [math]::Round($sizeBytes / 1024, 1)
    encode_fps            = $EncodeFps
    psnr_avg              = $psnrFull.Avg
    ssim_all              = $ssimAll
    psnr_text_band        = $psnrText.Avg
    psnr_text_after_take  = $psnrText.AfterTake
    psnr_after_take       = $psnrFull.AfterTake
    keyframes             = $keyframes
    vmaf_mean             = $vmafMean
    vmaf_min              = $vmafMin
}
if ($VmafModel -eq "") { $result.PSObject.Properties.Remove("vmaf_mean"); $result.PSObject.Properties.Remove("vmaf_min") }

# Replace measurements by tag.
$store = [PSCustomObject]@{}
if (Test-Path $ResultsJson) {
    $store = Get-Content $ResultsJson -Raw | ConvertFrom-Json
}
$store | Add-Member -NotePropertyName $Tag -NotePropertyValue $result -Force
$store | ConvertTo-Json -Depth 5 | Out-File -FilePath $ResultsJson -Encoding utf8

$result | ConvertTo-Json -Depth 5
Write-Host "OK $Tag - $bitrateKbps kbps, PSNR $($psnrFull.Avg) dB, text $($psnrText.Avg) dB, keyframes $($keyframes -join ',')"
