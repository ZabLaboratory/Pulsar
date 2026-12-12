#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)][string]$Video,
    [Parameter(Mandatory = $true)][string]$TakesCsv,
    [Parameter(Mandatory = $true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Tag,
    [ValidateRange(0, 100)][int]$Tolerance = 1,
    # Use zero for recording-relative CSVs. Otherwise supply the engine frame
    # corresponding to the first decoded image in this recording.
    [ValidateRange(0, 9223372036854775807)][long]$FirstFrameId = 0
)
$ErrorActionPreference = "Stop"
$LogsDir = Join-Path (Split-Path -Parent $MyInvocation.MyCommand.Path) "logs"
New-Item -ItemType Directory -Force -Path $LogsDir | Out-Null

if (-not (Test-Path $Video)) { throw "Missing video $Video" }
if (-not (Test-Path $TakesCsv)) { throw "Missing Take CSV $TakesCsv" }

# Keyframes via ffprobe (zero-based).
. (Join-Path $PSScriptRoot "read-keyframes.ps1")
$videoFrames = Read-VideoFrames $Video
$keyframes = $videoFrames.Keys
$keyframes | Out-File -FilePath (Join-Path $LogsDir "keyframes_idr_$Tag.txt") -Encoding ascii

# Accepted CSV headers ( : frame_id, frameId, frame).
$takes = @()
foreach ($row in (Import-Csv $TakesCsv)) {
    $fid = $null
    foreach ($col in @("frame_id", "frameId", "frame")) {
        if ($null -ne $row.$col -and $row.$col -ne "") { $fid = [long]$row.$col - $FirstFrameId; break }
    }
    if ($null -eq $fid -or $fid -lt 0 -or $fid -ge $videoFrames.Count) {
        throw "Missing or out-of-range Take. Check -FirstFrameId and recording duration."
    }
    $takes += $fid
}
if ($takes.Count -eq 0) { throw "No Take rows found in $TakesCsv." }

$exact = 0; $withinTol = 0; $missed = @()
foreach ($t in $takes) {
    $best = ($keyframes | ForEach-Object { [math]::Abs($_ - $t) } | Measure-Object -Minimum).Minimum
    if ($best -eq 0) { $exact++ }
    if ($null -ne $best -and $best -le $Tolerance) { $withinTol++ } else { $missed += $t }
}
Write-Host "Takes : $($takes.Count) | Keyframes : $($keyframes.Count) (see logs\keyframes_idr_$Tag.txt)"
Write-Host "Exact alignment : $exact / $($takes.Count)"
Write-Host "Aligned within +/-$Tolerance : $withinTol / $($takes.Count)"
if ($missed.Count -gt 0) { Write-Host "Takes without a keyframe within +/-$Tolerance : $($missed -join ', ')" }

$verdict = "NO-GO"
if ($withinTol -eq $takes.Count) { $verdict = "GO" }
elseif ($withinTol -ge ($takes.Count * 0.9)) { $verdict = "PARTIAL" }
Write-Host "VERDICT idr_$Tag = $verdict"

$verdictsFile = Join-Path $LogsDir "verdicts.json"
$v = [PSCustomObject]@{}
if (Test-Path $verdictsFile) { $v = Get-Content $verdictsFile -Encoding utf8 -Raw | ConvertFrom-Json }
$v | Add-Member -NotePropertyName "idr_$Tag" -NotePropertyValue ([PSCustomObject]@{
    verdict = $verdict
    measurement = "keyframe alignment only"
    first_frame_id = $FirstFrameId
    detail  = "exact $exact/$($takes.Count), +/-$Tolerance $withinTol/$($takes.Count), keyframes $($keyframes -join ',')"
    at      = [DateTime]::UtcNow.ToString('o')
}) -Force
$v | ConvertTo-Json -Depth 5 | Out-File -FilePath $verdictsFile -Encoding utf8
