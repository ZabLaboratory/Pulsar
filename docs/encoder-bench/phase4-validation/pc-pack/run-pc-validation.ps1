# run-pc-validation.ps1 — Point d'entrée unique du pack validation Windows
# Pulsar objectif 2, Phase 4, pack corrigé Phase 6 (2026-12-09).
# PC : Desktop-6DJBJGG, RTX 3070.
# Corpus : v2, 30 s, 1280x720 @30 fps, 900 frames, Takes frames 300 et 600
# (Phase 5). Source attendue : corpus_lossless.mkv (402 Mo, sha256 ci-dessous)
# — la source 10 s / Takes 75/150/225 est retirée du pack.
# À lancer depuis C:\bench\pulsar (dossier court, sans espace), PowerShell 5.1+.
# Usage :
#   .\run-pc-validation.ps1 -Phase Prereqs
#   .\run-pc-validation.ps1 -Phase Matrix
#   .\run-pc-validation.ps1 -Phase All
#   .\run-pc-validation.ps1 -Phase Builds -PulsarRepo C:\src\Pulsar -PulsarExe C:\src\Pulsar\build\pulsar.exe
# Chaque phase journalise dans logs\ et agrège ses verdicts dans logs\verdicts.json.
# Les phases Builds / Gop10 / IdrReconfigure / IdrPatch62 / RoiSolar / RoiPrism /
# Latency sont GUIDÉES : le script vérifie les prérequis, prépare les commandes
# exactes et enregistre les résultats — les spawns Pulsar et les Takes se font
# dans des fenêtres dédiées (les env ne vivent que là), l'opérateur colle les
# sorties dans les fichiers indiqués. Rien n'est inventé : la commande exacte
# de la sonde latence #253 est celle de docs/issue-253-nvenc-chain-study.md
# dans le checkout Pulsar ; le script refuse de mesurer sans elle.
# AUCUNE commande NVENC AV1 dans ce script. Zéro run CI. Rien n'est poussé.

#Requires -Version 5.1
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet("All", "Prereqs", "Av1Proof", "Matrix", "Builds", "Gop10",
                 "IdrReconfigure", "IdrPatch62", "RoiSolar", "RoiPrism", "Latency", "Report")]
    [string]$Phase,
    [string]$PulsarRepo = "",
    [string]$PulsarExe = "",
    [string]$SolarRepo = "",
    [string]$PrismRepo = "",
    [switch]$SkipOptional
)
$ErrorActionPreference = "Stop"

$PackRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $PackRoot
$Src = Join-Path $PackRoot "corpus_lossless.mkv"
$CorpusSha256 = "c6d510010f3b3c5af71649f91463c29197ea0417c620ab89cb95932e015af7df"
$OutDir = Join-Path $PackRoot "out"
$MetricsDir = Join-Path $PackRoot "metrics"
$LogsDir = Join-Path $PackRoot "logs"
$ModelsDir = Join-Path $PackRoot "models"
$VerdictsFile = Join-Path $LogsDir "verdicts.json"
$VmafModel = Join-Path $ModelsDir "vmaf_v0.6.1.json"
New-Item -ItemType Directory -Force -Name out, metrics, logs, models, builds | Out-Null

# Références (sonde #253, étude NVENC) — ne pas modifier sans relecture du doc.
$LatencyRefP95Min = 73
$LatencyRefP95Max = 78
$LatencyGainThresholdMs = 10

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    $line = "[$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')] [$Level] $Message"
    Write-Host $line
    $line | Out-File -FilePath (Join-Path $LogsDir "run-pc-validation.log") -Append -Encoding utf8
}

function Get-Verdicts {
    if (Test-Path $VerdictsFile) { return (Get-Content $VerdictsFile -Raw | ConvertFrom-Json) }
    return [PSCustomObject]@{}
}

function Set-Verdict {
    param([string]$Key, [string]$Verdict, [string]$Detail = "")
    $v = Get-Verdicts
    $v | Add-Member -NotePropertyName $Key -NotePropertyValue ([PSCustomObject]@{
        verdict = $Verdict; detail = $Detail; at = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss')
    }) -Force
    $v | ConvertTo-Json -Depth 5 | Out-File -FilePath $VerdictsFile -Encoding utf8
    Write-Log "VERDICT $Key = $Verdict — $Detail" "VERDICT"
}

function Assert-Command {
    param([string]$Name, [string]$Hint)
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Commande absente : $Name. $Hint"
    }
}

function Get-EncodeFpsFromLog {
    # ffmpeg affiche "speed= 2.31x" en fin d'encode (source 30 ips) -> ips = 30 x speed.
    param([string]$LogPath)
    $speed = $null
    foreach ($line in (Get-Content $LogPath -ErrorAction SilentlyContinue)) {
        if ($line -match 'speed=\s*([\d.]+)x') { $speed = [double]$Matches[1] }
    }
    if ($null -eq $speed) { return 0 }
    return [math]::Round(30 * $speed, 1)
}

function Invoke-Encode {
    # Encode une variante, mesure avec measure_quality.ps1, enregistre le verdict.
    param(
        [string]$Tag, [string]$OutFile, [string[]]$FfmpegArgs,
        [bool]$Optional = $false, [string]$Criterion = ""
    )
    if ($Optional -and $SkipOptional) { Write-Log "Variante $Tag sautée (-SkipOptional)." "WARN"; return }
    $encPath = Join-Path $OutDir $OutFile
    $encLog = Join-Path $LogsDir "encode_$Tag.log"
    Write-Log "Encode $Tag -> $OutFile"
    # Invocation directe avec tableau d'arguments : PowerShell gère le quoting
    # (les valeurs -force_key_frames / -vf sont UN seul élément, sans guillemets
    # ajoutés — les guillemets simples de la check-list étaient du quoting shell).
    & ffmpeg @FfmpegArgs $encPath 2> $encLog
    if ($LASTEXITCODE -ne 0) { throw "ffmpeg $Tag a échoué (exit $LASTEXITCODE). Voir $encLog." }
    $fps = Get-EncodeFpsFromLog -LogPath $encLog
    $vmafArgs = @()
    if (Test-Path $VmafModel) { $vmafArgs = @("-VmafModel", $VmafModel) }
    $measure = & (Join-Path $PackRoot "measure_quality.ps1") -Ref $Src -Enc $encPath -Tag $Tag -EncodeFps $fps @vmafArgs
    $measure | Out-File -FilePath (Join-Path $LogsDir "measure_$Tag.json") -Encoding utf8
    Write-Log "OK $Tag — ips $fps — $($measure | Out-String)"
    if ($Criterion -ne "") { Write-Log "Critère $Tag : $Criterion" }
}

# ---------------------------------------------------------------- Phase 0
function Invoke-Prereqs {
    Write-Log "=== Phase 0 — Prérequis ==="
    $pre = Join-Path $LogsDir "prerequis.txt"
    if (Test-Path $pre) { Remove-Item $pre -Force }
    Assert-Command "ffmpeg" "Installer le build full Gyan (voir README § Prérequis)."
    Assert-Command "ffprobe" "Installer le build full Gyan (voir README § Prérequis)."
    Assert-Command "git" "Installer Git (UTF-8, branches Anaïs-*)."
    Assert-Command "nvidia-smi" "Pilote NVIDIA absent ou non installé."
    nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv | Tee-Object -FilePath $pre
    nvidia-smi | Tee-Object -FilePath $pre -Append
    ffmpeg -version 2>&1 | Select-Object -First 1 | Tee-Object -FilePath $pre -Append
    ffmpeg -hide_banner -encoders 2>&1 | Select-String -Pattern "nvenc|qsv|av1|libx264|libx265" | Tee-Object -FilePath $pre -Append
    ffmpeg -hide_banner -filters 2>&1 | Select-String -Pattern "libvmaf|addroi" | Tee-Object -FilePath $pre -Append
    Get-CimInstance Win32_Processor | Select-Object Name, NumberOfCores, NumberOfLogicalProcessors | Format-List | Tee-Object -FilePath $pre -Append
    $encoders = ffmpeg -hide_banner -encoders 2>&1 | Out-String
    if ($encoders -notmatch "h264_nvenc") { throw "h264_nvenc ABSENT — pilote NVIDIA ou build ffmpeg incomplet. STOP." }
    if ($encoders -notmatch "hevc_nvenc") { throw "hevc_nvenc ABSENT — STOP." }
    if ($encoders -notmatch "libx264") { throw "libx264 ABSENT — STOP." }
    if ($encoders -match "av1_nvenc") {
        Write-Log "SURPRISE : av1_nvenc PRÉSENT — la carte ne serait pas une 3070 Ampere. STOP, noter et prévenir le coordinateur." "ERROR"
        throw "av1_nvenc présent contre toute attente."
    }
    $filters = ffmpeg -hide_banner -filters 2>&1 | Out-String
    if ($filters -notmatch "addroi") { throw "Filtre addroi ABSENT — STOP." }
    if ($filters -match "libvmaf") {
        Write-Log "libvmaf PRÉSENT."
        if (-not (Test-Path $VmafModel)) {
            Write-Log "Téléchargement des modèles VMAF v0.6.1..."
            Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.json -OutFile (Join-Path $ModelsDir "vmaf_v0.6.1.json")
            Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.pkl -OutFile (Join-Path $ModelsDir "vmaf_v0.6.1.pkl")
            Invoke-WebRequest -Uri https://raw.githubusercontent.com/Netflix/vmaf/master/model/vmaf_v0.6.1.pkl.model -OutFile (Join-Path $ModelsDir "vmaf_v0.6.1.pkl.model")
            Get-ChildItem $ModelsDir | Select-Object Name, Length | Out-File -FilePath $pre -Append
        }
        Set-Verdict "prereqs.vmaf" "PRESENT" "libvmaf + modèle vmaf_v0.6.1.json"
    }
    else {
        Write-Log "libvmaf ABSENT — installer le build full Gyan (winget install --id Gyan.FFmpeg -e), puis relancer cette phase. En attendant : VMAF = ABSENT, qualité = PSNR/SSIM seulement." "WARN"
        Set-Verdict "prereqs.vmaf" "ABSENT" "Build ffmpeg sans libvmaf — PSNR/SSIM seulement"
    }
    if (-not (Test-Path $Src)) { throw "Source introuvable : $Src — voir README § Source (corpus v2 30 s à transférer ou régénérer, la source 10 s est retirée)." }
    $probe = ffprobe -v error -select_streams v:0 -show_entries stream=width,height,r_frame_rate,nb_frames -show_entries format=duration,size -of default=noprint_wrappers=1 $Src
    $probe | Tee-Object -FilePath $pre -Append
    if ($probe -notmatch "width=1280" -or $probe -notmatch "height=720" -or $probe -notmatch "nb_frames=900") {
        throw "Source non conforme (attendu 1280x720, 900 frames, 30 s, Takes 300/600). STOP, mauvaise source."
    }
    $hash = (Get-FileHash -Algorithm SHA256 -Path $Src).Hash.ToLower()
    if ($hash -eq $CorpusSha256) {
        Write-Log "Corpus v2 vérifié (sha256 OK)."
        "sha256 corpus : OK ($hash)" | Tee-Object -FilePath $pre -Append
    }
    else {
        Write-Log "ATTENTION : sha256 du corpus différent de la référence phase 5 ($hash). Corpus régénéré ou transféré autrement ? Contenu vérifié par nb_frames/durée ci-dessus ; noter l'écart dans RESULTS-PC-2026-12-09.md et prévenir le coordinateur." "WARN"
        "sha256 corpus : DIFFÉRENT ($hash), attendu $CorpusSha256" | Tee-Object -FilePath $pre -Append
    }
    Write-Log "Prérequis OK. Consigné dans logs\prerequis.txt"
    Set-Verdict "prereqs" "GO" "RTX 3070, ffmpeg full, source v2 1280x720/900f/30s conforme"
}

# ---------------------------------------------------------------- Phase 1
function Invoke-Av1Proof {
    Write-Log "=== Phase 1 — Preuve d'absence NVENC AV1 ==="
    $proof = Join-Path $LogsDir "preuve_av1_absent.txt"
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = "ffmpeg"
    $psi.Arguments = "-y -f lavfi -i testsrc=size=1280x720:rate=30:duration=2 -c:v av1_nvenc -preset p7 -f null -"
    $psi.RedirectStandardOutput = $true; $psi.RedirectStandardError = $true
    $psi.UseShellExecute = $false
    $p = [System.Diagnostics.Process]::Start($psi)
    $stderr = $p.StandardError.ReadToEnd(); $p.WaitForExit()
    $stderr | Out-File -FilePath $proof -Encoding utf8
    if ($p.ExitCode -eq 0) {
        Write-Log "SURPRISE : l'encode av1_nvenc a RÉUSSI. STOP — noter la sortie complète et prévenir le coordinateur." "ERROR"
        throw "av1_nvenc a réussi contre toute attente (carte non Ampere ?)."
    }
    Write-Log "Preuve OK : av1_nvenc absent (erreur consignée telle quelle dans logs\preuve_av1_absent.txt)."
    Set-Verdict "av1_proof" "GO" "Erreur exacte consignée dans preuve_av1_absent.txt"
}

# ---------------------------------------------------------------- Phase 2
function Invoke-Matrix {
    Write-Log "=== Phase 2 — Matrice ffmpeg (2500k CBR, corpus v2 30 s, mêmes métriques) ==="
    # Réf. phase 5 corpus v2 (Linux, VM sans GPU — comparer le SENS, pas les
    # chiffres absolus) : A 2537,2 kbps / VMAF 96,85 ; B 2515,8 / 96,55,
    # keyframes 0,300,600 ; M = B ; K texte 43,51 dB (+8,84 vs B), 2513,3 kbps,
    # VMAF 97,43 (meilleure) ; L texte 38,98 dB (+4,31 vs B), 2516,6 kbps,
    # VMAF 97,23. H (réserve VBV 4000k) et J (medium) RETIRÉS phase 6 :
    # aucun effet sur corpus réel (H ≈ B, −0,04 dB après Take) et gain
    # medium évaporé (13,8 ips sur la VM).
    $common = @("-y", "-i", $Src)
    $x264base = @("-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
                  "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
                  "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")
    $takeKeys = @("-g", "300", "-sc_threshold", "0", "-force_key_frames", "expr:eq(n,300)+eq(n,600)", "-forced-idr", "1")
    Invoke-Encode -Tag "A" -OutFile "A_stock.mkv" -FfmpegArgs ($common + $x264base + @("-g", "60", "-sc_threshold", "40")) `
        -Criterion "Référence = Pulsar actuel. Keyframes attendues 0,60,120,...,840 (toutes les 60). Réf. v2 : 2537,2 kbps, VMAF 96,85."
    Invoke-Encode -Tag "B" -OutFile "B_take_cbr.mkv" -FfmpegArgs ($common + $x264base + $takeKeys) `
        -Criterion "Keyframes EXACTEMENT 0,300,600 sinon NO-GO. Réf. v2 : 2515,8 kbps, VMAF 96,55."
    Invoke-Encode -Tag "M" -OutFile "M_gop10_sc40.mkv" -FfmpegArgs ($common + $x264base + @("-g", "300", "-sc_threshold", "40")) `
        -Criterion "GOP 10 s + scenecut 40, sans IDR forcée. Attendu M = B (mêmes débit/PSNR/VMAF à 2 décimales, keyframes 0,300,600) : le scenecut met les IDR aux Takes sur coupes franches. Si M != B, investiguer, ne pas moyenner."
    Invoke-Encode -Tag "L" -OutFile "L_roi_text.mkv" -FfmpegArgs ($common + @("-vf", "addroi=x=60:y=255:w=750:h=125:qoffset=-0.1") + $x264base + $takeKeys) `
        -Criterion "ROI texte seule (addroi, panneau Vision réel 750x125). Attendu v2 : texte 38,98 dB (+4,31 vs B), débit 2516,6 kbps (+0,03 %), VMAF 97,23."
    Invoke-Encode -Tag "K" -OutFile "K_roi_combined.mkv" -FfmpegArgs ($common + @("-vf", "addroi=x=60:y=255:w=750:h=125:qoffset=-0.1,addroi=x=0:y=0:w=1280:h=720:qoffset=0.1") + $x264base + $takeKeys) `
        -Criterion "ROI combinée texte + fond. Attendu v2 : texte 43,51 dB (+8,84 vs B), débit 2513,3 kbps (-0,1 %), VMAF 97,43 (meilleure). Réserve : VMAF min 90,82 (fond affamé) — surveiller. GO si K texte >= L texte +0,5 dB avec global >= L global -3 dB (les deux ROI honorées)."
    $nvencBase = @("-c:v", "h264_nvenc", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k",
                   "-g", "300", "-bf", "0", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")
    Invoke-Encode -Tag "NVENC_h264_p5_ll" -OutFile "NVENC_h264_p5_ll.mkv" -FfmpegArgs ($common + $nvencBase + @("-preset", "p5", "-tune", "ll")) `
        -Criterion "DÉFAUT réel Pulsar (p5). Référence NVENC."
    Invoke-Encode -Tag "NVENC_h264_p7_ll" -OutFile "NVENC_h264_p7_ll.mkv" -FfmpegArgs ($common + $nvencBase + @("-preset", "p7", "-tune", "ll")) `
        -Criterion "GO si p7 gagne >= +0,5 dB PSNR texte vs p5, sinon garder p5."
    Invoke-Encode -Tag "NVENC_h264_p7_hq" -OutFile "NVENC_h264_p7_hq.mkv" -FfmpegArgs ($common + @("-c:v", "h264_nvenc", "-preset", "p7", "-tune", "hq", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k", "-g", "300", "-bf", "2", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")) `
        -Criterion "Qualité max, HORS live (bf 2)."
    Invoke-Encode -Tag "NVENC_hevc_p7_ll" -OutFile "NVENC_hevc_p7_ll.mkv" -FfmpegArgs ($common + @("-c:v", "hevc_nvenc", "-preset", "p7", "-tune", "ll", "-rc", "cbr", "-b:v", "2500k", "-maxrate", "2500k", "-bufsize", "2500k", "-g", "300", "-bf", "0", "-profile:v", "main", "-pix_fmt", "yuv420p", "-an")) `
        -Criterion "Référence qualité HEVC, PAS Twitch (H.264 exigé)."
    Invoke-Encode -Tag "NVENC_h264_p7_ll_6M" -OutFile "NVENC_h264_p7_ll_6M.mkv" -FfmpegArgs ($common + @("-c:v", "h264_nvenc", "-preset", "p7", "-tune", "ll", "-rc", "cbr", "-b:v", "6000k", "-maxrate", "6000k", "-bufsize", "6000k", "-g", "300", "-bf", "0", "-profile:v", "high", "-pix_fmt", "yuv420p", "-an")) -Optional $true `
        -Criterion "Diagnostic débit seulement (si NVENC 2500k nettement sous x264)."
    Write-Log "Matrice terminée. Agrégat : results_pc_windows.json. Comparer au README § Critères (réf. phase 5 corpus v2) — SENS, pas chiffres absolus."
    Set-Verdict "matrix" "FAIT" "Voir results_pc_windows.json + metrics\ — appliquer les critères du README § Critères"
}

# ---------------------------------------------------------------- Phase 3
function Invoke-Builds {
    Write-Log "=== Phase 3 — Builds (GUIDÉ : vérifications + commandes exactes) ==="
    if ($PulsarRepo -eq "" -or $PulsarExe -eq "") {
        throw "Phase Builds : passer -PulsarRepo <chemin checkout Pulsar> et -PulsarExe <chemin pulsar.exe>. Exemple : -PulsarRepo C:\src\Pulsar -PulsarExe C:\src\Pulsar\build\pulsar.exe"
    }
    # 3.0 Vérifications outillage (le script n'installe rien).
    $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) { throw "vswhere absent — Visual Studio 2022 non installé. STOP (voir README § Prérequis)." }
    & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath | Tee-Object -FilePath (Join-Path $LogsDir "builds_toolchain.txt")
    if ($LASTEXITCODE -ne 0) { throw "Aucune installation MSVC C++ trouvée par vswhere. STOP." }
    Assert-Command "cmake" "CMake absent — requis par le build OBS/Pulsar."
    Assert-Command "git" "Git absent."
    $buildDoc = Join-Path $PulsarRepo "docs\issue-253-nvenc-chain-study.md"
    if (-not (Test-Path $buildDoc)) {
        Write-Log "Doc sonde #253 absente du checkout ($buildDoc) — la phase Latency refusera de mesurer. Le signaler." "WARN"
    }
    else { Write-Log "Doc sonde #253 présente : $buildDoc" }

    # 3.1 Worktrees par branche (lecture seule sur les repos : on ne touche pas
    # aux branches existantes, on crée des worktrees locaux de build).
    $branches = @(
        @{ Name = "Anaïs-Recherche-pulsar-idr-patch62";     Dir = "patch62";     Head = "2e854151" },
        @{ Name = "Anaïs-Recherche-pulsar-idr-reconfigure"; Dir = "reconfigure"; Head = "76a5b88c" },
        @{ Name = "Anaïs-Recherche-pulsar-roi-solar";       Dir = "roi-solar";   Head = "ad18b4b7" },
        @{ Name = "Anaïs-Recherche-pulsar-roi-prism";       Dir = "roi-prism";   Head = "dc6483d7" },
        @{ Name = "Anaïs-Recherche-pulsar-gop10";           Dir = "gop10";       Head = "31f63b67" }
    )
    $buildsRoot = Join-Path $PackRoot "builds"
    foreach ($b in $branches) {
        $wt = Join-Path $buildsRoot $b.Dir
        if (-not (Test-Path $wt)) {
            Write-Log "Worktree $($b.Name) -> $wt"
            git -C $PulsarRepo fetch origin $b.Name 2>&1 | Out-File -FilePath (Join-Path $LogsDir "builds_git.log") -Append
            git -C $PulsarRepo worktree add $wt $b.Name 2>&1 | Out-File -FilePath (Join-Path $LogsDir "builds_git.log") -Append
            if ($LASTEXITCODE -ne 0) { throw "Worktree $($b.Name) impossible. Voir logs\builds_git.log." }
        }
        $head = ((git -C $wt rev-parse HEAD) | Out-String).Trim()
        if (-not $head.StartsWith($b.Head)) {
            throw "Tête $($b.Dir) = $head, attendue $($b.Head). STOP — ne pas builder une autre tête."
        }
        Write-Log "Worktree $($b.Dir) OK, tête $head."
    }

    # 3.2 Patch 62 — application fork (fichier 0065 v2, PAS 0062) + hook stub.
    # Les patches sont dans la branche, sous docs/encoder-bench/phase3/patch62/.
    # Le fork est celui du checkout Pulsar (pin bd73b922, docs/LIBOBS-CHANGES.md).
    # build-win.ps1 applique les patches par `git am` en ordre lexical.
    # V2 (phase 5) : 0065 définit OBS_ENCODER_REQUEST_KEYFRAME dans libobs/obs.h —
    # le stub compile contre libobs stock dans tous les modes (warning au boot
    # si mode=patch62 sans fork reconstruit).
    $patch62Dir = Join-Path $buildsRoot "patch62\docs\encoder-bench\phase3\patch62"
    $forkPatch = Join-Path $patch62Dir "0065-feat-libobs-encoder-request-keyframe.patch"
    $hookPatch = Join-Path $patch62Dir "stub-take-hook.patch"
    if (-not (Test-Path $forkPatch)) { throw "Patch fork 0065 introuvable : $forkPatch" }
    if (-not (Test-Path $hookPatch)) { throw "Patch hook stub introuvable : $hookPatch" }
    Write-Log "Patches 62 présents. À appliquer DANS LE FORK (obs-studio, pin bd73b922) :"
    Write-Log "  1) Copier $forkPatch dans <fork>\patches\ (nom 0065 libre, après 0064)."
    Write-Log "  2) Coller l'entrée LIBOBS-CHANGES-0065-entry.md (compteurs 61->62)."
    Write-Log "  3) Appliquer stub-take-hook.patch au stub Pulsar (le hook seul ne compile pas sans la libobs patchée en v1 ; en v2 le stub compile contre stock, avec warning si mode=patch62)."
    Write-Log "  4) Lancer build-win.ps1 (éventuellement -RefreshPatches) depuis le checkout patch62."
    Write-Log "  5) Vérifier : 0 erreur, NV_ENC_PIC_FLAG_FORCEIDR résout dans le SDK NVENC vendu, `git am` rejoue les 62 patches sans conflit."
    Write-Log "  Si le build échoue sur NV_ENC_PIC_FLAG_FORCEIDR : STOP, copier l'erreur exacte, prévenir le coordinateur — pas de contournement dans le patch."

    # 3.3 Builds stub par branche (reconfigure, gop10, roi-solar, roi-prism).
    # Le binaire exact et les options de build-win.ps1 dépendent du checkout :
    # le script lance le build pour chaque worktree et consigne le log.
    foreach ($dir in @("reconfigure", "gop10", "roi-solar", "roi-prism")) {
        $wt = Join-Path $buildsRoot $dir
        $buildScript = Join-Path $wt "build-win.ps1"
        if (-not (Test-Path $buildScript)) {
            Write-Log "build-win.ps1 absent dans $wt — lancer le build manuellement selon le README du repo, puis consigner le log dans logs\build_$dir.log." "WARN"
            continue
        }
        Write-Log "Build $dir : & $buildScript (log : logs\build_$dir.log) — long, ne pas interrompre."
        & powershell -NoProfile -ExecutionPolicy Bypass -File $buildScript *> (Join-Path $LogsDir "build_$dir.log")
        if ($LASTEXITCODE -ne 0) { throw "Build $dir échoué (exit $LASTEXITCODE). Voir logs\build_$dir.log." }
        Write-Log "Build $dir OK."
    }
    Write-Log "Phase Builds : worktrees + patches 62 prêts. Les binaires sont à noter dans RESULTS-TEMPLATE.md (§ builds)."
    Set-Verdict "builds" "FAIT" "Worktrees 5 branches vérifiés tête par tête ; builds stub lancés (voir logs\build_*.log) ; patch 62 à appliquer selon §3.2"
}

# ---------------------------------------------------------------- Helpers spawns
function New-SpawnWindow {
    # Ouvre UNE fenêtre PowerShell neuve avec les env du spawn (elles meurent
    # avec la fenêtre) et lance pulsar.exe. L'opérateur y fait les Takes.
    param([string]$Title, [hashtable]$EnvVars, [string]$ExePath, [string]$LogFile)
    $envLines = ($EnvVars.GetEnumerator() | ForEach-Object { "`$env:$($_.Key) = `"$($_.Value)`"" }) -join "; "
    $cmd = "$envLines; & `"$ExePath`" 2>&1 | Tee-Object -FilePath `"$LogFile`""
    Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmd
    Write-Log "Fenêtre spawn ouverte : $Title — env : $($EnvVars.Keys -join ', ') — log : $LogFile"
    Write-Log "Dans cette fenêtre : faire les Takes, puis enregistrer un extrait (sortie record) contenant >= 2 Takes pour probe_keyframes.ps1."
}

function Get-LatencyProbeCommand {
    # La commande exacte de la sonde est celle du doc #253 — jamais inventée.
    param([string]$RepoPath)
    $doc = Join-Path $RepoPath "docs\issue-253-nvenc-chain-study.md"
    if (-not (Test-Path $doc)) { throw "Doc sonde #253 introuvable : $doc — impossible de mesurer la latence. STOP." }
    Write-Log "Doc sonde #253 : $doc — reprendre sa commande exacte, telle quelle."
    return $doc
}

# ---------------------------------------------------------------- Phase 4
function Invoke-Gop10 {
    Write-Log "=== Phase 4 — Voie 0 : GOP 10 s + scenecut (filet) ==="
    if ($PulsarExe -eq "") { throw "Passer -PulsarExe <chemin pulsar.exe (build gop10, branche 31f63b67)>." }
    Write-Log "Spawn x264 KEYINT_SEC=10 (1080p60, bitrate live 6000k) :"
    New-SpawnWindow -Title "GOP10 x264" -ExePath $PulsarExe -LogFile (Join-Path $LogsDir "spawn_gop10_x264.log") -EnvVars @{
        PULSAR_VIDEO_ENCODER = "x264"; PULSAR_VIDEO_PRESET = "veryfast"
        PULSAR_VIDEO_RATE_CONTROL = "CBR"; PULSAR_VIDEO_KEYINT_SEC = "10"; PULSAR_VIDEO_BITRATE = "6000"
    }
    Write-Log "À VÉRIFIER dans le log du spawn : ligne x264 'keyint: 600' (@60 ips). Si 'keyint: 120' -> env non pris -> NO-GO."
    Write-Log "Ensuite : vraie scène, 2 Takes min + 1 Take à coupe massive ; enregistrer un extrait ; keyframes via probe_keyframes.ps1."
    Write-Log "Attendu (M = B, prouvé phase 5 corpus v2) : IDR aux Takes sur coupes franches ; keyframes [0] seul seulement sur contenu quasi statique sans coupe détectée (scenecut muet = RÉSULTAT, pas échec) ; IDR sur coupe massive = OUI."
    Write-Log "Preuve correctif repli : spawn famille GPU indisponible + KEYINT_SEC=10 -> log 'x264 fallback: keyint_sec=10' ET 'keyint: 600' (au lieu de 120 sans correctif)."
    Write-Log "Ingest Twitch sous GOP 10 s >= 10 min : 0 warning / 0 drop, sinon NO-GO live (rester GOP 2 s)."
    Write-Log "Rollback : retirer PULSAR_VIDEO_KEYINT_SEC (ou remettre 2) + respawn ; vérifier 'keyint: 120'."
    Set-Verdict "gop10" "EN COURS" "Spawn ouvert — compléter après mesure (voir README § Voie 0)"
}

# ---------------------------------------------------------------- Phase 5
function Invoke-IdrReconfigure {
    Write-Log "=== Phase 5 — Voie 3 : reconfigure NVENC (tactique, 10 critères) ==="
    if ($PulsarExe -eq "") { throw "Passer -PulsarExe <chemin pulsar.exe (build reconfigure, branche 76a5b88c)>." }
    Write-Log "Spawn NVENC p5/ull = DÉFAUT réel Pulsar (LOW_LATENCY=1 force tune ull, pas ll ; preset défaut p5, pas p7) :"
    New-SpawnWindow -Title "IDR reconfigure NVENC" -ExePath $PulsarExe -LogFile (Join-Path $LogsDir "spawn_reconfigure_nvenc.log") -EnvVars @{
        PULSAR_VIDEO_ENCODER = "nvenc"; PULSAR_VIDEO_PRESET = "p5"; PULSAR_VIDEO_RATE_CONTROL = "CBR"
        PULSAR_VIDEO_BITRATE = "6000"; PULSAR_VIDEO_KEYINT_SEC = "10"
        PULSAR_NVENC_LOW_LATENCY = "1"; PULSAR_TAKE_IDR_RECONFIGURE = "1"
    }
    Write-Log "À VÉRIFIER au boot : log '[pulsar-take-idr] reconfigure detour ARMED (family=nvenc rate_control=CBR ...)'."
    Write-Log "Puis : 100 Takes (sonde #253) ; extrait record ; .\probe_keyframes.ps1 -Video <extrait> -TakesCsv <takes_reconfigure.csv> -Tag reconfigure"
    Write-Log "Critères 1-10 (README § Voie 3) : 100 Takes keyframes ±1 ; 0 frame perdue ; reconfigure < 5 ms ; PSNR après-Take >= B ; Takes rapprochés 2 s ; CQP no-op (log 'skipped (CQP)') ; x264 no-op (log 'skipped (encoder is not NVENC)') ; p95 <= 78 ms."
    Write-Log "SI UN SEUL CRITÈRE ÉCHOUE : détour ABANDONNÉ, retour voie 0. Rollback : retirer PULSAR_TAKE_IDR_RECONFIGURE + respawn."
    Set-Verdict "idr_reconfigure" "EN COURS" "Spawn ouvert — 10 critères à compléter après mesure"
}

# ---------------------------------------------------------------- Phase 6
function Invoke-IdrPatch62 {
    Write-Log "=== Phase 6 — Voie 1 : patch libobs 62 (fond, fichier 0065) ==="
    if ($PulsarExe -eq "") { throw "Passer -PulsarExe <chemin pulsar.exe (build patch62, branche 2e854151)>." }
    Write-Log "Préalable : patch 0065 appliqué au fork + hook stub (phase Builds §3.2) + build-win.ps1 OK (NV_ENC_PIC_FLAG_FORCEIDR résout)."
    Write-Log "100 Takes PAR ENCODEUR — 3 spawns successifs, même scène, 1080p60 :"
    New-SpawnWindow -Title "IDR patch62 x264" -ExePath $PulsarExe -LogFile (Join-Path $LogsDir "spawn_patch62_x264.log") -EnvVars @{
        PULSAR_VIDEO_ENCODER = "x264"; PULSAR_VIDEO_PRESET = "veryfast"
        PULSAR_VIDEO_RATE_CONTROL = "CBR"; PULSAR_VIDEO_BITRATE = "6000"; PULSAR_VIDEO_KEYINT_SEC = "10"
    }
    Write-Log "Puis respawn NVENC H.264, puis NVENC HEVC (même env, ENCODER=nvenc / hevc — famille via PULSAR_VIDEO_ENCODER selon le sélecteur du checkout ; noter la valeur exacte utilisée) :"
    Write-Log "  NVENC H.264 : PULSAR_VIDEO_ENCODER=nvenc, PRESET=p7, CBR 6000k, KEYINT_SEC=10, LOW_LATENCY=1"
    Write-Log "  NVENC HEVC  : même chose, famille HEVC (noter l'env exacte du checkout)."
    Write-Log "Pour chaque encodeur : 100 Takes, extrait record, .\probe_keyframes.ps1 -Video <extrait> -TakesCsv <takes_patch62_<enc>.csv> -Tag patch62_<enc>"
    Write-Log "Critères : keyframes vs frameId ±1 (idéal ±0) ; débit/PSNR vs variante B ; p95 <= 78 ms ; QSV -> false + log sans crash (non applicable sur ce PC)."
    Write-Log "Test ABI : module stock (struct courte) face à la libobs patchée -> enregistrement normal, request_keyframe NULL."
    Write-Log "Rollback : rebuilder sans le patch 0065 (retirer le fichier de patches/, rebuild). Si build ou mesures échouent : abandon pour le live, retour voie 0."
    Set-Verdict "idr_patch62" "EN COURS" "Spawns ouverts — 3 encodeurs x 100 Takes à compléter"
}

# ---------------------------------------------------------------- Phases ROI
function Invoke-RoiSolar {
    Write-Log "=== Phase 7a — ROI Solar (voie principale, UN SEUL émetteur actif) ==="
    if ($SolarRepo -eq "" -or $PulsarExe -eq "") {
        throw "Passer -SolarRepo <chemin checkout Solar, branche 6cc11ca0> et -PulsarExe <chemin pulsar.exe (build roi-solar, branche ad18b4b7)>."
    }
    Write-Log "1) Dans le repo Solar : npm test + npm run typecheck + npm run lint (verts exigés). Câblage émetteur selon SOLAR-EMITTER-INTERFACE.md §4 (touche des fichiers Solar existants — toolchain Solar)."
    Write-Log "2) Spawn Pulsar roi-solar (x264, puis NVENC H.264 p7 KEYINT_SEC=10), vraie scène, 2 Takes min."
    New-SpawnWindow -Title "ROI Solar x264" -ExePath $PulsarExe -LogFile (Join-Path $LogsDir "spawn_roi_solar_x264.log") -EnvVars @{
        PULSAR_VIDEO_ENCODER = "x264"; PULSAR_VIDEO_PRESET = "veryfast"
        PULSAR_VIDEO_RATE_CONTROL = "CBR"; PULSAR_VIDEO_BITRATE = "6000"; PULSAR_VIDEO_KEYINT_SEC = "10"
    }
    Write-Log "3) Round-trip : CallVendorRequest pulsar:SetSceneHints nominal -> attendu accepted=true, applied_regions=2, log '[pulsar-scene-hints] applied=2/2', snapshot valid=true."
    Write-Log "4) Rejets 2a-2k (PC-WINDOWS-CHECKLIST-ROI.md) : accepted=false, applied_regions=0, encodeur inchangé, puis renvoi nominal accepté."
    Write-Log "5) TTL 500 ms : hint puis 600 ms sans envoi, Take -> expired=1, rien appliqué."
    Write-Log "6) Preuve A/B vraie scène (x264 ET NVENC, 30 s min) : attendu PSNR texte +8,84 dB (K, corpus v2), débit ~0 %, global >= -3 dB."
    Write-Log "7) clear_roi à chaque Take : ancienne carte ne survit pas. Carte par défaut (PULSAR_SCENE_HINTS_DEFAULT_MAP=1) : tester séparément."
    Write-Log "8) ARRÊTER l'émetteur Solar avant la phase ROI Prism (un seul émetteur actif en v1)."
    Set-Verdict "roi_solar" "EN COURS" "Spawn ouvert — round-trip + A/B à compléter ; arrêter l'émetteur avant RoiPrism"
}

function Invoke-RoiPrism {
    Write-Log "=== Phase 7b — ROI Prism (filet, fond seul) ==="
    if ($PrismRepo -eq "" -or $PulsarExe -eq "") {
        throw "Passer -PrismRepo <chemin checkout Prism, branche 5b5d9e40> et -PulsarExe <chemin pulsar.exe (build roi-prism, branche dc6483d7)>."
    }
    Write-Log "VÉRIFIER D'ABORD : émetteur Solar ARRÊTÉ (un seul émetteur actif en v1)."
    Write-Log "1) Dans le repo Prism : npm run typecheck + vitest run src/main/runtime/pulsar/_test/pulsar-scene-hints.test.ts (verts exigés)."
    Write-Log "2) Gate off : 2 Takes, AUCUN appel SetSceneHints, p95 inchangé (73-78 ms)."
    New-SpawnWindow -Title "ROI Prism gate-off" -ExePath $PulsarExe -LogFile (Join-Path $LogsDir "spawn_roi_prism_off.log") -EnvVars @{
        PULSAR_VIDEO_ENCODER = "x264"; PULSAR_VIDEO_PRESET = "veryfast"
        PULSAR_VIDEO_RATE_CONTROL = "CBR"; PULSAR_VIDEO_BITRATE = "6000"; PULSAR_VIDEO_KEYINT_SEC = "10"
    }
    Write-Log "3) Gate on (relancer Prism avec PRISM_SCENE_HINTS_EMIT=1), 1 Take : journal 'Hints de scène émis', accepted=true, appliedRegions=1, frameId = TakeCommitted ; log Pulsar applied=1/1 ; snapshot valid=true ; un seul GetVideoSettings par runtime."
    Write-Log "4) Preuve A/B fond seul (x264 ET NVENC H.264, 2500k CBR, 60 s, 2 Takes min) : débit en baisse attendue, PSNR texte en légère baisse (réf. -2,6 dB CRF corpus compteur — noter si visible sur vraie scène). NE PAS vendre comme le gain +8,84 dB (K, exige Solar)."
    Write-Log "5) Respawn Pulsar (nouveau runtimeInstanceId) : nouveau GetVideoSettings, puis SetSceneHints accepté."
    Write-Log "Rollback : retirer PRISM_SCENE_HINTS_EMIT + respawn Prism -> comportement main bit-identique."
    Set-Verdict "roi_prism" "EN COURS" "Spawn gate-off ouvert — gate on + A/B à compléter"
}

# ---------------------------------------------------------------- Phase 9
function Invoke-Latency {
    Write-Log "=== Phase 9 — Latence Take p95 + zéro-copie (mesure seulement) ==="
    if ($PulsarRepo -eq "") { throw "Passer -PulsarRepo <chemin checkout Pulsar> (doc sonde #253)." }
    $doc = Get-LatencyProbeCommand -RepoPath $PulsarRepo
    Write-Log "Protocole (doc #253, à reprendre tel quel) : 1080p60, RTMP loopback, DÉCODAGE LOGICIEL (pas NVDEC : 153-163 ms, plus lent). Par spawn : 100 Takes de CHAUFFE puis 100 Takes MESURÉS. Métrique : temps jusqu'au PREMIER REPÈRE DÉCODÉ après le Take."
    Write-Log "Règles : p95 <= 78 ms GO ; p95 <= 68 ms gain réel ; gain < 10 ms = bruit ; p95 > 78 ms NO-GO ; écart NVENC vs x264 > 10 ms = investiguer."
    Write-Log "Résultats : une ligne par Take + p50/p95 dans logs\latency_<spawn>.txt (n=100, chiffres bruts)."
    Write-Log "Zéro-copie D3D11 : AUCUN knob, ne rien activer. Mesurer pendant chaque spawn : latence étape encode (télémétrie patch 0016), CPU Pulsar (3x 10 s, voir README), GPU nvidia-smi -l 5 -> logs\gpu_<spawn>.csv. Gate futur -10 ms p95 : aucune décision ce soir."
    Write-Log "Commande CPU (2e fenêtre, 60 s par spawn, répéter 3x) :"
    Write-Log '  $cores = (Get-CimInstance Win32_Processor).NumberOfLogicalProcessors; $prev = Get-Process -Name pulsar; Start-Sleep -Seconds 10; $cur = Get-Process -Id $prev.Id; "CPU% pulsar (10 s) : $([math]::Round((($cur.CPU - $prev.CPU) / 10 / $cores) * 100, 1)) ; WS Mo : $([math]::Round($cur.WorkingSet64 / 1MB, 1))"'
    Write-Log "Commande GPU (3e fenêtre, Ctrl+C à la fin du spawn) :"
    Write-Log '  nvidia-smi --query-gpu=timestamp,utilization.gpu,utilization.memory,memory.used,temperature.gpu,power.draw,encoder.stats.sessionCount,encoder.stats.averageFps,encoder.stats.averageLatency --format=csv -l 5 -f logs\gpu_<spawn>.csv'
    Set-Verdict "latency" "EN COURS" "Doc sonde : $doc — protocole à exécuter par spawn, résultats dans logs\latency_<spawn>.txt"
}

# ---------------------------------------------------------------- Phase 10
function Invoke-Report {
    Write-Log "=== Phase 10 — Rapport ==="
    $v = Get-Verdicts
    $report = Join-Path $PackRoot "RESULTS-PC-2026-12-09.md"
    $lines = @()
    $lines += "# Résultats PC Windows — Pulsar objectif 2, Phase 4 (2026-12-09, pack corrigé phase 6)"
    $lines += ""
    $vmafState = "absent"
    if (Test-Path $VmafModel) { $vmafState = "présent" }
    $lines += "PC : Desktop-6DJBJGG, RTX 3070. VMAF : $vmafState."
    $lines += ""
    $lines += "## Verdicts agrégés (logs\verdicts.json)"
    $lines += ""
    foreach ($prop in $v.PSObject.Properties) {
        $lines += "- **$($prop.Name)** : $($prop.Value.verdict) — $($prop.Value.detail) ($($prop.Value.at))"
    }
    $lines += ""
    $lines += "## Matrice ffmpeg (results_pc_windows.json)"
    $lines += ""
    if (Test-Path (Join-Path $PackRoot "results_pc_windows.json")) {
        $r = Get-Content (Join-Path $PackRoot "results_pc_windows.json") -Raw | ConvertFrom-Json
        foreach ($prop in $r.PSObject.Properties) {
            $m = $prop.Value
            $after = ""
            if ($null -ne $m.psnr_after_take) {
                $after = "après-Take $($m.psnr_after_take."300") / $($m.psnr_after_take."600")"
            }
            $vmafPart = ""
            if ($null -ne $m.vmaf_mean) { $vmafPart = ", VMAF $($m.vmaf_mean)" }
            $lines += "- **$($prop.Name)** : $($m.bitrate_kbps) kbps, PSNR $($m.psnr_avg) dB, texte $($m.psnr_text_band) dB, $after, keyframes $($m.keyframes -join ','), $($m.encode_fps) ips$vmafPart"
        }
    }
    else { $lines += "(results_pc_windows.json absent — matrice non lancée.)" }
    $lines += ""
    $lines += "## À compléter à la main (chiffres bruts, voir RESULTS-TEMPLATE.md)"
    $lines += ""
    $lines += "- GOP 10 : keyint log, keyframes vs Takes, ingest Twitch."
    $lines += "- Voie 3 : 10 critères, un par un."
    $lines += "- Voie 1 : 100 Takes x 3 encodeurs, test ABI."
    $lines += "- ROI Solar / Prism : round-trips, rejets, A/B."
    $lines += "- Latence : p50/p95 par spawn (logs\latency_<spawn>.txt)."
    $lines += "- Zéro-copie : CPU/GPU par spawn (mesure seulement)."
    $lines | Out-File -FilePath $report -Encoding utf8
    Write-Log "Rapport généré : $report — compléter les sections manuelles, puis remettre au coordinateur (ne rien pousser)."
    Set-Verdict "report" "FAIT" $report
}

# ---------------------------------------------------------------- Dispatcher
switch ($Phase) {
    "Prereqs"        { Invoke-Prereqs }
    "Av1Proof"       { Invoke-Av1Proof }
    "Matrix"         { Invoke-Matrix }
    "Builds"         { Invoke-Builds }
    "Gop10"          { Invoke-Gop10 }
    "IdrReconfigure" { Invoke-IdrReconfigure }
    "IdrPatch62"     { Invoke-IdrPatch62 }
    "RoiSolar"       { Invoke-RoiSolar }
    "RoiPrism"       { Invoke-RoiPrism }
    "Latency"        { Invoke-Latency }
    "Report"         { Invoke-Report }
    "All" {
        Invoke-Prereqs
        Invoke-Av1Proof
        Invoke-Matrix
        Write-Log "Phase All : prérequis + preuve AV1 + matrice terminés. ARRÊT avant les builds (présence humaine requise : -PulsarRepo / -PulsarExe, chemins build-win.ps1). Relancer phase par phase : -Phase Builds, Gop10, IdrReconfigure, IdrPatch62, RoiSolar, RoiPrism, Latency, Report." "WARN"
    }
}
Write-Log "Phase $Phase terminée."
