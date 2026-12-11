"""Software ST 2110-20 video essence for Concordia -- honest scope.

Real wire format, software transport:
- RTP/UDP, payload format RFC 4175 (the ST 2110-20 payload), sampling
  YCbCr-4:2:2, depth 10 (also 8), one scan-line segment per packet
  (valid RFC 4175; ST 2110-20 packetization allows multiple segments,
  we keep one for clarity at small raster).
- RTP timestamps per ST 2110-10: 90 kHz clock whose epoch is the PTP
  epoch, i.e. ts = floor(ptp_time_ns * 90000 / 1e9) mod 2^32, marker
  bit on the last packet of a frame.
- SDP per ST 2110-20 (sampling/width/height/exactframerate/depth/TCS/
  colorimetry/PM/SSN/TP + ts-refclk + mediaclk).

Not claimed: multicast essence routing, NMOS IS-04/05, ST 2022-7
redundancy, NIC PTP timestamping, traffic shaping conformance
(2110TPN is declared in SDP as the *intent*; pacing is software
frame-spread, not hardware-shaped), or any broadcast raster/rate.
Transport here is unicast UDP on a test link; the essence bytes,
packetization, timestamps and Concordia ingestion are real and
measured. Sources are stamped ``ptp-soft:<domain>`` (see ptp_soft).
"""
from __future__ import annotations

import hashlib
import socket
import struct
import time
from dataclasses import dataclass, field

RTP_CLOCK_HZ = 90_000
DEFAULT_PAYLOAD_TYPE = 96


@dataclass(frozen=True)
class VideoFormat:
    width: int = 320
    height: int = 240
    fps_num: int = 25
    fps_den: int = 1
    depth: int = 10            # 8 or 10
    sampling: str = "YCbCr-4:2:2"

    def __post_init__(self):
        if self.width % 2:
            raise ValueError("4:2:2 width must be even")
        if self.depth not in (8, 10):
            raise ValueError("depth 8 or 10 only (software scope)")

    @property
    def fps(self) -> float:
        return self.fps_num / self.fps_den

    @property
    def pgroups_per_line(self) -> int:
        return self.width // 2          # 1 pgroup = 2 pixels, 4:2:2

    @property
    def pgroup_bytes(self) -> int:
        # 4 samples/pgroup (Cb,Y,Cr,Y): depth8 -> 4 B, depth10 -> 5 B
        return 4 * self.depth // 8

    @property
    def line_bytes(self) -> int:
        return self.pgroups_per_line * self.pgroup_bytes

    @property
    def frame_bytes(self) -> int:
        return self.line_bytes * self.height

    @property
    def payload_bitrate_bps(self) -> float:
        return self.frame_bytes * 8 * self.fps

    def essence_set(self) -> dict:
        return {"video": {
            "standard": "ST2110-20", "sampling": self.sampling,
            "width": self.width, "height": self.height,
            "fps": f"{self.fps_num}/{self.fps_den}",
            "depth": self.depth, "colorimetry": "BT709",
            "tcs": "SDR", "scan": "progressive",
            "rtp_clock_hz": RTP_CLOCK_HZ}}


def pack_pgroups(samples: list[int], depth: int) -> bytes:
    """Pack 4:2:2 sample quads (Cb,Y,Cr,Y)* into RFC 4175 pgroups."""
    if len(samples) % 4:
        raise ValueError("samples must be whole pgroups (x4)")
    if depth == 8:
        return bytes(s & 0xFF for s in samples)
    out = bytearray()
    for i in range(0, len(samples), 4):
        a, b, c, d = (s & 0x3FF for s in samples[i:i + 4])
        v = (a << 30) | (b << 20) | (c << 10) | d
        out += v.to_bytes(5, "big")
    return bytes(out)


def unpack_pgroups(data: bytes, depth: int) -> list[int]:
    if depth == 8:
        return list(data)
    if len(data) % 5:
        raise ValueError("10-bit data must be whole 5-byte pgroups")
    out = []
    for i in range(0, len(data), 5):
        v = int.from_bytes(data[i:i + 5], "big")
        out += [(v >> 30) & 0x3FF, (v >> 20) & 0x3FF,
                (v >> 10) & 0x3FF, v & 0x3FF]
    return out


_BASE_FRAME_CACHE: dict = {}


def _base_frame(fmt: VideoFormat) -> bytes:
    """Static gradient frame, built once (pure-Python per-pixel
    generation of every frame was measured at ~70 ms/frame on a
    loaded host -- the sender fell to 9 fps; see proof report)."""
    key = (fmt.width, fmt.height, fmt.depth)
    if key not in _BASE_FRAME_CACHE:
        maxv = (1 << fmt.depth) - 1
        lines = []
        for y in range(fmt.height):
            samples = []
            for pg in range(fmt.pgroups_per_line):
                x = pg * 2
                cb = (128 + (x & 0x3F) - 32) * maxv // 255
                cr = (128 + (y & 0x3F) - 32) * maxv // 255
                y0 = ((x * 2 + y) & 0xFF) * maxv // 255
                y1 = (((x + 1) * 2 + y) & 0xFF) * maxv // 255
                samples += [cb, y0, cr, y1]
            lines.append(pack_pgroups(samples, fmt.depth))
        _BASE_FRAME_CACHE[key] = b"".join(lines)
    return _BASE_FRAME_CACHE[key]


def make_test_frame(fmt: VideoFormat, frame_index: int) -> bytes:
    """Deterministic frame: cached gradient + frame index encoded in
    Y samples of the first 8 pgroups (receiver verifies byte-exact
    in-band, no side channel) + one inverted line moving with the
    index so consecutive frames differ beyond the header."""
    frame = bytearray(_base_frame(fmt))
    line = frame_index % fmt.height
    start = line * fmt.line_bytes
    frame[start:start + fmt.line_bytes] = bytes(
        b ^ 0xFF for b in frame[start:start + fmt.line_bytes])
    head = unpack_pgroups(bytes(frame[:8 * fmt.pgroup_bytes]),
                          fmt.depth)
    for i in range(4):
        byte = (frame_index >> (8 * i)) & 0xFF
        head[i * 8 + 1] = byte << (fmt.depth - 8)
        head[i * 8 + 5] = (byte ^ 0xFF) << (fmt.depth - 8)
    frame[:8 * fmt.pgroup_bytes] = pack_pgroups(head, fmt.depth)
    return bytes(frame)


def frame_index_of(fmt: VideoFormat, frame: bytes) -> int:
    head = unpack_pgroups(frame[:8 * fmt.pgroup_bytes], fmt.depth)
    idx = 0
    for i in range(4):
        byte = head[i * 8 + 1] >> (fmt.depth - 8)
        check = head[i * 8 + 5] >> (fmt.depth - 8)
        if check != (byte ^ 0xFF):
            raise ValueError("frame index check bytes mismatch")
        idx |= byte << (8 * i)
    return idx


def ptp_ns_to_rtp_ts(ptp_ns: int) -> int:
    """ST 2110-10: RTP timestamp from PTP epoch time, 90 kHz."""
    return (int(ptp_ns) * RTP_CLOCK_HZ // 1_000_000_000) & 0xFFFFFFFF


def rtp_ts_to_ptp_ns_near(rtp_ts: int, reference_ns: int) -> int:
    """Unwrap a 90 kHz RTP timestamp to PTP ns near a reference time
    (the 32-bit wrap period is ~13.26 h at 90 kHz)."""
    period_ticks = 1 << 32
    ref_ticks = reference_ns * RTP_CLOCK_HZ // 1_000_000_000
    base = ref_ticks - (ref_ticks & 0xFFFFFFFF)
    candidates = [base - period_ticks + rtp_ts, base + rtp_ts,
                  base + period_ticks + rtp_ts]
    best = min(candidates, key=lambda c: abs(c - ref_ticks))
    return best * 1_000_000_000 // RTP_CLOCK_HZ


def packetize_frame(fmt: VideoFormat, frame: bytes, rtp_ts: int,
                    seq_start: int, ssrc: int,
                    payload_type: int = DEFAULT_PAYLOAD_TYPE,
                    extended_seq: int = 0,
                    max_segment_bytes: int = 1200) -> list[bytes]:
    """RFC 4175 packets: extended seq + segment header(s) + essence.
    A scan line longer than max_segment_bytes is split into several
    packets, each carrying one segment with its pgroup offset (so
    640-wide 10-bit lines of 1600 B never IP-fragment at MTU 1500).
    Marker bit on the last packet of the frame."""
    if len(frame) != fmt.frame_bytes:
        raise ValueError(f"frame {len(frame)} B != {fmt.frame_bytes}")
    chunk = (max_segment_bytes // fmt.pgroup_bytes) * fmt.pgroup_bytes
    segments = []  # (line, offset_pgroups, payload)
    for line in range(fmt.height):
        line_data = frame[line * fmt.line_bytes:(line + 1)
                          * fmt.line_bytes]
        for off in range(0, fmt.line_bytes, chunk):
            segments.append((line, off // fmt.pgroup_bytes,
                             line_data[off:off + chunk]))
    packets = []
    for i, (line, offset, payload) in enumerate(segments):
        marker = 1 if i == len(segments) - 1 else 0
        rtp = struct.pack(
            ">BBHII", 0x80, (marker << 7) | payload_type,
            (seq_start + i) & 0xFFFF, rtp_ts & 0xFFFFFFFF, ssrc)
        seg = struct.pack(">HHH", len(payload), line & 0x7FFF,
                          offset & 0x7FFF)
        packets.append(rtp + struct.pack(">H", extended_seq) + seg
                       + payload)
    return packets


@dataclass
class RtpPacket:
    marker: bool
    payload_type: int
    sequence: int
    timestamp: int
    ssrc: int
    segments: list          # (line, offset_pgroups, data bytes)


def parse_rtp(data: bytes) -> RtpPacket:
    if len(data) < 12 + 2 + 6:
        raise ValueError(f"RTP packet too short: {len(data)} B")
    if data[0] >> 6 != 2:
        raise ValueError("RTP version != 2")
    marker = bool(data[1] & 0x80)
    pt = data[1] & 0x7F
    seq, ts, ssrc = struct.unpack(">HII", data[2:12])
    # RFC 4175 payload: extended seq, then segment headers until the
    # continuation bit (top bit of offset field) is 0 on the last.
    pos = 14
    headers = []
    while True:
        if pos + 6 > len(data):
            raise ValueError("truncated RFC4175 segment header")
        length, line_field, offset_field = struct.unpack(
            ">HHH", data[pos:pos + 6])
        pos += 6
        headers.append((length, line_field & 0x7FFF,
                        offset_field & 0x7FFF))
        if not (offset_field & 0x8000):
            break
    segments = []
    for length, line, offset in headers:
        if pos + length > len(data):
            raise ValueError("truncated RFC4175 segment data")
        segments.append((line, offset, data[pos:pos + length]))
        pos += length
    return RtpPacket(marker, pt, seq, ts, ssrc, segments)


def build_sdp(fmt: VideoFormat, dest_ip: str, port: int,
              gm_identity: str = "00-00-00-00-00-00-00-00",
              domain: int = 127, session_name: str = "concordia-2110",
              payload_type: int = DEFAULT_PAYLOAD_TYPE) -> str:
    """ST 2110-20 SDP. ts-refclk names the (software) PTP grandmaster;
    the '-soft' honesty lives in Concordia's clock_domain, SDP has no
    such field -- the report says so."""
    lines = [
        "v=0",
        f"o=- 0 0 IN IP4 {dest_ip}",
        f"s={session_name}",
        f"c=IN IP4 {dest_ip}/64",
        "t=0 0",
        f"m=video {port} RTP/AVP {payload_type}",
        f"a=rtpmap:{payload_type} raw/90000",
        (f"a=fmtp:{payload_type} sampling={fmt.sampling}; "
         f"width={fmt.width}; height={fmt.height}; "
         f"exactframerate={fmt.fps_num}/{fmt.fps_den}; "
         f"depth={fmt.depth}; TCS=SDR; colorimetry=BT709; "
         f"PM=2110GPM; SSN=ST2110-20:2017; TP=2110TPN;"),
        f"a=ts-refclk:ptp=IEEE1588-2008:{gm_identity}:{domain}",
        "a=mediaclk:direct=0",
    ]
    return "\r\n".join(lines) + "\r\n"


@dataclass
class ReceivedFrame:
    rtp_timestamp: int
    ptp_time_ns: int
    frame_index: int | None
    data: bytes
    complete: bool
    lines_received: int
    first_packet_wall_ns: int
    last_packet_wall_ns: int
    byte_exact: bool | None = None


@dataclass
class ReceiverStats:
    packets_received: int = 0
    packets_lost_seq: int = 0       # by RTP sequence gaps
    packets_duplicate: int = 0
    bytes_received: int = 0
    frames_complete: int = 0
    frames_incomplete: int = 0
    frames_byte_exact: int = 0
    frames_mismatch: int = 0
    jitter_ns_rfc3550: float = 0.0
    frames: list = field(default_factory=list)

    def summary(self) -> dict:
        total = self.packets_received + self.packets_lost_seq
        return {
            "packets_received": self.packets_received,
            "packets_lost_seq": self.packets_lost_seq,
            "packet_loss_ratio": (self.packets_lost_seq / total
                                  if total else None),
            "packets_duplicate": self.packets_duplicate,
            "bytes_received": self.bytes_received,
            "frames_complete": self.frames_complete,
            "frames_incomplete": self.frames_incomplete,
            "frames_byte_exact": self.frames_byte_exact,
            "frames_mismatch": self.frames_mismatch,
            "jitter_ms_rfc3550": self.jitter_ns_rfc3550 / 1e6,
        }


class St2110Receiver:
    """Reassembles RFC 4175 frames, counts loss/jitter, verifies the
    deterministic pattern in-band. Optional Concordia store sink."""

    MAX_ASSEMBLIES = 8        # concurrent partial frames retained
    MAX_RETAINED_FRAMES = 512  # stats.frames tail (data included)

    def __init__(self, fmt: VideoFormat, verify_pattern: bool = True,
                 expected_ssrc: int | None = None):
        self.fmt = fmt
        self.verify_pattern = verify_pattern
        self.expected_ssrc = expected_ssrc
        self.stats = ReceiverStats()
        self._frames: dict[int, dict] = {}   # rtp_ts -> assembly
        self._last_seq: int | None = None
        self._seen_seq: set[int] = set()
        self._prev_transit_ns: int | None = None
        self._jitter_ns = 0.0

    def feed(self, data: bytes, arrival_wall_ns: int) -> ReceivedFrame | None:
        pkt = parse_rtp(data)
        if self.expected_ssrc is not None \
                and pkt.ssrc != self.expected_ssrc:
            return None  # foreign sender on the essence port: ignore
        st = self.stats
        st.packets_received += 1
        st.bytes_received += len(data)
        # sequence accounting (16-bit wrap aware enough for a proof run)
        if pkt.sequence in self._seen_seq:
            st.packets_duplicate += 1
        self._seen_seq.add(pkt.sequence)
        if self._last_seq is not None:
            expected = (self._last_seq + 1) & 0xFFFF
            if pkt.sequence != expected:
                gap = (pkt.sequence - expected) & 0xFFFF
                if gap < 32768:
                    st.packets_lost_seq += gap
        if self._last_seq is None or \
                ((pkt.sequence - self._last_seq) & 0xFFFF) < 32768:
            self._last_seq = pkt.sequence
        # RFC 3550 interarrival jitter on frame-marker packets is too
        # sparse; compute per packet: transit = arrival - rtp time.
        rtp_ns = rtp_ts_to_ptp_ns_near(pkt.timestamp, arrival_wall_ns)
        transit = arrival_wall_ns - rtp_ns
        if self._prev_transit_ns is not None:
            d = abs(transit - self._prev_transit_ns)
            self._jitter_ns += (d - self._jitter_ns) / 16.0
            st.jitter_ns_rfc3550 = self._jitter_ns
        self._prev_transit_ns = transit

        asm = self._frames.get(pkt.timestamp)
        if asm is None:
            # Bound concurrent assemblies: distinct RTP timestamps
            # without markers must not exhaust memory (each assembly
            # can hold a full frame). Evict oldest as incomplete.
            while len(self._frames) >= self.MAX_ASSEMBLIES:
                self._finish(next(iter(self._frames)))
            asm = {"lines": {}, "first": arrival_wall_ns,
                   "last": arrival_wall_ns}
            self._frames[pkt.timestamp] = asm
        for line, offset, payload in pkt.segments:
            if line >= self.fmt.height:
                continue
            buf = asm["lines"].get(line)
            if buf is None:
                buf = asm["lines"][line] = bytearray(
                    self.fmt.line_bytes)
                asm.setdefault("filled", {})[line] = 0
            start = offset * self.fmt.pgroup_bytes
            if start + len(payload) <= self.fmt.line_bytes:
                buf[start:start + len(payload)] = payload
                # Track covered intervals, not byte counts: duplicate
                # segments must not fake completeness over zero holes.
                asm.setdefault("cover", {}).setdefault(line, []).append(
                    (start, start + len(payload)))
        asm["last"] = arrival_wall_ns
        if pkt.marker:
            return self._finish(pkt.timestamp)
        return None

    def _finish(self, rtp_ts: int) -> ReceivedFrame:
        asm = self._frames.pop(rtp_ts)
        lines = asm["lines"]
        cover = asm.get("cover", {})

        def covered(i: int) -> int:
            total, cur_lo, cur_hi = 0, None, None
            for lo, hi in sorted(cover.get(i, [])):
                if cur_lo is None:
                    cur_lo, cur_hi = lo, hi
                elif lo <= cur_hi:
                    cur_hi = max(cur_hi, hi)
                else:
                    total += cur_hi - cur_lo
                    cur_lo, cur_hi = lo, hi
            if cur_lo is not None:
                total += cur_hi - cur_lo
            return total

        complete = len(lines) == self.fmt.height and all(
            covered(i) >= self.fmt.line_bytes
            for i in range(self.fmt.height))
        data = b"".join(bytes(lines.get(
            i, b"\x00" * self.fmt.line_bytes))
            for i in range(self.fmt.height))
        frame = ReceivedFrame(
            rtp_timestamp=rtp_ts,
            ptp_time_ns=rtp_ts_to_ptp_ns_near(rtp_ts, asm["first"]),
            frame_index=None, data=data, complete=complete,
            lines_received=len(lines),
            first_packet_wall_ns=asm["first"],
            last_packet_wall_ns=asm["last"])
        if complete:
            self.stats.frames_complete += 1
            try:
                frame.frame_index = frame_index_of(self.fmt, data)
            except ValueError:
                frame.frame_index = None
            if self.verify_pattern and frame.frame_index is not None:
                expected = make_test_frame(self.fmt, frame.frame_index)
                frame.byte_exact = (hashlib.sha256(data).digest()
                                    == hashlib.sha256(expected).digest())
                if frame.byte_exact:
                    self.stats.frames_byte_exact += 1
                else:
                    self.stats.frames_mismatch += 1
        else:
            self.stats.frames_incomplete += 1
        self.stats.frames.append(frame)
        if len(self.stats.frames) > self.MAX_RETAINED_FRAMES:
            del self.stats.frames[:-self.MAX_RETAINED_FRAMES]
        return frame

    def flush_incomplete(self) -> list:
        return [self._finish(ts) for ts in list(self._frames)]


def send_frames(fmt: VideoFormat, dest_ip: str, port: int,
                frames: int, ssrc: int = 0x21100001,
                clock_ns=time.time_ns, pace: bool = True,
                start_frame_index: int = 0,
                multicast_iface_ip: str | None = None) -> dict:
    """Send `frames` deterministic frames, RTP ts from clock_ns()
    (the PTP-disciplined or system clock = grandmaster time here).
    Packets of a frame are spread over 90% of the frame period
    (software pacing, not hardware traffic shaping)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 4 * 1024 * 1024)
    if multicast_iface_ip:
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                        socket.inet_aton(multicast_iface_ip))
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
    period_s = fmt.fps_den / fmt.fps_num
    seq = 0
    ext_seq = 0
    packets = 0
    bytes_sent = 0
    cpu0 = time.process_time()
    wall0 = time.monotonic()
    frame_start_offsets_ms = []
    first_ptp_ns = None
    for i in range(frames):
        target = wall0 + i * period_s
        if pace:
            delay = target - time.monotonic()
            if delay > 0:
                time.sleep(delay)
        frame_start_offsets_ms.append(
            (time.monotonic() - target) * 1000.0)
        ptp_ns = clock_ns()
        if first_ptp_ns is None:
            first_ptp_ns = ptp_ns
        frame = make_test_frame(fmt, start_frame_index + i)
        pkts = packetize_frame(fmt, frame, ptp_ns_to_rtp_ts(ptp_ns),
                               seq, ssrc, extended_seq=ext_seq)
        seq = (seq + len(pkts)) & 0xFFFF
        ext_seq = (ext_seq + 1) & 0xFFFF
        pkt_interval = (period_s * 0.9 / len(pkts)) if pace else 0
        next_pkt = time.monotonic()
        for pkt in pkts:
            if pace:
                wait = next_pkt - time.monotonic()
                if wait > 0.0002:
                    time.sleep(wait)
                next_pkt += pkt_interval
            sock.sendto(pkt, (dest_ip, port))
            packets += 1
            bytes_sent += len(pkt)
    wall_s = time.monotonic() - wall0
    cpu_s = time.process_time() - cpu0
    sock.close()
    offs = frame_start_offsets_ms
    return {
        "frames_sent": frames, "packets_sent": packets,
        "bytes_sent": bytes_sent, "wall_s": wall_s,
        "cpu_s_process": cpu_s,
        "cpu_percent_of_one_core": 100.0 * cpu_s / wall_s if wall_s else None,
        "achieved_fps": frames / wall_s if wall_s else None,
        "wire_bitrate_mbps": bytes_sent * 8 / wall_s / 1e6 if wall_s else None,
        "payload_bitrate_mbps_nominal": fmt.payload_bitrate_bps / 1e6,
        "frame_bytes": fmt.frame_bytes,
        "first_ptp_ns": first_ptp_ns,
        "frame_start_offset_ms": {
            "mean": sum(offs) / len(offs), "max": max(offs),
            "min": min(offs)},
    }


def register_st2110_source(store, logical_name: str, fmt: VideoFormat,
                           domain: int = 127):
    """Concordia identity for the software 2110 essence. The clock
    label says 'ptp-soft', never 'ptp': software timestamps only."""
    return store.register_source(
        logical_name, f"ptp-soft:{domain}", fmt.essence_set(),
        "st2110-20-rtp-udp-unicast-soft")


def store_received_frame(store, ref, fmt: VideoFormat,
                         frame: ReceivedFrame):
    """Feed one reassembled frame into the Concordia frame store.
    media_time is PTP epoch time (ST 2110-10 semantics), sequence is
    the in-band frame index. Incomplete frames are gaps, not samples:
    the caller records them explicitly."""
    from .model import MediaSample
    if not frame.complete or frame.frame_index is None:
        raise ValueError("only complete frames with an index are stored")
    sample = MediaSample(
        source_id=ref.source_id, epoch=ref.epoch,
        media_time_us=frame.ptp_time_ns // 1000,
        sequence=frame.frame_index,
        duration_us=int(1_000_000 * fmt.fps_den / fmt.fps_num),
        format_hash=ref.format_hash,
        arrival_wall_us=frame.first_packet_wall_ns // 1000,
        essence="video")
    return store.put_sample(sample, frame.data)
