"""仓储层。"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from mllpbench.store.sqlite_store import SqliteStore


class OperatorRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def by_login(self, login: str) -> dict | None:
        return self.store.fetchone("SELECT * FROM operators WHERE login = ?", (login,))


class SessionRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def save(self, token: str, operator_id: int, expires_at: str) -> None:
        self.store.execute(
            "INSERT INTO sessions(token, operator_id, expires_at) VALUES (?,?,?)",
            (token, operator_id, expires_at),
        )

    def get(self, token: str) -> dict | None:
        return self.store.fetchone("SELECT * FROM sessions WHERE token = ?", (token,))

    def delete(self, token: str) -> None:
        self.store.execute("DELETE FROM sessions WHERE token = ?", (token,))


class PatientRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def all_ids(self) -> set[str]:
        rows = self.store.fetchall("SELECT patient_id FROM patients")
        return {str(r["patient_id"]) for r in rows}

    def list(self, limit: int = 100) -> list[dict]:
        return self.store.fetchall("SELECT * FROM patients ORDER BY id LIMIT ?", (limit,))


class MessageRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def exists_claim(self, claim_key: str) -> bool:
        row = self.store.fetchone(
            "SELECT id FROM messages WHERE claim_key = ? LIMIT 1", (claim_key,)
        )
        return row is not None

    def insert(self, row: dict) -> int:
        cur = self.store.execute(
            """
            INSERT INTO messages (
                control_id, message_type, payload_text, route_profile,
                status, issues_json, byte_size, created_at, updated_at, claim_key
            ) VALUES (?,?,?,?,?,?,?,?,?,?)
            """,
            (
                row["control_id"],
                row["message_type"],
                row["payload_text"],
                row["route_profile"],
                row["status"],
                row.get("issues_json", "[]"),
                row.get("byte_size", 0),
                row["created_at"],
                row["updated_at"],
                row.get("claim_key"),
            ),
        )
        return int(cur.lastrowid)

    def update_status(self, message_id: int, status: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.store.execute(
            "UPDATE messages SET status = ?, updated_at = ? WHERE id = ?",
            (status, now, message_id),
        )

    def list_by_status(self, status: str, limit: int = 50) -> list[dict]:
        return self.store.fetchall(
            "SELECT * FROM messages WHERE status = ? ORDER BY id DESC LIMIT ?",
            (status, limit),
        )

    def by_control_id(self, control_id: str) -> dict | None:
        return self.store.fetchone(
            "SELECT * FROM messages WHERE control_id = ? ORDER BY id DESC LIMIT 1",
            (control_id,),
        )

    def count_in_transit(self) -> int:
        row = self.store.fetchone(
            "SELECT COUNT(*) AS c FROM messages WHERE status = 'in_transit'"
        )
        return int(row["c"]) if row else 0


class QueueStatsRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def snapshot(self) -> dict:
        row = self.store.fetchone("SELECT * FROM queue_stats WHERE id = 1")
        if row is None:
            return {"depth": 0, "soft_limit": 500, "hard_limit": 800}
        return dict(row)

    def bump_depth(self, depth: int) -> None:
        self.store.execute(
            "INSERT INTO queue_stats(id, depth, soft_limit, hard_limit) VALUES (1,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET depth = excluded.depth",
            (depth, 500, 800),
        )


class RejectRepo:
    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def add(self, control_id: str, reason: str, detail: str = "") -> int:
        now = datetime.now(timezone.utc).isoformat()
        cur = self.store.execute(
            "INSERT INTO reject_corridor(control_id, reason, detail, created_at) VALUES (?,?,?,?)",
            (control_id, reason, detail, now),
        )
        return int(cur.lastrowid)

    def recent(self, limit: int = 40) -> list[dict]:
        return self.store.fetchall(
            "SELECT * FROM reject_corridor ORDER BY id DESC LIMIT ?",
            (limit,),
        )

    def add_residual(
        self,
        *,
        control_id: str,
        reason: str,
        detail: str,
        claim_key: str,
        evidence: dict,
    ) -> int | None:
        """残尾留证入廊；同一 claim_key 并发双投只落一份，返回 None 表示重复。"""
        now = datetime.now(timezone.utc).isoformat()
        cur = self.store.execute(
            """
            INSERT INTO reject_corridor(
                control_id, reason, detail, created_at, claim_key, evidence_json
            ) VALUES (?,?,?,?,?,?)
            ON CONFLICT(claim_key) DO NOTHING
            """,
            (
                control_id,
                reason,
                detail,
                now,
                claim_key,
                json.dumps(evidence, ensure_ascii=False),
            ),
        )
        return int(cur.lastrowid) if cur.rowcount else None

    def count_by_reason(self, reason: str) -> int:
        row = self.store.fetchone(
            "SELECT COUNT(*) AS c FROM reject_corridor WHERE reason = ?", (reason,)
        )
        return int(row["c"]) if row else 0


def dumps_issues(issues: list[str]) -> str:
    return json.dumps(issues, ensure_ascii=False)


class GlueIncidentRepo:
    """双结束块粘连批流事件（四个值班页共用的统计来源）。"""

    def __init__(self, store: SqliteStore) -> None:
        self.store = store

    def record(
        self,
        *,
        claim_key: str,
        policy: str,
        source_facility: str,
        double_eb_hits: int,
        frames_complete: int,
        residual_count: int,
        residual_bytes: int,
        frame_boundary: str,
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        self.store.execute(
            """
            INSERT INTO glue_incidents(
                claim_key, policy, source_facility, double_eb_hits,
                frames_complete, residual_count, residual_bytes,
                frame_boundary, created_at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            ON CONFLICT(claim_key) DO NOTHING
            """,
            (
                claim_key,
                policy,
                source_facility,
                double_eb_hits,
                frames_complete,
                residual_count,
                residual_bytes,
                frame_boundary,
                now,
            ),
        )

    def aggregate(self) -> dict:
        row = self.store.fetchone(
            """
            SELECT
                COUNT(*) AS incidents,
                COALESCE(SUM(frames_complete), 0) AS frames_complete,
                COALESCE(SUM(residual_count), 0) AS residual_count,
                COALESCE(SUM(residual_bytes), 0) AS residual_bytes,
                COALESCE(SUM(double_eb_hits), 0) AS double_eb_hits
            FROM glue_incidents
            """
        ) or {}
        return {
            "incidents": int(row.get("incidents", 0)),
            "frames_complete": int(row.get("frames_complete", 0)),
            "residual_count": int(row.get("residual_count", 0)),
            "residual_bytes": int(row.get("residual_bytes", 0)),
            "double_eb_hits": int(row.get("double_eb_hits", 0)),
        }

    def recent(self, limit: int = 20) -> list[dict]:
        return self.store.fetchall(
            "SELECT * FROM glue_incidents ORDER BY id DESC LIMIT ?", (limit,)
        )
