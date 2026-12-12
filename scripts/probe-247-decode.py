from pathlib import Path
import argparse
import collections
from fractions import Fraction
import json
import re
import subprocess as sp

parser = argparse.ArgumentParser(
    description="Check alternating red/green Take recordings against Continuum and H.264 IDRs."
)
parser.add_argument(
    "root", type=Path, help="Probe directory containing rec/*.mp4 and show.journal"
)
parser.add_argument(
    "--expected", type=int, required=True, help="Number of committed Takes"
)
parser.add_argument(
    "--control",
    action="store_true",
    help="Measure the control recording without requiring an IDR at each cut",
)
args = parser.parse_args()
root = args.root
(path,) = (root / "rec").glob("*.mp4")
packets = json.loads(
    sp.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "packet=pos,size,pts,flags:stream=width,height,time_base,r_frame_rate,codec_name,nal_length_size",
            "-of",
            "json",
            str(path),
        ]
    )
)
v = packets["streams"][0]
if v["codec_name"] != "h264" or int(v.get("nal_length_size", 0)) not in (1, 2, 4):
    raise SystemExit("Expected length-prefixed H.264 samples")
data = sp.check_output(
    [
        "ffmpeg",
        "-v",
        "error",
        "-xerror",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-an",
        "-vf",
        "scale=1:1:flags=area",
        "-pix_fmt",
        "rgb24",
        "-fps_mode",
        "passthrough",
        "-f",
        "rawvideo",
        "-",
    ]
)
colors = [
    "r" if r > g + 50 else "g" if g > r + 50 else "?"
    for r, g, b in zip(data[::3], data[1::3], data[2::3])
]
cuts = [
    i
    for i in range(1, len(colors))
    if colors[i] != colors[i - 1] and "?" not in colors[i - 1 : i + 1]
]
# Check cadence independently of frame counts, including the stop boundary.
ordered = sorted(packets["packets"], key=lambda p: int(p["pts"]))
step = 1 / (Fraction(v["time_base"]) * Fraction(v["r_frame_rate"]))
if step < 1:
    raise SystemExit("Insufficient timestamp resolution")
irregular = []
for i, (a, b) in enumerate(zip(ordered, ordered[1:]), 1):
    ticks = int(b["pts"]) - int(a["pts"])
    if ticks <= 0 or abs(ticks - step) >= 1:
        irregular.append({"frame": i, "ticks": ticks})
idr = []
with path.open("rb") as f:
    for i, p in enumerate(ordered):
        f.seek(int(p["pos"]))
        raw = f.read(int(p["size"]))
        j = 0
        while j < len(raw):
            end = j + int(v["nal_length_size"])
            n = int.from_bytes(raw[j:end], "big")
            if n <= 0 or end + n > len(raw):
                raise ValueError(f"Invalid AVCC unit at sample {i}")
            if raw[end] & 31 == 5:
                idr.append(i)
                break
            j = end + n
journal = (root / "show.journal").read_text(encoding="utf-8")
commits = [int(i) for i in re.findall("kind=take_committed;frame_id=(\\d+)", journal)]
if not idr:
    raise SystemExit("No H.264 IDRs found")
deltas = collections.Counter(min(idr, key=lambda j: abs(i - j)) - i for i in cuts)
report = dict(
    video=v,
    decoded=len(colors),
    irregular_intervals=irregular,
    last_cut=cuts[-1] if cuts else None,
    colors=collections.Counter(colors),
    cuts=len(cuts),
    IDR=len(idr),
    offset_IDR_from_cut=deltas,
    commits=len(commits),
    frame_offsets=collections.Counter(a - b for a, b in zip(commits, cuts)),
    unique_intents=len(set(re.findall(r"marker\t(intent-\d+)\t", journal))),
)
print(json.dumps(report))
(root / "decoded.json").write_text(json.dumps(report, indent=2))
(root / "cuts.csv").write_text("frame_id\n" + "".join(str(i) + "\n" for i in cuts))

if (
    args.expected < 1
    or not len(colors) == len(ordered)
    or any(i["ticks"] <= 0 or (cuts and i["frame"] <= cuts[-1]) for i in irregular)
    or "?" in colors
    or not len(cuts) == len(commits) == report["unique_intents"] == args.expected
    or len(report["frame_offsets"]) != 1
    or (not args.control and deltas != {0: args.expected})
):
    raise SystemExit("Failed Take/IDR alignment check")
