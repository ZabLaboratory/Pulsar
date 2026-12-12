#Requires -Version 5.1
# Run in a private copy. The recording phases launch disposable local workers.
[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ValidateSet('All','Prereqs','Av1Proof','Matrix','Builds','Gop10',
                 'IdrReconfigure','IdrPatch62','RoiSolar','RoiPrism','Latency','Report')]
    [string]$Phase,
    [string]$PulsarRepo = "$PSScriptRoot/../../../..",
    [string]$PulsarExe,
    [ValidateSet('nvenc','x264')][string]$Encoder = 'x264',
    [ValidateRange(1,10000)][int]$Cycles = 100,
    [switch]$SkipOptional
)
$ErrorActionPreference = 'Stop'
$PackRoot = $PSScriptRoot
$LogsDir = Join-Path $PackRoot 'logs'
$OutDir = Join-Path $PackRoot 'out'
$Src = Join-Path $PackRoot 'corpus_lossless.mkv'
$VmafModel = Join-Path $PackRoot 'models/vmaf_v0.6.1.json'
$VerdictsFile = Join-Path $LogsDir 'verdicts.json'
$CorpusSha256 = 'c6d510010f3b3c5af71649f91463c29197ea0417c620ab89cb95932e015af7df' # pragma: allowlist secret
function Write-Log([string]$Message) {
    $line = "[$([DateTime]::UtcNow.ToString('o'))] $Message"
    Write-Host $line
    Add-Content -LiteralPath "$LogsDir/run-pc-validation.log" -Value $line -Encoding utf8
}
function Get-Verdicts {
    if (Test-Path -LiteralPath $VerdictsFile) {
        return Get-Content -LiteralPath $VerdictsFile -Raw -Encoding utf8 | ConvertFrom-Json
    }
    return [PSCustomObject]@{}
}
function Set-Verdict([string]$Key,[string]$Verdict,[string]$Detail) {
    $v = Get-Verdicts
    $v | Add-Member -NotePropertyName $Key -NotePropertyValue ([PSCustomObject]@{
        verdict=$Verdict; detail=$Detail; at=[DateTime]::UtcNow.ToString('o')
    }) -Force
    $v | ConvertTo-Json -Depth 6 | Set-Content -LiteralPath $VerdictsFile -Encoding utf8
    Write-Log "$Key $Verdict - $Detail"
}
function Assert-Corpus {
    if (-not (Test-Path -LiteralPath $Src -PathType Leaf)) { throw "Missing $Src" }
    $probe = & ffprobe -v error -select_streams v:0 -count_frames -show_entries stream=width,height,r_frame_rate,nb_read_frames -of json -i $Src
    if ($LASTEXITCODE) { throw 'Cannot probe corpus' }
    $video = ($probe -join '' | ConvertFrom-Json).streams[0]
    if ($video.width -ne 1280 -or $video.height -ne 720 -or $video.nb_read_frames -ne '900' -or $video.r_frame_rate -ne '30/1') {
        throw 'Expected 900 frames at 1280x720 and 30 fps'
    }
    $digest = (Get-FileHash -LiteralPath $Src).Hash
    if ($digest -ne $CorpusSha256) {
        Set-Verdict corpus UNVERIFIED "Different corpus SHA-256 $digest. Do not compare with reference scores."
    } else { Set-Verdict corpus VERIFIED $digest }
}
function Invoke-Prereqs {
    foreach ($tool in 'ffmpeg','ffprobe','git','nvidia-smi') { Get-Command $tool -ErrorAction Stop | Out-Null }
    $device = & nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv
    if ($LASTEXITCODE) { throw 'Cannot read GPU information' }
    $device | Set-Content "$LogsDir/gpu.txt" -Encoding utf8
    $encoders = & ffmpeg -hide_banner -encoders
    if ($LASTEXITCODE) { throw 'Cannot enumerate FFmpeg encoders' }
    foreach ($name in 'h264_nvenc','hevc_nvenc','libx264') {
        if (-not ($encoders -match $name)) { throw "Missing encoder $name" }
    }
    Assert-Corpus
    Set-Verdict prereqs READY 'FFmpeg encoders listed. See GPU and corpus records. Device support requires encoding.'
}
function Invoke-Av1Proof {
    $log = "$LogsDir/av1.log"
    # Windows PowerShell wraps native stderr as ErrorRecord objects.
    # Inspect the actual exit code before classifying a device failure.
    $ErrorActionPreference = 'Continue'
    & ffmpeg -v error -nostdin -f lavfi -i testsrc=size=1280x720:rate=30:duration=2 -c:v av1_nvenc -preset p7 -f null - 2> $log
    $ErrorActionPreference = 'Stop'
    if ($LASTEXITCODE -eq 0) { Set-Verdict av1 AVAILABLE 'AV1 sample encoded'; return }
    if (Select-String -Path $log -Pattern 'Codec not supported|No capable devices found|does not support the required|unsupported device' -Quiet) {
        Set-Verdict av1 UNSUPPORTED 'See device diagnostics in logs/av1.log'
    } else { throw 'AV1 test failed for an unclassified reason. See logs/av1.log' }
}
function Invoke-Encode {
    param([string]$Tag,[string]$OutFile,[string[]]$FfmpegArgs,[bool]$Optional=$false,[string]$Criterion)
    if ($Optional -and $SkipOptional) { return }
    $encPath = Join-Path $OutDir $OutFile
    $log = "$LogsDir/encode_$Tag.log"
    $clock = [Diagnostics.Stopwatch]::StartNew()
    & ffmpeg -nostdin -v error @FfmpegArgs $encPath 2> $log
    if ($LASTEXITCODE) { throw "Encoding failed. See $log" }
    $fps = 900 / $clock.Elapsed.TotalSeconds
    $extra = @{}
    if (Test-Path -LiteralPath $VmafModel) { $extra.VmafModel = $VmafModel }
    & "$PackRoot/measure_quality.ps1" -Ref $Src -Enc $encPath -Tag $Tag -EncodeFps $fps @extra |
        Set-Content "$LogsDir/measure_$Tag.json" -Encoding utf8
    Write-Log "$Tag - $Criterion"
}
function Invoke-Matrix {
    Assert-Corpus
    $common = @("-y", "-i", $Src)
    $x264base = @("-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                  "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
                  "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")
    $takeKeys = @("-g", "300", "-sc_threshold", "0", "-force_key_frames", "expr:eq(n,300)+eq(n,600)", "-forced-idr", "1")
    Invoke-Encode -Tag "A" -OutFile "A_stock.mkv" -FfmpegArgs ($common + $x264base + @("-g", "60", "-sc_threshold", "40")) `
        -Criterion "Stock reference. Expect a keyframe every 60 frames."
    Invoke-Encode -Tag "B" -OutFile "B_take_cbr.mkv" -FfmpegArgs ($common + $x264base + $takeKeys) `
        -Criterion "Expect keyframes 0, 300 and 600."
    Invoke-Encode -Tag "M" -OutFile "M_gop10_sc40.mkv" -FfmpegArgs ($common + $x264base + @("-g", "300", "-sc_threshold", "40")) `
        -Criterion "Compare scene cuts with B. Investigate differences."
    Invoke-Encode -Tag "L" -OutFile "L_roi_text.mkv" -FfmpegArgs ($common + @("-vf", "addroi=x=60:y=255:w=750:h=125:qoffset=-0.1") + $x264base + $takeKeys) `
        -Criterion "Measure text quality against B."
    Invoke-Encode -Tag "K" -OutFile "K_roi_combined.mkv" -FfmpegArgs ($common + @("-vf", "addroi=x=60:y=255:w=750:h=125:qoffset=-0.1,addroi=x=0:y=0:w=1280:h=720:qoffset=0.1") + $x264base + $takeKeys) `
        -Criterion "Require text gain >= 0.5 dB over L and global loss <= 3 dB."
    $nvencBase = @("-c:v", "h264_nvenc", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
                   "-g", "300", "-bf", "0", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")
    Invoke-Encode -Tag "NVENC_h264_p5_ll" -OutFile "NVENC_h264_p5_ll.mkv" -FfmpegArgs ($common + $nvencBase + @("-preset", "p5", "-tune", "ll")) `
        -Criterion "Pulsar NVENC p5 reference."
    Invoke-Encode -Tag "NVENC_h264_p7_ll" -OutFile "NVENC_h264_p7_ll.mkv" -FfmpegArgs ($common + $nvencBase + @("-preset", "p7", "-tune", "ll")) `
        -Criterion "Keep p5 unless p7 gains 0.5 dB in the text band."
    Invoke-Encode -Tag "NVENC_h264_p7_hq" -OutFile "NVENC_h264_p7_hq.mkv" -FfmpegArgs ($common + @("-c:v", "h264_nvenc", "-preset", "p7", "-tune", "hq", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k", "-g", "300", "-bf", "2", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")) `
        -Criterion "Quality reference only, two B-frames."
    Invoke-Encode -Tag "NVENC_hevc_p7_ll" -OutFile "NVENC_hevc_p7_ll.mkv" -FfmpegArgs ($common + @("-c:v", "hevc_nvenc", "-preset", "p7", "-tune", "ll", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k", "-g", "300", "-bf", "0", "-profile:v", "main", "-pix_fmt", "yuv420p", "-an")) `
        -Criterion "HEVC quality reference only."
    Invoke-Encode -Tag "NVENC_h264_p7_ll_6M" -OutFile "NVENC_h264_p7_ll_6M.mkv" -FfmpegArgs ($common + @("-c:v", "h264_nvenc", "-preset", "p7", "-tune", "ll", "-rc", "cbr", "-b:v", "6000k", "-maxrate", "6000k", "-bufsize", "6000k", "-g", "300", "-bf", "0", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")) -Optional $true `
        -Criterion "Optional bitrate diagnostic."
    Set-Verdict matrix MEASURED 'Compare results_pc_windows.json against the reference before acceptance.'
}

function Invoke-Builds {
    if (-not $PulsarRepo) { $PulsarRepo = (Resolve-Path "$PSScriptRoot/../../../..").Path }
    $build = Join-Path $PulsarRepo "scripts/build-win.ps1"
    if (-not (Test-Path -LiteralPath $build)) { throw "Select the integrated Pulsar checkout" }
    $rev = git -C $PulsarRepo rev-parse HEAD
    if ($LASTEXITCODE -ne 0) { throw "Cannot identify checkout" }
    Write-Log "Building integrated checkout $rev"
    & pwsh -NoProfile -File $build -Full *> (Join-Path $LogsDir "integrated-build.log")
    if ($LASTEXITCODE -ne 0) { throw "Integrated build failed" }
    Set-Verdict "build" "GO" "Built $rev. Verify effective IDR mode on each launch."
}

function Invoke-Recording([string]$Mode) {
    if (!$PulsarExe -or !(Test-Path -LiteralPath $PulsarExe -PathType Leaf)) { throw 'Set -PulsarExe to the executable from an extracted Windows package' }
    $exe = (Resolve-Path -LiteralPath $PulsarExe).Path
    $bin = Split-Path -Parent $exe
    $tool = Join-Path $bin 'continuum_tool.exe'
    $library = Join-Path $bin 'obs.dll'
    if ($Mode -eq 'reconfigure' -and $Encoder -ne 'nvenc') { throw 'Reconfigure requires -Encoder nvenc' }
    if ($Mode -eq 'patch62' -and ![Text.Encoding]::ASCII.GetString([IO.File]::ReadAllBytes($library)).Contains('obs_encoder_request_keyframe')) {
        throw 'Missing obs_encoder_request_keyframe in obs.dll'
    }
    if (!(Test-Path -LiteralPath $tool -PathType Leaf)) { throw 'Missing continuum_tool.exe' }
    $run = "$Mode-$Encoder-$([guid]::NewGuid().ToString('N').Substring(0,10))"
    $dest = Join-Path $OutDir $run
    New-Item -ItemType Directory -Path "$dest/rec" -Force | Out-Null
    $env:PULSAR_RUNTIME_ROOT = "$dest/state"
    $env:PULSAR_CONTINUUM_JOURNAL = "$dest/show.journal"
    $env:PULSAR_CONTINUUM_SOCKET = $null
    $env:PULSAR_TAKE_IDR_MODE = $Mode
    $env:PULSAR_TAKE_IDR_RECONFIGURE = '0'
    $env:PULSAR_VIDEO_KEYINT_SEC = '10'
    $env:PULSAR_DIRECTSHOW_LEGACY_ALIAS = '0'
    $env:PULSAR_LEGACY_ALIAS = 'disabled'
    $env:PULSAR_NVENC_LOW_LATENCY = '1'
    & python -B "$PulsarRepo/scripts/probe-247-runtime.py" --repo $PulsarRepo --exe $exe --encoder $Encoder --recording-dir "$dest/rec" --check-hints --cycles $Cycles > "$dest/worker.log"
    if ($LASTEXITCODE) { throw "Runtime probe failed in $run" }
    $log = Get-Content -LiteralPath "$dest/state/runtimes/probe247-runtime/logs/pulsar.log"
    if (!($log -match "video encoder allocated: family=$Encoder id=")) { throw 'Encoder mismatch' }
    if (!($log -match "mode=$Mode \(family=$Encoder ")) { throw 'Effective IDR mode mismatch' }
    $requests = @($log -match 'IDR requested via patch62').Count
    if (($Mode -eq 'patch62' -and $requests -ne $Cycles) -or ($Mode -ne 'patch62' -and $requests)) {
        throw "Unexpected number of patch62 requests ($requests)"
    }
    $reconfigured = @($log -match 'NVENC reconfigure requested').Count
    if (($Mode -eq 'reconfigure' -and $reconfigured -ne $Cycles) -or ($Mode -ne 'reconfigure' -and $reconfigured)) {
        throw "Unexpected number of reconfigure requests ($reconfigured)"
    }
    $verify = & $tool verify "$dest/show.journal"
    if ($LASTEXITCODE -or !($verify -match '\btorn_tail=0\b')) { throw 'Journal verification failed' }
    $verify | Set-Content "$dest/verification.txt" -Encoding ascii
    $flags = @()
    if ($Mode -ne 'patch62') { $flags += '--control' }
    & python -B "$PulsarRepo/scripts/probe-247-decode.py" $dest --expected $Cycles @flags > "$dest/decoder.log"
    if ($LASTEXITCODE) { throw "Decode or alignment check failed in $run" }
    $data = Get-Content -LiteralPath "$dest/decoded.json" -Raw | ConvertFrom-Json
    $exact = [int]$data.offset_IDR_from_cut.'0'
    if ($data.commits -ne $Cycles -or ($Mode -eq 'patch62' -and $exact -ne $Cycles)) { throw 'Incomplete evidence' }
    $status = 'MEASURED'
    if ($Mode -eq 'patch62' -and $Cycles -ge 100) { $status = 'GO' }
    if ($Mode -eq 'reconfigure') { $status = 'PENDING' }
    $cadence = 'REGULAR'
    if ($data.irregular_intervals.Count) { $cadence = 'REVIEW' }
    Set-Verdict "cadence_$key" $cadence "$($data.irregular_intervals.Count) irregular intervals after the last cut in $run."
    Set-Verdict $key $status "$exact/$Cycles exact IDRs. See out/$run. Pulsar SHA256 $((Get-FileHash $exe).Hash) and OBS SHA256 $((Get-FileHash $library).Hash)"
}
function Invoke-Report {
    $day = [DateTime]::UtcNow.ToString('yyyy-MM-dd')
    $lines = @("# Pulsar Windows validation - $day UTC",'','Latest recorded result per phase. Missing phases are untested. Only GO indicates acceptance for that specific check.','','| Phase | Result | Recorded | Details |','|---|---|---|---|')
    foreach ($row in (Get-Verdicts).PSObject.Properties) {
        $item = $row.Value
        $lines += "| $($row.Name) | $($item.verdict) | $($item.at) | $($item.detail -replace '\|','/') |"
    }
    if (Test-Path -LiteralPath 'results_pc_windows.json') {
        $lines += @('','## Recorded measurements','','| Tag | kbps | PSNR Y | Text PSNR Y | SSIM | VMAF |','|---|---|---|---|---|---|')
        $metrics = Get-Content -LiteralPath 'results_pc_windows.json' -Raw | ConvertFrom-Json
        foreach ($row in $metrics.PSObject.Properties) {
            $m = $row.Value
            $lines += "| $($row.Name) | $($m.bitrate_kbps) | $($m.psnr_avg) | $($m.psnr_text_band) | $($m.ssim_all) | $($m.vmaf_mean) |"
        }
    }
    $lines += @('','Use [the results template](RESULTS-TEMPLATE.md) to record operator observations and scope.')
    $lines | Set-Content -LiteralPath "RESULTS-PC-$day.md" -Encoding utf8
}
function Invoke-Roi {
    if (!$PulsarExe) { throw 'Provide -PulsarExe' }
    $regions = if ($Phase -eq 'RoiSolar') { 2 } else { 1 }
    Set-Verdict $Phase PENDING "Use one external sender. Check $regions regions, TTL 500 ms, clear on Take, rejection recovery and decoded A/B quality."
    $env:PULSAR_VIDEO_ENCODER = $Encoder
    $env:PULSAR_VIDEO_RATE_CONTROL = 'CBR'
    $env:PULSAR_VIDEO_BITRATE = '6000'
    $env:PULSAR_VIDEO_KEYINT_SEC = '10'
    $env:PULSAR_RUNTIME_ROOT = Join-Path $OutDir "$Phase-$([guid]::NewGuid())"
    $env:PULSAR_CONTINUUM_SOCKET = $null
    $env:PULSAR_CONTINUUM_JOURNAL = $null
    & $PulsarExe
    if ($LASTEXITCODE) { throw 'Pulsar exited with an error' }
}
$previous = @{}
foreach ($name in 'RUNTIME_ROOT','CONTINUUM_JOURNAL','CONTINUUM_SOCKET','TAKE_IDR_MODE','TAKE_IDR_RECONFIGURE','VIDEO_KEYINT_SEC','DIRECTSHOW_LEGACY_ALIAS','LEGACY_ALIAS','NVENC_LOW_LATENCY','VIDEO_ENCODER','VIDEO_RATE_CONTROL','VIDEO_BITRATE') {
    $previous["PULSAR_$name"] = [Environment]::GetEnvironmentVariable("PULSAR_$name")
}
$PulsarRepo = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PulsarRepo)
if ($PulsarExe) { $PulsarExe = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($PulsarExe) }
Push-Location $PackRoot
try {
    New-Item -ItemType Directory -Force -Path 'out','metrics','logs','models','builds' | Out-Null
    $phases = if ($Phase -eq 'All') { 'Prereqs','Av1Proof','Matrix','Report' } else { $Phase }
    foreach ($step in $phases) {
        $key = switch ($step) {
            'IdrPatch62' { "patch62_$Encoder" }
            'IdrReconfigure' { "reconfigure_$Encoder" }
            'Gop10' { "off_$Encoder" }
            'Av1Proof' { 'av1' }
            'Builds' { 'build' }
            default { $step }
        }
        if ($step -ne 'Report') { Set-Verdict $key PENDING 'Started' }
        if ($step -in 'IdrPatch62','IdrReconfigure','Gop10') { Set-Verdict "cadence_$key" PENDING 'Awaiting decoded timestamps' }
        switch ($step) {
            'Prereqs' { Invoke-Prereqs }
            'Av1Proof' { Invoke-Av1Proof }
            'Matrix' { Invoke-Matrix }
            'Builds' { Invoke-Builds }
            'IdrPatch62' { Invoke-Recording patch62 }
            'IdrReconfigure' { Invoke-Recording reconfigure }
            'Gop10' { Invoke-Recording off }
            'Latency' { Set-Verdict latency PENDING 'Follow docs/runbooks/probe-take-latency.md and docs/issue-253-nvenc-chain-study.md. Warm up 100 Takes then measure 100. Record CPU, GPU and p95 against 78 ms.' }
            'Report' { Invoke-Report }
            default { Invoke-Roi }
        }
    }
} catch {
    if ($key -and $key -ne 'Report') { Set-Verdict $key FAILED $_.Exception.Message }
    throw
} finally {
    foreach ($name in $previous.Keys) { [Environment]::SetEnvironmentVariable($name,$previous[$name]) }
    Pop-Location
}
