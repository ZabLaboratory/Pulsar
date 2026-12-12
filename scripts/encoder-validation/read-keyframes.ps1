# FFprobe may append side data to frame zero in CSV output.
function Read-VideoFrames([string]$Path) {
    $json = & ffprobe -v error -select_streams v:0 -show_entries frame=key_frame -of json -i $Path
    if ($LASTEXITCODE -ne 0) { throw "ffprobe failed for $Path" }
    $frames = ($json -join [Environment]::NewLine | ConvertFrom-Json).frames
    if (-not $frames.Count) { throw "No video frames in $Path" }
    $keys = @(for ($i = 0; $i -lt $frames.Count; $i++) {
        if ($frames[$i].key_frame -eq 1) { $i }
    })
    if (-not $keys.Count) { throw "No keyframes in $Path" }
    [pscustomobject]@{ Count = $frames.Count; Keys = $keys }
}
