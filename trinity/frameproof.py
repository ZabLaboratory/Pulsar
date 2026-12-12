"""Qualification only. Read a short loop or a 16-bit gateway sequence from decoded Studio Program pixels."""

from pathlib import Path
import subprocess as sp


_CYCLE = 16
_BLOCK = 32
_X = _Y = 64
_CELLS = 10  # Fixed white/black sync, then four bits with their complements.


def mark(out, show, *, gateways=False):
    """Prepare the top key for a 16-picture loop or the Go counter writer."""
    width, height = show["Width"], show["Height"]
    source = show["Sources"][7]
    if (
        source["Video"] != "c7"
        or not source["Loop"]
        or show["Cues"][0]["Keys"][-1] != 7
    ):
        raise ValueError("Expected the looping c7 top key")
    if width < _X + _CELLS * _BLOCK or height < _Y + _BLOCK:
        raise ValueError("Studio fixture is too small for the sequence strip")
    path = Path(out) / "c7"
    if path.stat().st_size != width * height * 4:
        raise ValueError("Expected a single BGRA fixture picture")
    picture = bytearray(path.read_bytes())
    with path.open("wb") as stream:
        for tick in range(1 if gateways else _CYCLE):
            bits = [1] + [(tick >> bit) & 1 for bit in range(4)]
            row = b"".join(
                bytes((level, level, level, 255)) * _BLOCK
                for bit in bits
                for level in (bit * 255, (1 - bit) * 255)
            )
            for y in range(_Y, _Y + _BLOCK):
                start = (y * width + _X) * 4
                picture[start : start + len(row)] = row
            stream.write(picture)


def _decode(cells):
    # Reject ambiguous levels, bad sync and any missing complement.
    if cells[0] < 192 or cells[1] > 63:
        return None
    tick = 0
    for bit, (a, b) in enumerate(zip(cells[2::2], cells[3::2])):
        if a >= 192 and b <= 63:
            tick |= 1 << bit
        elif a > 63 or b < 192:
            return None
    return tick


def _summary(ticks, anomalies=None, cycle=_CYCLE):
    consecutive = repeats = jumps = invalid = longest = run = 0
    previous = None
    for i, current in enumerate(ticks):
        if current is None:
            invalid += 1
            run = 0
        elif previous is None:
            run = 1
        elif current == (previous + 1) % cycle:
            consecutive += 1
            run += 1
        else:
            if current == previous:
                repeats += 1
            else:
                jumps += 1
            run = 1
        if (
            anomalies is not None
            and len(anomalies) < 16
            and (current is None or (previous is not None and run == 1))
        ):
            anomalies.append(dict(index=i, previous=previous, current=current))
        longest = max(longest, run)
        previous = current
    return dict(
        frames=len(ticks),
        valid=len(ticks) - invalid,
        invalid=invalid,
        consecutive=consecutive,
        repeats=repeats,
        jumps=jumps,
        longest=longest,
    )


def measure(recording, *, gateways=False):
    """Count adjacent decoded ticks, without inventing frames across PTS gaps."""
    # Each bit has a complementary cell. Live sources span the full show.
    cells, cycle = (34, 65536) if gateways else (_CELLS, _CYCLE)
    strip = f"crop={cells * _BLOCK}:{_BLOCK}:{_X}:{_Y},scale={cells}:1:flags=area"
    raw = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            recording,
            "-map",
            "0:v:0",
            "-vf",
            strip,
            "-pix_fmt",
            "gray",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            "1:1000",
            "-f",
            "rawvideo",
            "-",
        ]
    )
    if not raw or len(raw) % cells:
        raise ValueError("Missing or incomplete decoded sequence strip")
    ticks = [_decode(raw[i : i + cells]) for i in range(0, len(raw), cells)]
    anomalies = []
    return dict(
        _summary(ticks, anomalies, cycle),
        cycle=cycle,
        first=ticks[:16],
        last=ticks[-16:],
        before=_summary(ticks[:60], cycle=cycle),
        after=_summary(ticks[-60:], cycle=cycle),
        anomalies=anomalies,
    )
