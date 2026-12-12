"""字节流上连续切 MLLP 帧。"""

from __future__ import annotations

from dataclasses import dataclass, field

from mllpbench.framing.glue import (
    GLUE_POLICY_LABEL,
    GLUE_RESIDUAL_POLICY,
    FrameEvent,
    FramingSummary,
    GlueSplitter,
    ResidualEvent,
    evidence_preview,
    residual_control_hint,
)
from mllpbench.framing.mllp_codec import MllpFrame


@dataclass
class ScanStats:
    frames: int = 0
    bytes_consumed: int = 0
    skipped_leading: int = 0
    double_eb_hits: int = 0
    residual_frames: int = 0
    residual_bytes: int = 0


@dataclass
class ResidualFrame:
    """残尾帧留证（只去拒收廊，不进落地册）。"""

    index: int
    offset: int
    data: bytes
    reason: str
    control_hint: str
    truncated: bool = False

    def preview(self, limit: int = 256) -> str:
        return evidence_preview(self.data, limit=limit)


@dataclass
class StreamScanResult:
    frames: list[MllpFrame] = field(default_factory=list)
    leftover: bytes = b""
    stats: ScanStats = field(default_factory=ScanStats)
    issues: list[str] = field(default_factory=list)
    residuals: list[ResidualFrame] = field(default_factory=list)
    summary: FramingSummary = field(default_factory=FramingSummary)

    @property
    def policy(self) -> str:
        return self.summary.policy

    @property
    def policy_label(self) -> str:
        return self.summary.policy_label

    @property
    def frame_boundary(self) -> str:
        return self.summary.frame_boundary

    @property
    def frame_boundary_label(self) -> str:
        return self.summary.frame_boundary_label

    def as_dict(self) -> dict:
        return {
            "policy": self.policy,
            "policy_label": self.policy_label,
            "frames_complete": len(self.frames),
            "residual_count": len(self.residuals),
            "residual_bytes": self.stats.residual_bytes,
            "double_eb_hits": self.stats.double_eb_hits,
            "frame_boundary": self.frame_boundary,
            "frame_boundary_label": self.frame_boundary_label,
            "leftover_bytes": len(self.leftover),
        }


def _to_scan_result(events, summary: FramingSummary, leftover: bytes) -> StreamScanResult:
    result = StreamScanResult(leftover=leftover)
    result.summary = summary
    for event in events:
        if isinstance(event, FrameEvent):
            result.frames.append(
                MllpFrame(
                    payload=event.payload,
                    raw=event.raw,
                    offset=event.offset,
                    index=event.index,
                    glued=event.glued_context,
                    double_eb_terminated=event.double_eb_terminated,
                )
            )
            if event.double_eb_terminated:
                result.issues.append("double_eb_hint")
        elif isinstance(event, ResidualEvent):
            result.residuals.append(
                ResidualFrame(
                    index=event.index,
                    offset=event.offset,
                    data=event.data,
                    reason=event.reason,
                    control_hint=residual_control_hint(event.data),
                    truncated=event.truncated,
                )
            )
            result.issues.append(f"residual_isolated:{event.reason}")
    result.stats.frames = len(result.frames)
    result.stats.double_eb_hits = summary.double_eb_hits
    result.stats.residual_frames = summary.residual_count
    result.stats.residual_bytes = summary.residual_bytes
    result.stats.skipped_leading = summary.skipped_leading
    result.stats.bytes_consumed = sum(len(frame.raw) for frame in result.frames)
    return result


def scan_stream(blob: bytes, *, max_frames: int = 32) -> StreamScanResult:
    """扫描字节块，抽取尽可能多的完整帧；粘连残尾单独隔离。"""
    splitter = GlueSplitter()
    events = splitter.feed(blob)
    events.extend(splitter.finish())
    summary = splitter.summary()
    result = _to_scan_result(events, summary, splitter.leftover)
    if max_frames > 0 and len(result.frames) > max_frames:
        dropped = result.frames[max_frames:]
        result.frames = result.frames[:max_frames]
        result.issues.append(f"frame_cap_hit:{len(dropped)}")
        result.stats.frames = len(result.frames)
    return result


def scan_stream_chunks(chunks, *, max_frame_bytes: int | None = None) -> StreamScanResult:
    """流式扫描：内存与流长度无关，供高频粘连风暴压测使用。"""
    splitter = GlueSplitter() if max_frame_bytes is None else GlueSplitter(max_frame_bytes=max_frame_bytes)
    events: list = []
    for chunk in chunks:
        events.extend(splitter.feed(chunk))
    events.extend(splitter.finish())
    return _to_scan_result(events, splitter.summary(), splitter.leftover)


def peek_frame_count(blob: bytes) -> int:
    return len(scan_stream(blob, max_frames=0).frames)


__all__ = [
    "GLUE_POLICY_LABEL",
    "GLUE_RESIDUAL_POLICY",
    "ResidualFrame",
    "ScanStats",
    "StreamScanResult",
    "peek_frame_count",
    "scan_stream",
    "scan_stream_chunks",
]
