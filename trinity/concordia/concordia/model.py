"""Concordia data contracts (Pulsar Trinity, docs/trinity/concordia.md).

A source is a durable media identity, not "input 7 of process A":
``source_id`` is stable for the show and independent of PID, worker,
port or protocol. ``epoch`` changes on every non-reconcilable
discontinuity (format change, timestamp regression/jump, resync).
Frames are addressable by media time through ``FrameCursor``; gaps,
drops and resyncs are explicit records, never silent.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from enum import Enum


class AdmissionState(str, Enum):
    PENDING = "pending"      # seen, format not yet admitted
    ADMITTED = "admitted"    # format admitted, samples may be stored
    REJECTED = "rejected"    # format refused by admission policy
    LOST = "lost"            # was admitted, transport gone


class Health(str, Enum):
    UNKNOWN = "unknown"
    OK = "ok"
    DEGRADED = "degraded"    # jitter/drops above threshold
    LOST = "lost"


class Discontinuity(str, Enum):
    NONE = "none"
    FORMAT_CHANGE = "format_change"
    TIMESTAMP_REGRESSION = "timestamp_regression"
    TIMESTAMP_JUMP = "timestamp_jump"
    TRANSPORT_LOSS = "transport_loss"
    RESYNC = "resync"


def format_hash(essence_set: dict) -> str:
    """Stable hash of an essence/format description (canonical JSON)."""
    canon = json.dumps(essence_set, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


@dataclass
class SourceRef:
    source_id: str                 # durable identity, registry-assigned
    logical_name: str              # operator name, e.g. "cam-07"
    epoch: int                     # bumps on non-reconcilable discontinuity
    clock_domain: str              # e.g. "srt-pts-90k", "ptp:<domain>", "wall"
    format_hash: str
    essence_set: dict              # {"video": {...}, "audio": {...}}
    transport: str                 # last seen transport, e.g. "srt://127.0.0.1:9000"
    redundant_legs: list = field(default_factory=list)
    admission_state: AdmissionState = AdmissionState.PENDING
    health: Health = Health.UNKNOWN

    def to_dict(self) -> dict:
        d = asdict(self)
        d["admission_state"] = self.admission_state.value
        d["health"] = self.health.value
        return d


@dataclass
class MediaSample:
    source_id: str
    epoch: int
    media_time_us: int             # media timeline, microseconds, per epoch
    sequence: int                  # per (source, epoch), gateway-assigned
    duration_us: int               # nominal/measured sample duration
    format_hash: str
    discontinuity: Discontinuity = Discontinuity.NONE
    payload_locator: str = ""      # frame-store locator, filled on store
    payload_sha256: str = ""
    payload_bytes: int = 0
    arrival_wall_us: int = 0       # measured arrival (monotonic wall), for drift

    def cursor(self) -> "FrameCursor":
        return FrameCursor(self.source_id, self.epoch, self.media_time_us)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["discontinuity"] = self.discontinuity.value
        return d


@dataclass(frozen=True)
class FrameCursor:
    """Address of one frame: (source_id, epoch, media_time)."""
    source_id: str
    epoch: int
    media_time_us: int

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Gap:
    """Explicit hole in a source timeline. Never inferred silently:
    recorded by the gateway/store when sequence or media time skips."""
    source_id: str
    epoch: int
    after_sequence: int            # last sequence before the hole (-1 = start)
    missing_count: int             # number of missing samples (>=1) or -1 unknown
    media_time_us: int             # media time where the hole starts
    reason: str                    # discontinuity/drop/eviction/transport_loss

    def to_dict(self) -> dict:
        return asdict(self)
