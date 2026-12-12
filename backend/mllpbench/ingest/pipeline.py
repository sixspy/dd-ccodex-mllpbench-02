"""接收管线：MLLP 解帧 → 残尾隔离 → HL7 扫描 → 路由 → 落册 / 入廊。

院内口径固定为乙：双结束块粘连撕出的半截残尾只进拒收廊留证计数，
同流中定界完整且译码通过的合规帧照常进入正式落地册。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field

from mllpbench.framing.glue import (
    GLUE_RESIDUAL_POLICY,
    RESIDUAL_REASON_DOUBLE_EB,
    RESIDUAL_REASON_INVALID,
    RESIDUAL_REASON_UNDECODABLE,
    FramingSummary,
    claim_key,
    evidence_preview,
    reason_label,
)
from mllpbench.framing.mllp_codec import MllpFrameError, unwrap_lenient, wrap_hl7_body
from mllpbench.framing.stream_scanner import ResidualFrame, scan_stream
from mllpbench.hl7.scanner import Hl7ScanError, Hl7Message, scan_message
from mllpbench.hl7.validators import (
    validate_ack_code,
    validate_obr_chain,
    validate_pid_registered,
    validate_structure,
    validate_version,
)
from mllpbench.ledger.book import LandingBook
from mllpbench.ledger.status_codes import IN_TRANSIT, LANDED, REJECTED
from mllpbench.router.engine import RouterEngine
from mllpbench.settings import QUEUE_HARD_LIMIT, QUEUE_SOFT_LIMIT
from mllpbench.store.repos import (
    GlueIncidentRepo,
    PatientRepo,
    QueueStatsRepo,
    RejectRepo,
    dumps_issues,
)


@dataclass
class IngestReport:
    frames: int = 0
    message_id: int | None = None
    control_id: str = ""
    status: str = ""
    issues: list[str] = field(default_factory=list)
    route_profile: str = ""
    next_hop: str = ""
    residual: bool = False
    residual_reason: str = ""
    residual_reason_label: str = ""
    evidence_id: int | None = None
    offset: int = 0
    duplicate_suppressed: bool = False


@dataclass
class IngestBatch:
    """一次粘连批流的完整结局（四个值班页同源展示）。"""

    reports: list[IngestReport] = field(default_factory=list)
    summary: FramingSummary = field(default_factory=FramingSummary)
    landing_delta: int = 0
    residual_count: int = 0
    residual_ids: list[int] = field(default_factory=list)
    claim_key: str = ""

    def as_dict(self) -> dict:
        payload = self.summary.as_dict()
        payload.update(
            {
                "landing_delta": self.landing_delta,
                "residual_count": self.residual_count,
                "residual_reasons": sorted(
                    {rep.residual_reason for rep in self.reports if rep.residual_reason}
                ),
                "residual_evidence_rows": sum(
                    1 for rep in self.reports if rep.residual and rep.evidence_id is not None
                ),
                "claim_key": self.claim_key,
            }
        )
        return payload


class IngestPipeline:
    def __init__(self, store) -> None:
        self.store = store
        self.book = LandingBook(store)
        self.patients = PatientRepo(store)
        self.rejects = RejectRepo(store)
        self.queue = QueueStatsRepo(store)
        self.incidents = GlueIncidentRepo(store)
        self.router = RouterEngine()

    # ---- batch ingestion ----------------------------------------------
    def ingest_bytes(self, blob: bytes, *, source_facility: str = "LAB") -> list[IngestReport]:
        return self.ingest_batch(blob, source_facility=source_facility).reports

    def ingest_batch(self, blob: bytes, *, source_facility: str = "LAB") -> IngestBatch:
        # 解帧与译码都是纯内存操作，先在事务外完成，缩短持锁窗口。
        scan = scan_stream(blob, max_frames=0)
        batch = IngestBatch(summary=scan.summary)
        batch.claim_key = claim_key(GLUE_RESIDUAL_POLICY, blob, 0)
        glued = scan.summary.double_eb_hits > 0 or scan.summary.residual_count > 0

        decisions: list[tuple] = []
        for frame in scan.frames:
            report, msg, decision, issues, verdict = self._prepare_frame(
                frame.text(),
                source_facility=source_facility,
                isolate_noncompliant=glued,
                offset=frame.offset,
            )
            decisions.append((report, msg, decision, issues, verdict, frame.text()))

        # 落册 + 留证 + 事件登记放进同一原子事务：
        # 双路并发推送同一粘连字节流时，不会出现一边写正式行、一边写残尾的撕裂账。
        with self.store.transaction():
            for report, msg, decision, issues, verdict, text in decisions:
                if verdict == "isolate":
                    self._register_noncompliant(
                        report,
                        reason=report.residual_reason or RESIDUAL_REASON_INVALID,
                        text=text.encode("utf-8", errors="replace"),
                        offset=report.offset,
                        source_facility=source_facility,
                        issues=issues,
                    )
                elif verdict == "landed":
                    self._commit_compliant(
                        report, msg, decision, text, issues,
                        claim_key=claim_key(
                            "frame", text.encode("utf-8", errors="replace"), report.offset
                        ),
                    )
                else:
                    self._commit_rejected(report, msg, decision, issues, text)
                if (
                    report.status == LANDED
                    and not report.residual
                    and not report.duplicate_suppressed
                ):
                    batch.landing_delta += 1
                batch.reports.append(report)

            # 残尾一律只进拒收廊；同流合规帧已在上面各自落册。
            for residual in scan.residuals:
                report = self._isolate_residual(
                    residual, blob=blob, source_facility=source_facility
                )
                if report.evidence_id is not None:
                    batch.residual_ids.append(report.evidence_id)
                batch.reports.append(report)

            batch.residual_count = scan.summary.residual_count
            self.incidents.record(
                claim_key=claim_key(GLUE_RESIDUAL_POLICY, blob, 1),
                policy=scan.summary.policy,
                source_facility=source_facility,
                double_eb_hits=scan.summary.double_eb_hits,
                frames_complete=scan.summary.frames_complete,
                residual_count=scan.summary.residual_count,
                residual_bytes=scan.summary.residual_bytes,
                frame_boundary=scan.summary.frame_boundary,
            )
        return batch

    def _prepare_frame(
        self,
        text: str,
        *,
        source_facility: str,
        isolate_noncompliant: bool,
        offset: int,
    ) -> tuple[IngestReport, Hl7Message | None, object | None, list[str], str]:
        """事务外评估一枚定界完整的帧，给出 landed / reject / isolate 判定。

        ``isolate_noncompliant`` 为真（该批流检出双结束块粘连）时，
        任何译码失败 / 校验未通过的帧都不得写入落地册，
        而是单独抽入拒收廊，保证双册边界分明。
        """
        report, msg, decision, issues = self._evaluate_text(
            text, source_facility=source_facility
        )
        report.offset = offset
        compliant = (
            msg is not None
            and decision is not None
            and decision.accepted
            and not issues
        )
        if compliant:
            return report, msg, decision, issues, "landed"
        if not isolate_noncompliant:
            return report, msg, decision, issues, "reject"
        reason = RESIDUAL_REASON_UNDECODABLE if msg is None else RESIDUAL_REASON_INVALID
        report.residual = True
        report.residual_reason = reason
        report.residual_reason_label = reason_label(reason)
        report.status = REJECTED
        return report, msg, decision, issues, "isolate"

    # ---- single text ingestion ----------------------------------------
    def ingest_text(self, text: str, *, source_facility: str = "LAB") -> IngestReport:
        report, msg, decision, issues = self._evaluate_text(
            text, source_facility=source_facility
        )
        if msg is None or decision is None:
            self.rejects.add("", "hl7_scan", json.dumps(issues, ensure_ascii=False))
            report.status = REJECTED
            report.issues = issues
            return report
        control_id = msg.control_id()
        depth = self.book.messages.count_in_transit()
        self.queue.bump_depth(depth + 1)
        if depth >= QUEUE_SOFT_LIMIT:
            issues.append("quota_soft")
        if depth >= QUEUE_HARD_LIMIT:
            issues.append("quota_hard")
        status = IN_TRANSIT if decision.accepted else REJECTED
        if decision.accepted and not issues:
            status = LANDED
        message_id = self.book.record_inbound(
            control_id=control_id or f"anon-{len(text)}",
            message_type=msg.message_type(),
            payload_text=text,
            route_profile=decision.profile_code,
            status=status,
            issues_json=dumps_issues(issues),
        )
        report.message_id = message_id
        report.status = status
        report.issues = list(issues)
        if status == REJECTED:
            self.rejects.add(
                control_id, "route_or_validate", json.dumps(issues, ensure_ascii=False)
            )
        return report

    def _evaluate_text(
        self, text: str, *, source_facility: str
    ) -> tuple[IngestReport, Hl7Message | None, object | None, list[str]]:
        report = IngestReport()
        issues: list[str] = []
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            issues.append(str(err))
            return report, None, None, issues
        report.control_id = msg.control_id()
        issues.extend(msg.issues)
        issues.extend(validate_structure(msg))
        issues.extend(validate_version(msg))
        issues.extend(validate_pid_registered(msg, self.patients.all_ids()))
        issues.extend(validate_obr_chain(msg))
        decision = self.router.decide(msg, source_facility=source_facility)
        report.route_profile = decision.profile_code
        report.next_hop = decision.next_hop
        issues.extend(decision.issues)
        report.issues = list(issues)
        return report, msg, decision, issues

    def _commit_compliant(
        self,
        report: IngestReport,
        msg: Hl7Message,
        decision,
        text: str,
        issues: list[str],
        claim_key: str | None = None,
    ) -> IngestReport:
        # 双路并发推送同一粘连流：同一帧只落一次正式行。
        if claim_key and self.book.messages.exists_claim(claim_key):
            report.status = LANDED
            report.issues = list(issues) + ["duplicate_suppressed"]
            report.duplicate_suppressed = True
            return report
        depth = self.book.messages.count_in_transit()
        self.queue.bump_depth(depth + 1)
        message_id = self.book.record_inbound(
            control_id=msg.control_id() or f"anon-{len(text)}",
            message_type=msg.message_type(),
            payload_text=text,
            route_profile=decision.profile_code,
            status=LANDED,
            issues_json=dumps_issues(issues),
            claim_key=claim_key,
        )
        report.message_id = message_id
        report.status = LANDED
        report.issues = list(issues)
        return report

    def _commit_rejected(
        self,
        report: IngestReport,
        msg: Hl7Message | None,
        decision,
        issues: list[str],
        text: str,
    ) -> IngestReport:
        """未检出粘连的普通坏帧：保持原有「记录 + 进廊」语义。"""
        if msg is None or decision is None:
            self.rejects.add("", "hl7_scan", json.dumps(issues, ensure_ascii=False))
            report.status = REJECTED
            report.issues = list(issues)
            return report
        depth = self.book.messages.count_in_transit()
        self.queue.bump_depth(depth + 1)
        status = IN_TRANSIT if decision.accepted else REJECTED
        if decision.accepted and issues:
            status = IN_TRANSIT
        message_id = self.book.record_inbound(
            control_id=msg.control_id() or f"anon-{len(text)}",
            message_type=msg.message_type(),
            payload_text=text,
            route_profile=decision.profile_code,
            status=status,
            issues_json=dumps_issues(issues),
        )
        report.message_id = message_id
        report.status = status
        report.issues = list(issues)
        if status == REJECTED:
            self.rejects.add(
                msg.control_id(), "route_or_validate", json.dumps(issues, ensure_ascii=False)
            )
        return report

    # ---- residual isolation -------------------------------------------
    def _isolate_residual(
        self, residual: ResidualFrame, *, blob: bytes, source_facility: str
    ) -> IngestReport:
        """残尾隔离：只进拒收廊留证，绝不写入正式落地册。"""
        report = IngestReport()
        reason = residual.reason or RESIDUAL_REASON_DOUBLE_EB
        report.residual = True
        report.residual_reason = reason
        report.residual_reason_label = reason_label(reason)
        report.control_id = residual.control_hint
        report.issues.append(f"residual_isolated:{reason}")
        report.status = REJECTED
        report.evidence_id = self._register_noncompliant(
            report,
            reason=reason,
            text=residual.data,
            offset=residual.offset,
            source_facility=source_facility,
            issues=report.issues,
            truncated=residual.truncated,
            mark_residual=False,
        )
        return report

    def _register_noncompliant(
        self,
        report: IngestReport,
        *,
        reason: str,
        text: bytes,
        offset: int,
        source_facility: str,
        issues: list[str],
        truncated: bool = False,
        mark_residual: bool = True,
    ) -> int | None:
        """非合规残尾 / 粘连坏帧：只入拒收廊，并发双投按 claim_key 去重。"""
        control_hint = report.control_id or ""
        evidence = {
            "reason": reason,
            "label": reason_label(reason),
            "offset": offset,
            "byte_length": len(text),
            "truncated": truncated,
            "control_hint": control_hint,
            "preview_hex": evidence_preview(text),
            "policy": GLUE_RESIDUAL_POLICY,
            "source_facility": source_facility,
            "issues": list(issues),
        }
        detail = json.dumps(
            {
                "policy": GLUE_RESIDUAL_POLICY,
                "label": reason_label(reason),
                "offset": offset,
                "bytes": len(text),
                "control_hint": control_hint,
            },
            ensure_ascii=False,
        )
        key = claim_key(f"residual:{reason}", text, offset)
        evidence_id = self.rejects.add_residual(
            control_id=control_hint or "（残尾无控制号）",
            reason=reason,
            detail=detail,
            claim_key=key,
            evidence=evidence,
        )
        report.evidence_id = evidence_id
        report.status = REJECTED
        if mark_residual:
            report.residual = True
            report.residual_reason = reason
            report.residual_reason_label = reason_label(reason)
            report.issues = list(dict.fromkeys(report.issues + [f"residual_isolated:{reason}"]))
        return evidence_id

    # ---- ACK-only ------------------------------------------------------
    def ingest_ack_only(self, text: str) -> IngestReport:
        report = IngestReport()
        try:
            msg = scan_message(text)
        except Hl7ScanError as err:
            report.issues.append(str(err))
            return report
        msa = msg.segment("MSA")
        if msa is None:
            report.issues.append("ack_without_msa")
        else:
            code = msa.fields[1] if len(msa.fields) > 1 else ""
            report.issues.extend(validate_ack_code(code))
        control_id = msg.control_id()
        report.control_id = control_id
        parent = self.book.by_control(control_id)
        if parent is None:
            report.issues.append("ack_without_msg")
        return report

    def wrap_preview(self, text: str) -> dict:
        try:
            raw = wrap_hl7_body(text)
        except MllpFrameError as err:
            return {"ok": False, "error": str(err)}
        frame, rest, warnings = unwrap_lenient(raw)
        return {
            "ok": True,
            "byte_length": len(raw),
            "warnings": warnings,
            "rest_length": len(rest),
            "frame_bytes": len(frame.payload) if frame else 0,
        }


__all__ = [
    "GLUE_RESIDUAL_POLICY",
    "IngestBatch",
    "IngestPipeline",
    "IngestReport",
    "RESIDUAL_REASON_DOUBLE_EB",
    "RESIDUAL_REASON_INVALID",
    "RESIDUAL_REASON_UNDECODABLE",
]
