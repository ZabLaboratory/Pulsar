"""Concordia -- durable media identity + frame store + relay
(Pulsar Trinity). Complete version: audio+video essences, live relay
feeding the Pulsar engine from the frame store, hardware interface
contracts (SDI/NDI/ST 2110/PTP, never simulated)."""
from .model import (AdmissionState, Discontinuity, FrameCursor, Gap, Health,
                    MediaSample, SourceRef, format_hash,
                    validate_logical_name)
from .store import ConcordiaStore
from .gateway import (BoundedIngestQueue, FfmpegGateway, RtmpGateway,
                      SrtGateway, TsPesParser)
from .tsmux import TsMuxer
from .relay import RelayEgress, run_relay
from .interfaces import (DESCRIPTORS, HardwareUnavailable, describe_all)

__all__ = ["AdmissionState", "Discontinuity", "FrameCursor", "Gap", "Health",
           "MediaSample", "SourceRef", "format_hash", "validate_logical_name",
           "ConcordiaStore", "BoundedIngestQueue", "FfmpegGateway",
           "RtmpGateway", "SrtGateway", "TsPesParser", "TsMuxer",
           "RelayEgress", "run_relay", "DESCRIPTORS", "HardwareUnavailable",
           "describe_all"]
