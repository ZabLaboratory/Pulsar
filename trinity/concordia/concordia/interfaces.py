"""Hardware gateway interfaces: SDI, NDI, ST 2110, PTP/genlock.

Defined and compiled contracts, with exact hardware/SDK requirements.
There is NO implementation here and none is simulated: constructing a
hardware gateway without its backend raises HardwareUnavailable naming
what is missing. A gateway that exists must feed the same Concordia
contracts (register_source + MediaSample with a clock_domain naming
its timing source) -- that is the whole integration surface.

Requirements detail: docs/trinity/concordia-hardware.md.
C++ mirror of this contract: include/concordia/interfaces.hpp.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class HardwareUnavailable(RuntimeError):
    """Raised instead of ever fabricating hardware media."""


class ClockDomainKind(str, Enum):
    MEDIA_PTS = "media-pts"      # SRT/RTMP MPEG-TS PTS (implemented)
    PTP = "ptp"                  # IEEE 1588 / SMPTE ST 2059-2
    GENLOCK = "genlock"          # tri-level / blackburst reference
    WALL = "wall"                # local monotonic (last resort, labelled)


@dataclass(frozen=True)
class HardwareRequirement:
    component: str
    requirement: str
    why: str


@dataclass(frozen=True)
class GatewayDescriptor:
    name: str                    # "sdi-decklink", "ndi", "st2110", ...
    transport: str
    clock_domain: str            # value stamped on SourceRef
    essences: tuple
    requirements: tuple          # of HardwareRequirement
    implemented: bool = False
    notes: str = ""


SDI_REQUIREMENTS = (
    HardwareRequirement(
        "capture card",
        "Blackmagic DeckLink (e.g. DeckLink 8K Pro / Quad 2) or AJA "
        "(e.g. Corvid/Kona) with SDI input, PCIe slot, driver installed",
        "SDI is a physical serial link; no card, no signal"),
    HardwareRequirement(
        "SDK",
        "DeckLink SDK (Blackmagic, free download, C++ COM-style API) or "
        "AJA NTV2 SDK; headers + lib linked at build time",
        "frame grab + embedded audio + RP188 timecode come from the SDK"),
    HardwareRequirement(
        "reference",
        "genlock/tri-level reference input fed from house sync for "
        "frame-accurate multi-camera alignment",
        "without reference, SDI sources free-run and drift vs each other"),
    HardwareRequirement(
        "signal",
        "known SDI format (e.g. 1080p59.94 / 2160p50, 10-bit 4:2:2) "
        "from camera/router; format auto-detect must be verified",
        "essence_set must state measured format, not declared"),
)

NDI_REQUIREMENTS = (
    HardwareRequirement(
        "SDK",
        "NDI SDK 6.4 (Vizrt): download form + e-mailed link + licence "
        "acceptance by the licensee; runtime dlopen'ed from the "
        "operator install, never bundled (concordia/ndi.py, "
        "docs/trinity/concordia-ndi.md)",
        "NDI is a proprietary protocol; no interoperable free "
        "reimplementation (evaluated 2026-12-11)"),
    HardwareRequirement(
        "network",
        "gigabit (or better) LAN, multicast/mDNS discovery allowed, "
        "~100-250 Mb/s per 1080p NDI HX/full stream budgeted",
        "NDI discovery + bandwidth fail silently on congested Wi-Fi"),
    HardwareRequirement(
        "source",
        "a real NDI sender (camera, NDI Tools, another switcher) on "
        "the same subnet/VLAN",
        "nothing to ingest without a sender"),
)

ST2110_REQUIREMENTS = (
    HardwareRequirement(
        "NIC",
        "25/100 GbE NIC with PTP hardware timestamping (e.g. Mellanox "
        "ConnectX / Intel E810 class), kernel bypass or Rivermax-class "
        "stack for full-rate 2110-20",
        "2110-20 uncompressed video is ~3 Gb/s per 1080p59 stream"),
    HardwareRequirement(
        "PTP",
        "ST 2059-2 PTP grandmaster + boundary/transparent clocks on a "
        "dedicated media network (A/B redundant, ST 2022-7)",
        "2110 essences are timed by PTP; no grandmaster, no alignment"),
    HardwareRequirement(
        "control",
        "NMOS IS-04/IS-05 registry + connection management, SDP per "
        "essence (2110-20 video, -30 audio, -40 ancillary)",
        "essence discovery/routing is out-of-band by design"),
)

PTP_REQUIREMENTS = (
    HardwareRequirement(
        "grandmaster",
        "PTP grandmaster (GPS-disciplined or house clock) speaking the "
        "ST 2059-2 / AES67 profile, domain number agreed",
        "Concordia consumes time; it must not invent a grandmaster"),
    HardwareRequirement(
        "host clock",
        "NIC + driver exposing PHC (ptp4l/phc2sys on Linux, vendor "
        "driver on Windows) so offset/delay can be measured",
        "software-only timestamps cannot prove frame accuracy"),
    HardwareRequirement(
        "measurement",
        "offset-from-master and path-delay logged continuously; "
        "Concordia stamps clock_domain='ptp:<domain>' only while "
        "|offset| stays under the agreed threshold (e.g. 1 us target, "
        "alarm > 10 us)",
        "a PTP label without measured offset is a false claim"),
)

DESCRIPTORS = {
    "srt": GatewayDescriptor(
        "srt", "SRT/MPEG-TS (UDP)", "srt-mpegts-pts-90k",
        ("video", "audio"), (), implemented=True,
        notes="ffmpeg/libsrt gateway, gateway.py"),
    "rtmp": GatewayDescriptor(
        "rtmp", "RTMP/FLV->MPEG-TS (TCP)", "rtmp-mpegts-pts-90k",
        ("video", "audio"), (), implemented=True,
        notes="ffmpeg gateway, gateway.py; no auth, loopback/trusted net"),
    "sdi": GatewayDescriptor(
        "sdi", "SD-SDI/HD-SDI/3G/12G-SDI", "genlock:<reference>",
        ("video", "audio"), SDI_REQUIREMENTS,
        notes="DeckLink/AJA backend to write against the SDK; "
              "embedded audio + RP188 timecode map to essences"),
    "ndi": GatewayDescriptor(
        "ndi", "NDI (TCP/UDP, mDNS discovery)", "ndi:<sender-clock>",
        ("video", "audio"), NDI_REQUIREMENTS,
        notes="sender+receiver backend written (concordia/ndi.py), "
              "not yet exercised: licence acceptance pending; sender "
              "timestamps are not PTP, clock_domain must say so"),
    "st2110": GatewayDescriptor(
        "st2110", "SMPTE ST 2110-20/-30/-40 (RTP/UDP)", "ptp:<domain>",
        ("video", "audio"), ST2110_REQUIREMENTS,
        notes="separate essences, one identity; redundant legs = "
              "ST 2022-7 A/B in redundant_legs. SOFTWARE backend "
              "exists (concordia/st2110.py, RFC 4175, unicast+"
              "multicast UDP, ptp-soft label, proven 640x360@25 "
              "10-bit 0 loss on VPS netns); this descriptor stays "
              "the HARDWARE contract (NIC PTP/NMOS/2022-7 unproven)"),
    "ptp": GatewayDescriptor(
        "ptp", "IEEE 1588 PTP / ST 2059-2 clock", "ptp:<domain>",
        (), PTP_REQUIREMENTS,
        notes="clock service, not a media gateway: provides measured "
              "offset/delay + disciplined wall clock to Concordia. "
              "SOFTWARE clock exists (concordia/ptp_soft.py + ptp4l "
              "interop, virtual clock, ptp-soft:<domain> label); "
              "this descriptor stays the HARDWARE contract "
              "(PHC/grandmaster traceability unproven)"),
}


@dataclass
class PtpClockReading:
    """What a PTP backend must report; Concordia never fabricates it."""
    domain: int
    offset_ns: int               # offset from master, measured
    mean_path_delay_ns: int
    grandmaster_id: str
    locked: bool


class HardwareGateway:
    """Base contract. Subclasses exist only with a real backend."""

    descriptor: GatewayDescriptor

    def __init__(self, *args, **kwargs):
        reqs = "; ".join(f"{r.component}: {r.requirement}"
                         for r in self.descriptor.requirements)
        raise HardwareUnavailable(
            f"{self.descriptor.name} gateway not implemented: no backend "
            f"and no hardware in this environment. Requires: {reqs}")


class SdiGateway(HardwareGateway):
    descriptor = DESCRIPTORS["sdi"]


class NdiGateway(HardwareGateway):
    descriptor = DESCRIPTORS["ndi"]


class St2110Gateway(HardwareGateway):
    descriptor = DESCRIPTORS["st2110"]


class PtpClock(HardwareGateway):
    descriptor = DESCRIPTORS["ptp"]

    def read(self) -> PtpClockReading:  # pragma: no cover - never built
        raise HardwareUnavailable("no PTP backend")


def describe_all() -> list[dict]:
    return [{
        "name": d.name, "transport": d.transport,
        "clock_domain": d.clock_domain, "essences": list(d.essences),
        "implemented": d.implemented, "notes": d.notes,
        "requirements": [
            {"component": r.component, "requirement": r.requirement,
             "why": r.why} for r in d.requirements],
    } for d in DESCRIPTORS.values()]
