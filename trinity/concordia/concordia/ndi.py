"""NDI software gateway backend (Concordia, Pulsar Trinity).

Status 2026-12-11: code complete and unit-tested, NOT yet exercised
against a real NDI runtime. The official NDI SDK is obtained only
after a download form (company e-mail, link sent by e-mail) and
acceptance of the Vizrt NDI SDK licence by the licensee; that
acceptance is Mathias's to give, so no SDK was downloaded, no licence
accepted on his behalf, and no SDK binary/header is committed here.

Design that keeps the licence clean:
- the NDI runtime (libndi) is loaded at run time with dlopen/ctypes
  from a location the operator installed themselves
  (CONCORDIA_NDI_LIB, NDI_RUNTIME_DIR_V6/V5, or standard paths);
- only the public C ABI surface used below is declared, in our own
  words; nothing is copied from SDK headers and nothing is bundled;
- if no runtime is present, every entry point raises
  HardwareUnavailable naming exactly what is missing and how the
  operator obtains it. No frames are ever fabricated.

Once Mathias provides an installed SDK/runtime, scripts/prove_ndi.py
runs a real sender+receiver proof (animated pattern + audio, frames
counted both ends, latency from the sender timecode) and registers
the source in Concordia under a durable identity (see
ndi_logical_name: stable across IP/port changes).

Wire facts that shape deployment (measured/documented, not assumed):
NDI discovery is mDNS (UDP 5353, _ndi._tcp); media runs over TCP
from port 5960 by default (UDP/multicast modes exist in the SDK).
A host where UDP send is blocked (this VM: sendto -> EPERM, measured
2026-12-11) cannot do mDNS discovery; use a Discovery Server
(NDI_DISCOVERY_SERVER) or extra_ips, or run on the VPS/LAN.
"""
from __future__ import annotations

import ctypes
import hashlib
import math
import os
import re
import time
from dataclasses import dataclass

from .interfaces import HardwareUnavailable
from .model import validate_logical_name

OBTAIN_PROCEDURE = (
    "NDI runtime not found. Obtain it as the licensee: fill the "
    "official form at https://ndi.video/for-developers/ (SDK 6.4 at "
    "2026-12-11), follow the download link sent by e-mail, run the "
    "Linux installer and accept the Vizrt NDI SDK licence yourself; "
    "then point CONCORDIA_NDI_LIB at the installed libndi.so (or set "
    "NDI_RUNTIME_DIR_V6). Concordia never downloads or bundles it."
)

# Standard install locations (file names only; operator-installed).
_CANDIDATE_NAMES = ("libndi.so.6", "libndi.so.5", "libndi.so",
                    "Processing.NDI.Lib.x64.dll", "libndi.dylib")
_CANDIDATE_DIRS = (
    "/usr/local/lib", "/usr/lib/x86_64-linux-gnu", "/usr/lib",
    "/opt/ndi/lib", "C:/Program Files/NDI/NDI 6 Runtime/v6",
    "C:/Program Files/NDI/NDI 6 SDK/Lib/x64",
    "/Library/NDI SDK for Apple/lib/macOS",
)


def locate_runtime(env: dict | None = None) -> tuple[str | None, list[str]]:
    """Return (path, searched). Never downloads anything."""
    env = os.environ if env is None else env
    searched: list[str] = []
    explicit = env.get("CONCORDIA_NDI_LIB")
    if explicit:
        searched.append(explicit)
        # dlopen path must be absolute: a relative path would load
        # whatever library the current directory happens to contain.
        if not os.path.isabs(explicit):
            return None, searched
        return (explicit if os.path.isfile(explicit) else None), searched
    for var in ("NDI_RUNTIME_DIR_V6", "NDI_RUNTIME_DIR_V5"):
        base = env.get(var)
        if base:
            for name in _CANDIDATE_NAMES:
                p = os.path.join(base, name)
                searched.append(p)
                if os.path.isfile(p):
                    return p, searched
    for base in _CANDIDATE_DIRS:
        for name in _CANDIDATE_NAMES:
            p = os.path.join(base, name)
            searched.append(p)
            if os.path.isfile(p):
                return p, searched
    return None, searched


# -- durable identity -----------------------------------------------------
# An NDI source advertises p_ndi_name like "HOSTNAME (Camera 1)" and a
# p_url_address like "192.168.1.20:5961". IP/port are transport, not
# identity: the Concordia logical_name derives from the advertised
# name only (slug + short hash of the full name, so two senders whose
# names slugify alike stay distinct), never from the address. An
# operator-chosen logical name always wins (show-stable naming).

def ndi_logical_name(ndi_name: str, operator_name: str | None = None) -> str:
    if operator_name:
        return validate_logical_name(operator_name)
    if not ndi_name or not ndi_name.strip():
        raise ValueError("empty NDI source name")
    slug = re.sub(r"[^A-Za-z0-9]+", "-", ndi_name.strip()).strip("-")
    slug = (slug[:40].rstrip("-") or "ndi-source").lower()
    digest = hashlib.sha256(ndi_name.strip().encode("utf-8")).hexdigest()[:8]
    return validate_logical_name(f"ndi-{slug}-{digest}")


def ndi_essence_set(width: int, height: int, fps_num: int, fps_den: int,
                    audio_rate: int = 48000, audio_channels: int = 2) -> dict:
    """Essence set from MEASURED receiver format, never declared."""
    if width <= 0 or height <= 0 or fps_num <= 0 or fps_den <= 0:
        raise ValueError(f"invalid measured NDI format "
                         f"{width}x{height} {fps_num}/{fps_den}")
    return {
        "video": {"codec": "ndi", "width": width, "height": height,
                  "fps_num": fps_num, "fps_den": fps_den},
        "audio": {"codec": "pcm_f32le", "sample_rate": audio_rate,
                  "channels": audio_channels},
    }


# -- C ABI declarations (public NDIlib surface, declared by us) ----------
class _Source(ctypes.Structure):
    _fields_ = [("p_ndi_name", ctypes.c_char_p),
                ("p_url_address", ctypes.c_char_p)]


class _FindCreate(ctypes.Structure):
    _fields_ = [("show_local_sources", ctypes.c_bool),
                ("p_groups", ctypes.c_char_p),
                ("p_extra_ips", ctypes.c_char_p)]


class _RecvCreateV3(ctypes.Structure):
    _fields_ = [("source_to_connect_to", _Source),
                ("color_format", ctypes.c_int),
                ("bandwidth", ctypes.c_int),
                ("allow_video_fields", ctypes.c_bool),
                ("p_ndi_recv_name", ctypes.c_char_p)]


class _SendCreate(ctypes.Structure):
    _fields_ = [("p_ndi_name", ctypes.c_char_p),
                ("p_groups", ctypes.c_char_p),
                ("clock_video", ctypes.c_bool),
                ("clock_audio", ctypes.c_bool)]


class _VideoFrameV2(ctypes.Structure):
    _fields_ = [("xres", ctypes.c_int), ("yres", ctypes.c_int),
                ("FourCC", ctypes.c_int),
                ("frame_rate_N", ctypes.c_int),
                ("frame_rate_D", ctypes.c_int),
                ("picture_aspect_ratio", ctypes.c_float),
                ("frame_format_type", ctypes.c_int),
                ("timecode", ctypes.c_int64),
                ("p_data", ctypes.POINTER(ctypes.c_uint8)),
                ("line_stride_in_bytes", ctypes.c_int),
                ("p_metadata", ctypes.c_char_p),
                ("timestamp", ctypes.c_int64)]


class _AudioFrameV2(ctypes.Structure):
    _fields_ = [("sample_rate", ctypes.c_int),
                ("no_channels", ctypes.c_int),
                ("no_samples", ctypes.c_int),
                ("timecode", ctypes.c_int64),
                ("p_data", ctypes.POINTER(ctypes.c_float)),
                ("channel_stride_in_bytes", ctypes.c_int),
                ("p_metadata", ctypes.c_char_p)]


# NDIlib enums (values from the public API documentation).
FRAME_NONE, FRAME_ERROR, FRAME_VIDEO, FRAME_AUDIO, FRAME_METADATA = 0, 1, 2, 3, 4
RECV_COLOR_BGRX_BGRA = 0
RECV_BANDWIDTH_HIGHEST = 100
FOURCC_UYVY = (ord("U") | ord("Y") << 8 | ord("V") << 16 | ord("Y") << 24)
FRAME_FORMAT_PROGRESSIVE = 1

_REQUIRED_SYMBOLS = (
    "NDIlib_initialize", "NDIlib_destroy", "NDIlib_version",
    "NDIlib_find_create_v2", "NDIlib_find_destroy",
    "NDIlib_find_wait_for_sources", "NDIlib_find_get_current_sources",
    "NDIlib_recv_create_v3", "NDIlib_recv_destroy",
    "NDIlib_recv_capture_v2", "NDIlib_recv_free_video_v2",
    "NDIlib_recv_free_audio_v2",
    "NDIlib_send_create", "NDIlib_send_destroy",
    "NDIlib_send_send_video_v2", "NDIlib_send_send_audio_v2",
)


@dataclass
class DiscoveredSource:
    ndi_name: str
    url_address: str

    @property
    def logical_name(self) -> str:
        return ndi_logical_name(self.ndi_name)


class NdiRuntime:
    """dlopen'ed operator-installed NDI runtime. Raises, never fakes."""

    def __init__(self, path: str | None = None, env: dict | None = None):
        found, searched = (path, [path]) if path else locate_runtime(env)
        if not found:
            raise HardwareUnavailable(
                OBTAIN_PROCEDURE + f" Searched: {searched}")
        self.path = found
        self.lib = ctypes.CDLL(found)
        missing = [s for s in _REQUIRED_SYMBOLS
                   if not hasattr(self.lib, s)]
        if missing:
            raise HardwareUnavailable(
                f"{found} is not a usable NDI runtime, missing "
                f"symbols: {missing}")
        self._bind()
        if not self.lib.NDIlib_initialize():
            raise HardwareUnavailable(
                "NDIlib_initialize() returned false (CPU/runtime "
                "requirements not met on this host)")
        self.version = self.lib.NDIlib_version().decode(
            "utf-8", "replace")

    def _bind(self) -> None:
        lib = self.lib
        lib.NDIlib_initialize.restype = ctypes.c_bool
        lib.NDIlib_version.restype = ctypes.c_char_p
        lib.NDIlib_find_create_v2.restype = ctypes.c_void_p
        lib.NDIlib_find_create_v2.argtypes = [ctypes.POINTER(_FindCreate)]
        lib.NDIlib_find_wait_for_sources.restype = ctypes.c_bool
        lib.NDIlib_find_wait_for_sources.argtypes = [ctypes.c_void_p,
                                                     ctypes.c_uint32]
        lib.NDIlib_find_get_current_sources.restype = ctypes.POINTER(_Source)
        lib.NDIlib_find_get_current_sources.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        lib.NDIlib_recv_create_v3.restype = ctypes.c_void_p
        lib.NDIlib_recv_create_v3.argtypes = [ctypes.POINTER(_RecvCreateV3)]
        lib.NDIlib_recv_capture_v2.restype = ctypes.c_int
        lib.NDIlib_recv_capture_v2.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_VideoFrameV2),
            ctypes.POINTER(_AudioFrameV2), ctypes.c_void_p,
            ctypes.c_uint32]
        lib.NDIlib_send_create.restype = ctypes.c_void_p
        lib.NDIlib_send_create.argtypes = [ctypes.POINTER(_SendCreate)]
        lib.NDIlib_send_send_video_v2.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_VideoFrameV2)]
        lib.NDIlib_send_send_audio_v2.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(_AudioFrameV2)]
        for name in ("NDIlib_destroy", "NDIlib_find_destroy",
                     "NDIlib_recv_destroy", "NDIlib_send_destroy",
                     "NDIlib_recv_free_video_v2",
                     "NDIlib_recv_free_audio_v2"):
            getattr(lib, name).restype = None

    def close(self) -> None:
        self.lib.NDIlib_destroy()

    def discover(self, timeout_ms: int = 5000,
                 extra_ips: str | None = None) -> list[DiscoveredSource]:
        create = _FindCreate(True, None,
                             extra_ips.encode() if extra_ips else None)
        finder = self.lib.NDIlib_find_create_v2(ctypes.byref(create))
        if not finder:
            raise HardwareUnavailable("NDIlib_find_create_v2 returned NULL")
        try:
            self.lib.NDIlib_find_wait_for_sources(finder, timeout_ms)
            count = ctypes.c_uint32(0)
            sources = self.lib.NDIlib_find_get_current_sources(
                finder, ctypes.byref(count))
            out = []
            if not sources:
                return out
            for i in range(min(count.value, 10000)):
                s = sources[i]
                out.append(DiscoveredSource(
                    (s.p_ndi_name or b"").decode("utf-8", "replace"),
                    (s.p_url_address or b"").decode("utf-8", "replace")))
            return out
        finally:
            self.lib.NDIlib_find_destroy(finder)


def _uyvy_pattern(width: int, height: int, frame_index: int) -> bytes:
    """Animated UYVY frame: moving vertical bar + frame counter in the
    first macro-pixels, so the receiver can verify motion and order."""
    stride = width * 2
    buf = bytearray(stride * height)
    bar = (frame_index * 8) % max(width - 16, 1)
    for y in range(height):
        row = y * stride
        for x in range(0, width, 2):
            u, y0, v, y1 = 128, 64, 128, 64
            if bar <= x < bar + 16:
                y0 = y1 = 220
            o = row + x * 2
            buf[o:o + 4] = bytes((u, y0, v, y1))
    # Counter: 32 bits across the first 16 macro-pixels' luma (16/235).
    for bit in range(32):
        x = bit * 2
        val = 235 if (frame_index >> bit) & 1 else 16
        buf[x * 2 + 1] = val
        buf[x * 2 + 3] = val
    return bytes(buf)


def _decode_counter(data: bytes, stride: int) -> int | None:
    if stride < 128 or len(data) < stride:
        return None
    value = 0
    for bit in range(32):
        if data[bit * 4 + 1] > 128:
            value |= 1 << bit
    return value


def run_sender_receiver_proof(runtime: NdiRuntime, seconds: float = 10.0,
                              width: int = 640, height: int = 360,
                              fps: int = 30,
                              source_name: str = "Concordia-Proof",
                              on_frame=None) -> dict:
    """Real NDI sender + receiver on this host/LAN. Counts both ends,
    measures latency from the sender timecode (100 ns units, set from
    the monotonic clock; same-host proof only for that figure)."""
    lib = runtime.lib
    send_create = _SendCreate(source_name.encode(), None, True, True)
    sender = lib.NDIlib_send_create(ctypes.byref(send_create))
    if not sender:
        raise HardwareUnavailable("NDIlib_send_create returned NULL")
    try:
        found = []
        deadline = time.monotonic() + 10.0
        while time.monotonic() < deadline:
            # Exact "(name)" suffix match: a foreign LAN sender whose
            # name merely contains ours must not be picked instead.
            found = [s for s in runtime.discover(2000)
                     if s.ndi_name.rstrip().endswith(f"({source_name})")]
            if found:
                break
        if not found:
            raise HardwareUnavailable(
                f"sender {source_name!r} created but never discovered "
                "(mDNS/UDP blocked on this host? use Discovery Server "
                "or a LAN/VPS host)")
        target = found[0]
        recv_create = _RecvCreateV3(
            _Source(target.ndi_name.encode(),
                    target.url_address.encode() or None),
            RECV_COLOR_BGRX_BGRA, RECV_BANDWIDTH_HIGHEST, True,
            b"Concordia-Proof-Recv")
        receiver = lib.NDIlib_recv_create_v3(ctypes.byref(recv_create))
        if not receiver:
            raise HardwareUnavailable("NDIlib_recv_create_v3 returned NULL")
        try:
            return _pump(lib, sender, receiver, target, seconds,
                         width, height, fps, on_frame)
        finally:
            lib.NDIlib_recv_destroy(receiver)
    finally:
        lib.NDIlib_send_destroy(sender)


def _pump(lib, sender, receiver, target, seconds, width, height, fps,
          on_frame) -> dict:
    total = int(seconds * fps)
    samples_per_frame = 48000 // fps
    sent_v = sent_a = recv_v = recv_a = 0
    counters: list[int] = []
    latencies_ms: list[float] = []
    measured = None
    start = time.monotonic()
    for index in range(total):
        frame = _uyvy_pattern(width, height, index)
        buf = (ctypes.c_uint8 * len(frame)).from_buffer_copy(frame)
        video = _VideoFrameV2(
            width, height, FOURCC_UYVY, fps, 1, width / height,
            FRAME_FORMAT_PROGRESSIVE, time.monotonic_ns() // 100,
            buf, width * 2, None, 0)
        lib.NDIlib_send_send_video_v2(sender, ctypes.byref(video))
        sent_v += 1
        audio_data = (ctypes.c_float * (samples_per_frame * 2))()
        for i in range(samples_per_frame):
            s = 0.25 * math.sin(2 * math.pi * 440 *
                                (index * samples_per_frame + i) / 48000)
            audio_data[i] = s
            audio_data[samples_per_frame + i] = s
        audio = _AudioFrameV2(48000, 2, samples_per_frame,
                              time.monotonic_ns() // 100, audio_data,
                              samples_per_frame * 4, None)
        lib.NDIlib_send_send_audio_v2(sender, ctypes.byref(audio))
        sent_a += 1
        # Drain whatever the receiver has (non-blocking-ish).
        while True:
            rv, ra = _VideoFrameV2(), _AudioFrameV2()
            kind = lib.NDIlib_recv_capture_v2(
                receiver, ctypes.byref(rv), ctypes.byref(ra), None, 0)
            if kind == FRAME_VIDEO:
                recv_v += 1
                measured = (rv.xres, rv.yres, rv.frame_rate_N,
                            rv.frame_rate_D)
                stride = rv.line_stride_in_bytes
                # Validate SDK-reported geometry before string_at:
                # a buggy/hostile sender must not size our allocation.
                if not rv.p_data or not (0 < rv.xres <= 16384) \
                        or not (0 < rv.yres <= 16384) \
                        or not (0 < stride <= 1 << 20) \
                        or stride * rv.yres > (256 << 20):
                    lib.NDIlib_recv_free_video_v2(
                        receiver, ctypes.byref(rv))
                    continue
                raw = ctypes.string_at(rv.p_data, stride * rv.yres)
                # Counter survives only if the SDK delivered UYVY-like
                # luma; BGRX conversion destroys it, so this is a
                # best-effort order check, never a pass criterion.
                counter = _decode_counter(raw, stride)
                if counter is not None and counter < total:
                    counters.append(counter)
                if rv.timecode:
                    lat = (time.monotonic_ns() // 100 - rv.timecode) / 1e4
                    if 0 <= lat < 60000:
                        latencies_ms.append(lat)
                if on_frame:
                    on_frame("video", rv, raw, target)
                lib.NDIlib_recv_free_video_v2(receiver, ctypes.byref(rv))
            elif kind == FRAME_AUDIO:
                recv_a += 1
                if on_frame:
                    on_frame("audio", ra, None, target)
                lib.NDIlib_recv_free_audio_v2(receiver, ctypes.byref(ra))
            elif kind == FRAME_ERROR:
                raise HardwareUnavailable("NDI receiver reported error")
            else:
                break
        # Pace to fps (sender clock_video also paces inside the SDK).
        expected = start + (index + 1) / fps
        time.sleep(max(0.0, expected - time.monotonic()))
    # Final drain, up to 2 s.
    drain_end = time.monotonic() + 2.0
    while time.monotonic() < drain_end and recv_v < sent_v:
        rv, ra = _VideoFrameV2(), _AudioFrameV2()
        kind = lib.NDIlib_recv_capture_v2(
            receiver, ctypes.byref(rv), ctypes.byref(ra), None, 200)
        if kind == FRAME_VIDEO:
            recv_v += 1
            measured = (rv.xres, rv.yres, rv.frame_rate_N, rv.frame_rate_D)
            lib.NDIlib_recv_free_video_v2(receiver, ctypes.byref(rv))
        elif kind == FRAME_AUDIO:
            recv_a += 1
            lib.NDIlib_recv_free_audio_v2(receiver, ctypes.byref(ra))
    latencies_ms.sort()
    return {
        "ndi_name": target.ndi_name,
        "url_address": target.url_address,
        "logical_name": target.logical_name,
        "sent_video": sent_v, "sent_audio": sent_a,
        "received_video": recv_v, "received_audio": recv_a,
        "measured_format": measured,
        "counters_seen": len(counters),
        "latency_ms_p50": (latencies_ms[len(latencies_ms) // 2]
                           if latencies_ms else None),
        "latency_ms_p95": (latencies_ms[int(len(latencies_ms) * 0.95)]
                           if latencies_ms else None),
        "wall_seconds": round(time.monotonic() - start, 3),
    }
