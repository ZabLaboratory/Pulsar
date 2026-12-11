"""Concordia data contracts (Pulsar Trinity, docs/trinity/concordia.md).

A source is a durable media identity, not "input 7 of process A":
``source_id`` is stable for the show and independent of PID, worker,
port or protocol. ``epoch`` changes on every non-reconcilable
discontinuity (format change, timestamp regression/jump, resync).
Frames are addressable by media time through ``FrameCursor``; gaps,
drops and resyncs are explicit records, never silent.

Complete version (2026-12-11): samples carry their ``essence``
("video" / "audio") so one identity holds every essence of the source,
and ``dts_us`` so B-frame reordering survives store + re-mux.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from enum import Enum

ESSENCES = ("video", "audio")
_LOGICAL_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,63}$")


def validate_logical_name(name: str) -> str:
    """Logical names end up in transport URLs and registry keys: strict
    token alphabet only (no path traversal, no URL injection)."""
    if not isinstance(name, str) or not _LOGICAL_NAME_RE.match(name):
        raise ValueError(f"invalid logical source name: {name!r}")
    return name


class AdmissionState(str, Enum):
    PENDING = "pending"
    ADMITTED = "admitted"
    REJECTED = "rejected"
    LOST = "lost"


class Health(str, Enum):
    UNKNOWN = "unknown"
    OK = "ok"
    DEGRADED = "degraded"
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
    source_id: str
    logical_name: str
    epoch: int
    clock_domain: str
    format_hash: str
    essence_set: dict
    transport: str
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
    media_time_us: int
    sequence: int
    duration_us: int
    format_hash: str
    discontinuity: Discontinuity = Discontinuity.NONE
    payload_locator: str = ""
    payload_sha256: str = ""
    payload_bytes: int = 0
    arrival_wall_us: int = 0
    essence: str = "video"
    dts_us: int | None = None

    def cursor(self) -> "FrameCursor":
        return FrameCursor(self.source_id, self.epoch, self.media_time_us,
                           self.essence)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["discontinuity"] = self.discontinuity.value
        return d


@dataclass(frozen=True)
class FrameCursor:
    """Address of one frame: (source_id, epoch, media_time, essence)."""
    source_id: str
    epoch: int
    media_time_us: int
    essence: str = "video"

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Gap:
    """Explicit hole in a source timeline, recorded, never silent."""
    source_id: str
    epoch: int
    after_sequence: int
    missing_count: int
    media_time_us: int
    reason: str
    essence: str = "video"

    def to_dict(self) -> dict:
        return asdict(self)
