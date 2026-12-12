"""切口登记只读视图。"""

from __future__ import annotations

from mllpbench.seg_catalog.discovery import discover_faults, fault_by_slug, segment_index


def list_catalog() -> list[dict]:
    return discover_faults()


def catalog_summary(store=None) -> dict:
    rows = discover_faults()
    wired = sum(1 for row in rows if row.get("wired"))
    summary = {
        "total": len(rows),
        "wired": wired,
        "stubs": len(rows) - wired,
        "segment_index": segment_index(),
    }
    if store is not None:
        summary["glue"] = double_eb_state(store)
    return summary


def double_eb_state(store) -> dict:
    """段型目录双结束块切口的实时终局（与落地册/拒收廊同源）。"""
    from mllpbench.seg_catalog.segments.FRAME.mllp_double_eb import boundary_state
    from mllpbench.store.repos import GlueIncidentRepo, RejectRepo

    agg = GlueIncidentRepo(store).aggregate()
    boundary = "clean"
    if agg["residual_count"] > 0:
        boundary = "residual_isolated"
    elif agg["double_eb_hits"] > 0:
        # 检出双结束块但同流帧都完整：不得显示为帧界齐套完整。
        boundary = "double_eb_detected"
    state = boundary_state(boundary, agg["residual_count"])
    state.update(
        {
            "incidents": agg["incidents"],
            "double_eb_hits": agg["double_eb_hits"],
            "frames_complete": agg["frames_complete"],
            "residual_bytes": agg["residual_bytes"],
            "residual_isolated_rows": RejectRepo(store).count_by_reason(
                "double_eb_residual"
            ),
        }
    )
    return state


__all__ = ["list_catalog", "catalog_summary", "fault_by_slug", "discover_faults"]