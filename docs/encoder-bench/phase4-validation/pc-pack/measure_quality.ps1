# measure_quality.ps1 — Mesures qualité d'un encode du bench Pulsar.
# Méthode : PSNR PAR FRAME via stats file (moyenne arithmétique + moyenne des
# 10 frames après chaque Take), PSNR bande texte (crop du panneau Vision réel),
# SSIM (All), keyframes via ffprobe, débit depuis la taille du fichier, VMAF
# optionnel (libvmaf + modèle). Agrège les résultats dans
# results_pc_windows.json (même schéma que results_phase5.json).
# À lancer depuis C:\bench\pulsar.
# Corpus : v2, 30 s, 1280x720 @30 fps, 900 frames, Takes frames 300 et 600
# (Phase 5, bench_phase5.py — la source 10 s / Takes 75/150/225 est retirée).
# Usage :
#   .\measure_quality.ps1 -Ref .\corpus_lossless.mkv -Enc out\K_roi_combined.mkv -Tag K -EncodeFps 19.9
#   .\measure_quality.ps1 -Ref .\corpus_lossless.mkv -Enc out\B_take_cbr.mkv -Tag B -VmafModel "C:\bench\pulsar\models\vmaf_v0.6.1.json"
# Prérequis : ffmpeg + ffprobe dans le PATH (build full pour VMAF, voir §5.1
# de PC-WINDOWS-CHECKLIST.md).
# NOTE : script écrit et relu sur VM Linux sans PowerShell — non exécuté sous
# Windows ici. Phase 6 : syntaxe vérifiée avec le parseur PowerShell 7.4.6
# (Linux, sans exécution) + relecture ligne par ligne ; option VMAF corrigée
# `model_path=` -> `model=path=` (ffmpeg 7.0.2 rejetait `model_path=`,
# `Option not found`, prouvé phase 5). Avant le batch, le lancer une fois sur
# une variante (A) et vérifier que results_pc_windows.json et metrics\ se
# remplissent ; en cas d'erreur, le signaler tel quel au coordinateur, ne pas
# bricoler en aveugle.

#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$Ref,
    [Parameter(Mandatory = $true)][string]$Enc,
    [Parameter(Mandatory = $true)][string]$Tag,
    [string]$OutDir = "metrics",
    [double]$EncodeFps = 0,
    [string]$VmafModel = "",
    [string]$ResultsJson = "results_pc_windows.json"
)
$ErrorActionPreference = "Stop"
$Takes = @(300, 600)
$TextCrop = "crop=750:125:60:255"

if (-not (Test-Path $Ref)) { throw "Référence introuvable : $Ref" }
if (-not (Test-Path $Enc)) { throw "Encodé introuvable : $Enc" }
New-Item -ItemType Directory -Force -Name $OutDir | Out-Null

function Get-PsnrStats {
    param([string]$FilterComplex, [string]$LogPath)
    if (Test-Path $LogPath) { Remove-Item $LogPath -Force }
    ffmpeg -y -v info -i $Ref -i $Enc -filter_complex $FilterComplex -f null - 2> $null
    $values = @()
    if (Test-Path $LogPath) {
        foreach ($line in (Get-Content $LogPath)) {
            if ($line -match 'n:(\d+).*psnr_y:([\d.]+)') {
                $values += [PSCustomObject]@{ N = [int]$Matches[1]; Psnr = [double]$Matches[2] }
            }
        }
    }
    if ($values.Count -eq 0) { return $null }
    $avg = [math]::Round(($values | Measure-Object -Property Psnr -Average).Average, 2)
    $after = @{}
    foreach ($t in $Takes) {
        $sel = $values | Where-Object { $_.N -ge ($t + 1) -and $_.N -le ($t + 10) }
        if ($sel.Count -gt 0) { $after["$t"] = [math]::Round(($sel | Measure-Object -Property Psnr -Average).Average, 2) }
    }
    return [PSCustomObject]@{ Avg = $avg; AfterTake = $after }
}

function Get-Keyframes {
    param([string]$Path, [string]$OutPath)
    $lines = ffprobe -v error -select_streams v:0 -show_entries frame=key_frame -of csv=p=0 $Path
    $kf = @()
    for ($i = 0; $i -lt $lines.Count; $i++) {
        if ($lines[$i].Trim() -eq "1") { $kf += $i }
    }
    $kf | Out-File -FilePath $OutPath -Encoding ascii
    return $kf
}

# Débit : taille x 8 / durée (durée lue par ffprobe, 30 s attendus).
$probeJson = ffprobe -v error -select_streams v:0 -show_entries format=duration -of json $Enc | ConvertFrom-Json
$duration = [double]$probeJson.format.duration
$sizeBytes = (Get-Item $Enc).Length
$bitrateKbps = [math]::Round($sizeBytes * 8 / $duration / 1000, 1)

$keyframes = Get-Keyframes -Path $Enc -OutPath (Join-Path $OutDir "keyframes_$Tag.txt")

$psnrFull = Get-PsnrStats -FilterComplex "[0:v][1:v]psnr=stats_file=$OutDir/psnr_${Tag}_full.log" -LogPath (Join-Path $OutDir "psnr_${Tag}_full.log")
$psnrText = Get-PsnrStats -FilterComplex "[0:v]$TextCrop[r];[1:v]$TextCrop[e];[r][e]psnr=stats_file=$OutDir/psnr_${Tag}_text.log" -LogPath (Join-Path $OutDir "psnr_${Tag}_text.log")

# SSIM : résumé stderr, champ All.
$ssimLog = Join-Path $OutDir "ssim_$Tag.log"
ffmpeg -y -v info -i $Ref -i $Enc -filter_complex "[0:v][1:v]ssim" -f null - 2> $ssimLog
$ssimAll = $null
foreach ($line in (Get-Content $ssimLog)) {
    if ($line -match 'All:([\d.]+)') { $ssimAll = [double]$Matches[1] }
}

# VMAF optionnel : modèle .json (libvmaf >= 2.0). Chemin Windows échappé pour
# le graphe de filtres (C:\ -> C\:/, antislashs -> slashs).
# Option `model=path=...` (phase 6) : `model_path=` est rejeté par ffmpeg 7.0.2
# (`Option not found`, prouvé phase 5 sur le même build).
$vmafMean = $null; $vmafMin = $null
if ($VmafModel -ne "") {
    if (-not (Test-Path $VmafModel)) { throw "Modèle VMAF introuvable : $VmafModel" }
    $modelEsc = $VmafModel.Replace('\', '/').Replace(':', '\:')
    $vmafLog = Join-Path $OutDir "vmaf_$Tag.json"
    $vmafLogEsc = $vmafLog.Replace('\', '/')
    $lavfi = "libvmaf=model=path='$modelEsc':log_fmt=json:log_path=$vmafLogEsc:psnr=1:ssim=1"
    ffmpeg -y -i $Ref -i $Enc -lavfi $lavfi -f null - 2> (Join-Path $OutDir "vmaf_${Tag}.stderr.log")
    if (Test-Path $vmafLog) {
        $vmafJson = Get-Content $vmafLog -Raw | ConvertFrom-Json
        $vmafMean = [math]::Round([double]$vmafJson.pooled_metrics.vmaf.mean, 2)
        $vmafMin = [math]::Round([double]$vmafJson.pooled_metrics.vmaf.min, 2)
    }
    else { Write-Warning "VMAF : log $vmafLog absent — filtre libvmaf absent ou modèle rejeté. Voir metrics\vmaf_${Tag}.stderr.log." }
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

# Agrégation : results_pc_windows.json, objet clé = Tag (remplace si re-mesuré).
$store = [PSCustomObject]@{}
if (Test-Path $ResultsJson) {
    $store = Get-Content $ResultsJson -Raw | ConvertFrom-Json
}
$store | Add-Member -NotePropertyName $Tag -NotePropertyValue $result -Force
$store | ConvertTo-Json -Depth 5 | Out-File -FilePath $ResultsJson -Encoding utf8

$result | ConvertTo-Json -Depth 5
Write-Host "OK $Tag — débit ${bitrateKbps} kbps, PSNR ${($psnrFull.Avg)} dB, texte ${($psnrText.Avg)} dB, keyframes $($keyframes -join ',')"
