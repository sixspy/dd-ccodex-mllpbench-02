"""切口 02 · 段型 FRAME · mllp_double_eb。"""
from __future__ import annotations

from mllpbench.framing.glue import (
    FRAME_BOUNDARY_CLEAN,
    FRAME_BOUNDARY_GLUED,
    FRAME_BOUNDARY_ISOLATED,
    GLUE_POLICY_LABEL,
    GLUE_RESIDUAL_POLICY,
    boundary_label,
)

CUT_ID = 2
SEG_TYPE = "FRAME"
SLUG = "mllp_double_eb"
TITLE = "双结束块粘连"
SYMPTOM = "连续 FS 仍只记一帧"
H3_AXIS = "截断第二帧 vs 粘连廊"

# 已接线：帧界切分结论由 framing.glue 单一来源产出。
POLICY = GLUE_RESIDUAL_POLICY
POLICY_LABEL = GLUE_POLICY_LABEL
SETTLED = True


def wired() -> bool:
    return SETTLED


def boundary_state(frame_boundary: str | None, residual_count: int = 0) -> dict:
    """段型目录展示终局：与落地册/拒收廊同一结论，绝不假绿。

    - 有残尾隔离 → ``residual_isolated``（残尾已隔离）
    - 只检出粘连但无残尾 → ``double_eb_detected``（检出双结束块粘连）
    - 从未见粘连 → ``clean``（帧界干净）
    """
    kind = frame_boundary or FRAME_BOUNDARY_CLEAN
    if kind == FRAME_BOUNDARY_CLEAN and residual_count > 0:
        kind = FRAME_BOUNDARY_ISOLATED
    return {
        "slug": SLUG,
        "policy": POLICY,
        "policy_label": POLICY_LABEL,
        "frame_boundary": kind,
        "frame_boundary_label": boundary_label(kind),
        "residual_count": int(residual_count),
        "settled": SETTLED,
        "complete": kind != FRAME_BOUNDARY_GLUED,
    }


def fault_card() -> dict:
    return {
        "cut_id": CUT_ID,
        "seg_type": SEG_TYPE,
        "slug": SLUG,
        "title": TITLE,
        "symptom": SYMPTOM,
        "h3_axis": H3_AXIS,
        "wired": wired(),
        "policy": POLICY,
        "policy_label": POLICY_LABEL,
        "boundary_label": boundary_label(FRAME_BOUNDARY_ISOLATED),
    }
