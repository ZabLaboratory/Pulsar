# probe_keyframes.ps1 — Keyframes d'un enregistrement vs liste de Takes.
# Compare les frames clés (ffprobe) aux frameId des Takes et rend un verdict
# d'alignement IDR. Usage :
#   .\probe_keyframes.ps1 -Video out\extrait_6b.mp4 -TakesCsv logs\takes_reconfigure.csv -Tag reconfigure
#   .\probe_keyframes.ps1 -Video out\extrait_patch62_x264.mp4 -TakesCsv logs\takes_patch62_x264.csv -Tag patch62_x264
# Format TakesCsv : une colonne frame_id (entier, 0-based, frame du TakeCommitted),
# avec en-tête "frame_id" (ou "take_id,frame_id,pts_ns" — seule frame_id est lue).
# Tolérance par défaut ±1 frame (idéal ±0, compté séparément).
# Sortie : logs\keyframes_idr_<Tag>.txt (liste des keyframes) + verdict dans
# logs\verdicts.json (clé idr_<Tag>) + affichage console.

#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$Video,
    [Parameter(Mandatory = $true)][string]$TakesCsv,
    [Parameter(Mandatory = $true)][string]$Tag,
    [int]$Tolerance = 1
)
$ErrorActionPreference = "Stop"
$LogsDir = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "logs"
New-Item -ItemType Directory -Force -Name $LogsDir | Out-Null

if (-not (Test-Path $Video)) { throw "Vidéo introuvable : $Video" }
if (-not (Test-Path $TakesCsv)) { throw "CSV des Takes introuvable : $TakesCsv" }

# Keyframes via ffprobe (0-based, comme dans la check-list §6.5).
$frames = ffprobe -v error -select_streams v:0 -show_entries frame=key_frame -of csv=p=0 $Video
$keyframes = @()
for ($i = 0; $i -lt $frames.Count; $i++) {
    if ($frames[$i].Trim() -eq "1") { $keyframes += $i }
}
$keyframes | Out-File -FilePath (Join-Path $LogsDir "keyframes_idr_$Tag.txt") -Encoding ascii

# Takes : colonne frame_id (en-tête acceptés : frame_id, frameId, frame).
$takes = @()
foreach ($row in (Import-Csv $TakesCsv)) {
    $fid = $null
    foreach ($col in @("frame_id", "frameId", "frame")) {
        if ($null -ne $row.$col -and $row.$col -ne "") { $fid = [int]$row.$col; break }
    }
    if ($null -ne $fid) { $takes += $fid }
}
if ($takes.Count -eq 0) { throw "Aucun frame_id lu dans $TakesCsv (colonnes attendues : frame_id / frameId / frame)." }

$exact = 0; $withinTol = 0; $missed = @()
foreach ($t in $takes) {
    $best = ($keyframes | ForEach-Object { [math]::Abs($_ - $t) } | Measure-Object -Minimum).Minimum
    if ($best -eq 0) { $exact++ }
    if ($null -ne $best -and $best -le $Tolerance) { $withinTol++ } else { $missed += $t }
}
Write-Host "Takes : $($takes.Count) | Keyframes : $($keyframes.Count) (liste : logs\keyframes_idr_$Tag.txt)"
Write-Host "Alignement exact (±0) : $exact / $($takes.Count)"
Write-Host "Alignement tolérance ±$Tolerance : $withinTol / $($takes.Count)"
if ($missed.Count -gt 0) { Write-Host "Takes sans IDR à ±$Tolerance : $($missed -join ', ')" }

$verdict = "NO-GO"
if ($withinTol -eq $takes.Count) { $verdict = "GO" }
elseif ($withinTol -ge ($takes.Count * 0.9)) { $verdict = "PARTIEL" }
Write-Host "VERDICT idr_$Tag = $verdict"

$verdictsFile = Join-Path $LogsDir "verdicts.json"
$v = [PSCustomObject]@{}
if (Test-Path $verdictsFile) { $v = Get-Content $verdictsFile -Raw | ConvertFrom-Json }
$v | Add-Member -NotePropertyName "idr_$Tag" -NotePropertyValue ([PSCustomObject]@{
    verdict = $verdict
    detail  = "exact $exact/$($takes.Count), ±$Tolerance $withinTol/$($takes.Count), keyframes $($keyframes -join ',')"
    at      = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
}) -Force
$v | ConvertTo-Json -Depth 5 | Out-File -FilePath $verdictsFile -Encoding utf8
