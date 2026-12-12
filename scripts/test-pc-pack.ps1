#Requires -Version 5.1
# Exercise a private copy, including failure after a previous successful run.
$ErrorActionPreference = 'Stop'
$root = Join-Path $env:TEMP ("pulsar-pc-pack-" + [guid]::NewGuid())
$source = Join-Path $PSScriptRoot '../docs/encoder-bench/phase4-validation/pc-pack'
New-Item -ItemType Directory -Path $root | Out-Null
Push-Location $root
try {
    Copy-Item "$source/*.ps1","$source/RESULTS-TEMPLATE.md" -Destination $root
    & ./run-pc-validation.ps1 -Phase Report
    $report = Get-Item ./RESULTS-PC-*.md
    if ($report.Name -ne "RESULTS-PC-$([DateTime]::UtcNow.ToString('yyyy-MM-dd')).md") { throw 'Incorrect report date' }
    '{"patch62_x264":{"verdict":"GO"}}' | Set-Content logs/verdicts.json -Encoding ascii
    'test stub' | Set-Content obs.dll -Encoding ascii
    try {
        & ./run-pc-validation.ps1 -Phase IdrPatch62 -PulsarExe "$root/pulsar.exe"
        throw 'Missing executable accepted'
    } catch {
        if ($_.Exception.Message -eq 'Missing executable accepted') { throw }
    }
    if ((Get-Content ./logs/verdicts.json -Raw | ConvertFrom-Json).patch62_x264.verdict -ne 'FAILED') {
        throw 'Stale GO after missing executable'
    }
    'dummy' | Set-Content pulsar.exe -Encoding ascii
    try {
        & ./run-pc-validation.ps1 -Phase IdrPatch62 -PulsarExe "$root/pulsar.exe"
        throw 'Missing API accepted'
    } catch {
        if ($_.Exception.Message -notmatch 'Missing obs_encoder_request_keyframe') { throw }
    }
    & ffmpeg -v error -f lavfi -i testsrc2=s=1280x720:r=30 -frames:v 60 -c:v libx264 -preset ultrafast -crf 12 ref.mkv
    if ($LASTEXITCODE) { throw 'Fixture failed' }
    & ffmpeg -v error -i ref.mkv -c:v libx264 -preset ultrafast -crf 30 -g 30 -sc_threshold 0 enc.mkv
    if ($LASTEXITCODE) { throw 'Encode failed' }
    'frame_id','50','80' | Set-Content takes.csv -Encoding ascii
    & ./probe_keyframes.ps1 -Video enc.mkv -TakesCsv takes.csv -Tag test -FirstFrameId 50 -Tolerance 0
    if ((Get-Content logs/verdicts.json -Raw | ConvertFrom-Json).idr_test.verdict -ne 'GO') { throw 'Keyframe mismatch' }
    & ./measure_quality.ps1 -Ref ref.mkv -Enc enc.mkv -Tag test | Out-Null
    $m = (Get-Content results_pc_windows.json -Raw | ConvertFrom-Json).test
    if (($m.keyframes -join ',') -ne '0,30' -or $m.ssim_all -le 0 -or $m.ssim_all -ge 1 -or $m.psnr_text_band -le 0 -or $m.psnr_avg -le 0) {
        throw 'Unexpected quality measurements'
    }
    & ./run-pc-validation.ps1 -Phase Report
    if (!(Select-String -LiteralPath $report.FullName -Pattern 'patch62_x264 \| FAILED' -Quiet) -or
        !(Select-String -LiteralPath $report.FullName -Pattern 'Text PSNR' -Quiet)) { throw 'Missing evidence in report' }
    Write-Host "Windows encoder pack passed under $($PSVersionTable.PSVersion)"
} finally {
    Pop-Location
    $target = (Resolve-Path -LiteralPath $root).Path
    if ((Split-Path -Parent $target) -eq (Resolve-Path -LiteralPath $env:TEMP).Path -and (Split-Path -Leaf $target) -match '^pulsar-pc-pack-[0-9a-f-]{36}$') {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
}
