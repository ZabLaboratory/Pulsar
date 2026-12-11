"""Minimal MPEG-TS muxer: stored Concordia samples back to a stream.

This is the egress half of the frame store: samples read by cursor /
live-follow are re-muxed (PAT/PMT/PES, PCR, continuity counters,
PTS+DTS) so a production engine (Pulsar ffmpeg_source) or any TS
consumer can play the Concordia timeline. Payloads are the exact
Annex B / ADTS access units that were stored -- no re-encode.
"""
from __future__ import annotations

TS_PACKET = 188
PAT_PID = 0x0000
PMT_PID = 0x1000
VIDEO_PID = 0x0100
AUDIO_PID = 0x0101
STREAM_TYPE_H264 = 0x1B
STREAM_TYPE_HEVC = 0x24
STREAM_TYPE_AAC_ADTS = 0x0F


def _crc32_mpeg(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7) & 0xFFFFFFFF \
                if crc & 0x80000000 else (crc << 1) & 0xFFFFFFFF
    return crc


def is_keyframe_payload(payload: bytes) -> bool:
    """H.264 IDR (NAL 5) or SPS (7) present in Annex B payload."""
    i = 0
    while True:
        j = payload.find(b"\x00\x00\x01", i)
        if j < 0 or j + 3 >= len(payload):
            return False
        if payload[j + 3] & 0x1F in (5, 7):
            return True
        i = j + 3


class TsMuxer:
    def __init__(self, video_codec: str = "h264", with_audio: bool = True):
        self.video_type = STREAM_TYPE_HEVC if video_codec == "hevc" \
            else STREAM_TYPE_H264
        self.with_audio = with_audio
        self._cc: dict[int, int] = {}
        self._last_pcr_us: int | None = None
        self.packets = 0
        self.bytes_out = 0

    # -- tables ------------------------------------------------------------
    def _section_packet(self, pid: int, section: bytes) -> bytes:
        payload = b"\x00" + section  # pointer_field
        return self._packet(pid, payload, pusi=True)

    def pat_pmt(self) -> bytes:
        pat_body = bytes([
            0x00, 0xB0, 0x0D, 0x00, 0x01, 0xC1, 0x00, 0x00,
            0x00, 0x01, 0xE0 | (PMT_PID >> 8), PMT_PID & 0xFF])
        pat = pat_body + _crc32_mpeg(pat_body).to_bytes(4, "big")
        streams = bytes([self.video_type, 0xE0 | (VIDEO_PID >> 8),
                         VIDEO_PID & 0xFF, 0xF0, 0x00])
        if self.with_audio:
            streams += bytes([STREAM_TYPE_AAC_ADTS,
                              0xE0 | (AUDIO_PID >> 8), AUDIO_PID & 0xFF,
                              0xF0, 0x00])
        section_len = 9 + len(streams) + 4
        pmt_body = bytes([
            0x02, 0xB0 | (section_len >> 8), section_len & 0xFF,
            0x00, 0x01, 0xC1, 0x00, 0x00,
            0xE0 | (VIDEO_PID >> 8), VIDEO_PID & 0xFF,  # PCR PID = video
            0xF0, 0x00]) + streams
        pmt = pmt_body + _crc32_mpeg(pmt_body).to_bytes(4, "big")
        return self._section_packet(PAT_PID, pat) + \
            self._section_packet(PMT_PID, pmt)

    # -- packets -------------------------------------------------------------
    def _packet(self, pid: int, payload: bytes, pusi: bool,
                pcr_us: int | None = None,
                random_access: bool = False) -> bytes:
        cc = self._cc.get(pid, 0)
        self._cc[pid] = (cc + 1) & 0x0F
        header = bytes([0x47, (0x40 if pusi else 0) | (pid >> 8),
                        pid & 0xFF, 0x10 | cc])
        if len(payload) == TS_PACKET - 4 and pcr_us is None \
                and not random_access:
            pkt = header + payload
        else:
            # Adaptation field stuffing to fill the packet.
            stuffing = TS_PACKET - 4 - len(payload)
            af = bytearray()
            if pcr_us is not None or random_access or stuffing > 0:
                flags = 0
                pcr = b""
                if pcr_us is not None:
                    flags |= 0x10
                    base = pcr_us * 90 // 1000  # 90 kHz
                    pcr = bytes([
                        (base >> 25) & 0xFF, (base >> 17) & 0xFF,
                        (base >> 9) & 0xFF, (base >> 1) & 0xFF,
                        ((base & 1) << 7) | 0x7E, 0x00])
                if random_access:
                    flags |= 0x40
                if stuffing == 1:
                    af = bytearray([0])  # length-only adaptation field
                else:
                    af = bytearray([stuffing - 1, flags]) + pcr
                    af += b"\xff" * (stuffing - len(af))
                header = header[:3] + bytes([0x30 | cc])
            pkt = header + bytes(af) + payload
        assert len(pkt) == TS_PACKET, len(pkt)
        self.packets += 1
        self.bytes_out += TS_PACKET
        return pkt

    @staticmethod
    def _encode_ts(prefix: int, us: int) -> bytes:
        v = us * 90 // 1000  # 90 kHz
        return bytes([
            (prefix << 4) | (((v >> 30) & 0x7) << 1) | 1,
            (v >> 22) & 0xFF,
            (((v >> 15) & 0x7F) << 1) | 1,
            (v >> 7) & 0xFF,
            ((v & 0x7F) << 1) | 1])

    def mux_sample(self, essence: str, media_time_us: int,
                   dts_us: int | None, payload: bytes) -> bytes:
        """One stored sample -> TS packets. Caller sends PAT/PMT first
        (and periodically); PCR rides the video PID at least every
        ~40 ms of media time."""
        if essence == "video":
            pid, stream_id = VIDEO_PID, 0xE0
        else:
            pid, stream_id = AUDIO_PID, 0xC0
        if dts_us is not None and dts_us != media_time_us:
            pts_dts = self._encode_ts(0x3, media_time_us) + \
                self._encode_ts(0x1, dts_us)
            flags = 0xC0
        else:
            pts_dts = self._encode_ts(0x2, media_time_us)
            flags = 0x80
        pes_len = 0 if essence == "video" else \
            min(0xFFFF, 3 + len(pts_dts) + len(payload))
        pes_header = b"\x00\x00\x01" + bytes([stream_id]) + \
            pes_len.to_bytes(2, "big") + bytes([0x80, flags, len(pts_dts)]) \
            + pts_dts
        data = pes_header + payload
        out = bytearray()
        first = True
        while data:
            chunk, data = data[:184], data[184:]
            pcr = None
            ra = False
            if first and essence == "video":
                ra = is_keyframe_payload(payload)
                if self._last_pcr_us is None or \
                        media_time_us - self._last_pcr_us >= 40_000:
                    pcr = dts_us if dts_us is not None else media_time_us
                    self._last_pcr_us = media_time_us
            if first and (pcr is not None or ra):
                # Adaptation field eats payload room in this packet.
                room = 184 - 8  # af len+flags+pcr(6) worst case
                chunk, rest = chunk[:room], chunk[room:]
                data = rest + data
            out += self._packet(pid, chunk, pusi=first, pcr_us=pcr,
                                random_access=ra)
            first = False
        return bytes(out)

    def reset(self) -> None:
        """Epoch discontinuity on egress: continuity counters restart,
        caller re-sends PAT/PMT. Decoders see an explicit break."""
        self._cc.clear()
        self._last_pcr_us = None


def split_adts_frames(payload: bytes) -> list[bytes]:
    """Split a stored audio payload into individual ADTS frames.

    The gateway stores one sample per PES, and ffmpeg packs ~8 AAC
    frames (170 ms) per PES. Re-muxing that as a single PES every
    170 ms makes downstream engines (OBS ffmpeg_source) mis-sync
    audio against video by seconds (measured 2026-12-11). Egress
    therefore emits one PES per AAC frame at 21.333 ms cadence.
    Non-ADTS payloads are returned unsplit."""
    frames = []
    i = 0
    while i + 7 <= len(payload):
        if payload[i] != 0xFF or (payload[i + 1] & 0xF0) != 0xF0:
            return [payload]
        frame_len = ((payload[i + 3] & 0x03) << 11) | \
            (payload[i + 4] << 3) | (payload[i + 5] >> 5)
        if frame_len < 7 or i + frame_len > len(payload):
            return [payload]
        frames.append(payload[i:i + frame_len])
        i += frame_len
    if i != len(payload) or not frames:
        return [payload]
    return frames
