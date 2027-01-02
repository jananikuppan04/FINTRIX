"""M4 SQLite repository implementing the 16-method M3 integration contract."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .connection import DEFAULT_DB_PATH, get_connection, initialize_database
from .payment_commitments import PaymentCommitmentMixin
from .multilingual import normalize_search_name, normalize_search_town
from .seed import is_production_env, seed_database


class DatabaseIdempotencyConflictError(ValueError):
    """Raised when an idempotency key/request_id is reused with different parameters."""

    code = "idempotency_conflict"


_LANG_TO_ISO: dict[str, str] = {
    "english": "en",
    "en": "en",
    "telugu": "te",
    "te": "te",
    "hindi": "hi",
    "hi": "hi",
    "tamil": "ta",
    "ta": "ta",
    "urdu": "ur",
    "ur": "ur",
}


def _normalize_lang(value: Optional[str]) -> str:
    if not value:
        return "en"
    return _LANG_TO_ISO.get(value.strip().lower(), "en")


def _normalize_risk(value: Optional[str]) -> str:
    if not value:
        return "low"
    lowered = value.strip().lower()
    if lowered in ("low", "moderate", "high"):
        return lowered
    if lowered == "medium":
        return "moderate"
    return "low"


def _escape_sql_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _normalize_task_note(note: Optional[str]) -> str:
    """Normalize callback note whitespace and case for semantic duplicate comparison."""
    return " ".join((note or "").strip().split()).lower()


def _paise_to_rupees(paise: Optional[int]) -> Optional[int | float]:
    """Convert integer paise to exact rupees without truncating fractional paise."""
    if paise is None:
        return None
    if paise % 100 == 0:
        return paise // 100
    return float(Decimal(paise) / Decimal(100))


class SQLiteM4Repository(PaymentCommitmentMixin):
    """Agent-scoped SQLite repository wrapping M4 schema, queries, and seeding."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        *,
        seed_if_needed: bool = True,
        app_env: Optional[str] = None,
    ) -> None:
        self.db_path = str(db_path) if db_path else str(DEFAULT_DB_PATH)
        self._app_env = app_env
        if seed_if_needed:
            self._ensure_ready()

    def _connect(self) -> sqlite3.Connection:
        return get_connection(self.db_path)

    def _ensure_ready(self) -> None:
        initialize_database(self.db_path)
        if is_production_env(self._app_env):
            # In production, initialize schema/migrations only and never seed demo agents, clients, or C002 consent.
            return
        seed_database(self.db_path, app_env=self._app_env)

    def health_check(self) -> bool:
        try:
            with self._connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def get_agent_for_login(self, identifier: str) -> Optional[Dict[str, Any]]:
        normalized = identifier.strip()
        if not normalized:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT agent_id, username, agent_name AS name, role, password_hash, status
                FROM agents
                WHERE (LOWER(username) = LOWER(?) OR UPPER(agent_id) = UPPER(?))
                  AND status = 'ACTIVE'
                LIMIT 1
                """,
                (normalized, normalized),
            ).fetchone()
        if not row or not row["password_hash"] or not row["username"]:
            return None
        return {
            "agent_id": row["agent_id"],
            "username": row["username"],
            "name": row["name"],
            "role": row["role"] or "distributor",
            "password_hash": row["password_hash"],
        }

    def _hydrate_client(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
        client_id = row["client_id"]
        agent_id = row["agent_id"]
        sips = self._fetch_sips_conn(conn, agent_id, client_id)
        policies = self._fetch_policies_conn(conn, agent_id, client_id)
        row_keys = set(row.keys())
        return {
            "client_id": client_id,
            "agent_id": agent_id,
            "name": row["client_name"],
            "town": row["location"],
            "risk_preference": _normalize_risk(row["risk_category"]),
            "preferred_language": _normalize_lang(row["preferred_language"]),
            "created_at": row["created_at"] if "created_at" in row_keys else None,
            "updated_at": row["updated_at"] if "updated_at" in row_keys else None,
            "sip_records": sips,
            "insurance_policies": policies,
        }

    def _fetch_sips_conn(
        self,
        conn: sqlite3.Connection,
        agent_id: str,
        client_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses = ["c.agent_id = ?"]
        params: List[Any] = [agent_id]
        if client_id and client_id.strip():
            clauses.append("UPPER(s.client_id) = UPPER(?)")
            params.append(client_id.strip())
        rows = conn.execute(
            f"""
            SELECT s.sip_id, s.client_id, s.fund_name, s.sip_amount_paise, s.due_date, s.status, s.created_at
            FROM sip_records s
            JOIN clients c ON c.client_id = s.client_id
            WHERE {' AND '.join(clauses)}
            ORDER BY s.sip_id ASC
            """,
            params,
        ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            paise = r["sip_amount_paise"]
            amount_inr = _paise_to_rupees(paise)
            results.append(
                {
                    "sip_id": r["sip_id"],
                    "client_id": r["client_id"],
                    "fund_name": r["fund_name"] or "Systematic Investment Plan",
                    "amount_inr": amount_inr,
                    "next_due": r["due_date"],
                    "status": (r["status"] or "active").lower(),
                    "created_at": r["created_at"],
                    "updated_at": None,
                }
            )
        return results

    def _fetch_policies_conn(
        self,
        conn: sqlite3.Connection,
        agent_id: str,
        client_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses = ["c.agent_id = ?"]
        params: List[Any] = [agent_id]
        if client_id and client_id.strip():
            clauses.append("UPPER(p.client_id) = UPPER(?)")
            params.append(client_id.strip())
        rows = conn.execute(
            f"""
            SELECT p.policy_id, p.client_id, p.provider_name, p.policy_type,
                   p.premium_amount_paise, p.renewal_date, p.status, p.created_at
            FROM insurance_policies p
            JOIN clients c ON c.client_id = p.client_id
            WHERE {' AND '.join(clauses)}
            ORDER BY p.policy_id ASC
            """,
            params,
        ).fetchall()
        results: List[Dict[str, Any]] = []
        for r in rows:
            paise = r["premium_amount_paise"]
            premium_inr = _paise_to_rupees(paise)
            provider = (r["provider_name"] or "").strip()
            ptype = (r["policy_type"] or "").strip()
            if provider and ptype:
                policy_name = f"{provider} ({ptype})"
            else:
                policy_name = provider or ptype or "Insurance Policy"
            results.append(
                {
                    "policy_id": r["policy_id"],
                    "client_id": r["client_id"],
                    "policy_name": policy_name,
                    "premium_inr": premium_inr,
                    "renewal_date": r["renewal_date"],
                    "status": (r["status"] or "active").lower(),
                    "created_at": r["created_at"],
                    "updated_at": None,
                }
            )
        return results

    def list_clients(self, agent_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT c.client_id, c.agent_id, c.client_name, c.location,
                       c.preferred_language, c.created_at, c.updated_at, rp.risk_category
                FROM clients c
                LEFT JOIN risk_profiles rp ON rp.client_id = c.client_id
                WHERE c.agent_id = ?
                ORDER BY c.client_id ASC
                """,
                (agent_id,),
            ).fetchall()
            return [self._hydrate_client(conn, row) for row in rows]

    def find_clients(
        self,
        agent_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses = ["c.agent_id = ?"]
        params: List[Any] = [agent_id]

        normalized_name = normalize_search_name(name)
        normalized_town = normalize_search_town(town)

        if normalized_name:
            escaped = _escape_sql_like(normalized_name)
            clauses.append(r"LOWER(c.client_name) LIKE LOWER(?) ESCAPE '\'")
            params.append(f"%{escaped}%")
        if normalized_town:
            clauses.append("LOWER(c.location) = LOWER(?)")
            params.append(normalized_town)

        query = f"""
            SELECT c.client_id, c.agent_id, c.client_name, c.location,
                   c.preferred_language, c.created_at, c.updated_at, rp.risk_category
            FROM clients c
            LEFT JOIN risk_profiles rp ON rp.client_id = c.client_id
            WHERE {' AND '.join(clauses)}
            ORDER BY c.client_id ASC
        """
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._hydrate_client(conn, row) for row in rows]

    def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT c.client_id, c.agent_id, c.client_name, c.location,
                       c.preferred_language, c.created_at, c.updated_at, rp.risk_category
                FROM clients c
                LEFT JOIN risk_profiles rp ON rp.client_id = c.client_id
                WHERE c.agent_id = ? AND UPPER(c.client_id) = UPPER(?)
                LIMIT 1
                """,
                (agent_id, client_id.strip()),
            ).fetchone()
            if not row:
                return None
            return self._hydrate_client(conn, row)

    def create_client(
        self,
        agent_id: str,
        name: str,
        town: str,
        risk_preference: str = "low",
        preferred_language: str = "en",
    ) -> Dict[str, Any]:
        client_id = f"C-{uuid.uuid4().hex[:6].upper()}"
        risk_cat = _normalize_risk(risk_preference).upper()
        lang_val = _normalize_lang(preferred_language)
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO clients (client_id, agent_id, client_name, location, preferred_language, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (client_id, agent_id, name.strip(), town.strip(), lang_val, now_iso),
            )
            conn.execute(
                """
                INSERT INTO risk_profiles (risk_profile_id, client_id, risk_category, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (f"RISK-{uuid.uuid4().hex[:6].upper()}", client_id, risk_cat, now_iso[:10]),
            )
            conn.commit()
            row = conn.execute(
                """
                SELECT c.client_id, c.agent_id, c.client_name, c.location,
                       c.preferred_language, c.created_at, c.updated_at, rp.risk_category
                FROM clients c
                LEFT JOIN risk_profiles rp ON rp.client_id = c.client_id
                WHERE c.agent_id = ? AND c.client_id = ?
                LIMIT 1
                """,
                (agent_id, client_id),
            ).fetchone()
            return self._hydrate_client(conn, row)

    def update_client(
        self,
        agent_id: str,
        client_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
        risk_preference: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT client_id FROM clients
                WHERE agent_id = ? AND UPPER(client_id) = UPPER(?)
                LIMIT 1
                """,
                (agent_id, client_id.strip()),
            ).fetchone()
            if not existing:
                return None
            resolved_id = existing["client_id"]

            updates: List[str] = []
            params: List[Any] = []
            if name is not None:
                updates.append("client_name = ?")
                params.append(name.strip())
            if town is not None:
                updates.append("location = ?")
                params.append(town.strip())
            if preferred_language is not None:
                updates.append("preferred_language = ?")
                params.append(_normalize_lang(preferred_language))
            if updates:
                updates.append("updated_at = ?")
                params.extend([now_iso, agent_id, resolved_id])
                conn.execute(
                    f"UPDATE clients SET {', '.join(updates)} WHERE agent_id = ? AND client_id = ?",
                    params,
                )

            if risk_preference is not None:
                risk_cat = _normalize_risk(risk_preference).upper()
                conn.execute(
                    """
                    INSERT INTO risk_profiles (risk_profile_id, client_id, risk_category, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(client_id) DO UPDATE SET
                        risk_category = excluded.risk_category,
                        updated_at = excluded.updated_at
                    """,
                    (f"RISK-{uuid.uuid4().hex[:6].upper()}", resolved_id, risk_cat, now_iso[:10]),
                )

            conn.commit()
            refreshed = conn.execute(
                """
                SELECT c.client_id, c.agent_id, c.client_name, c.location,
                       c.preferred_language, c.created_at, c.updated_at, rp.risk_category
                FROM clients c
                LEFT JOIN risk_profiles rp ON rp.client_id = c.client_id
                WHERE c.agent_id = ? AND c.client_id = ?
                LIMIT 1
                """,
                (agent_id, resolved_id),
            ).fetchone()
            return self._hydrate_client(conn, refreshed)

    def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            return self._fetch_sips_conn(conn, agent_id, client_id)

    def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            return self._fetch_policies_conn(conn, agent_id, client_id)

    @staticmethod
    def _row_to_task(row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "task_id": row["followup_id"],
            "client_id": row["client_id"],
            "client_name": row["client_name"],
            "due": row["scheduled_date"],
            "note": row["task_description"],
            "status": (row["status"] or "pending").lower(),
            "request_id": row["request_id"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _assert_idempotency_matches(
        existing: sqlite3.Row,
        client_id: str,
        due: str,
        note: str,
    ) -> None:
        if (
            existing["client_id"] != client_id
            or existing["scheduled_date"] != due
            or existing["task_description"] != note
        ):
            raise DatabaseIdempotencyConflictError(
                "The request_id was already used with different client_id, due date, or note."
            )

    def create_task(
        self,
        agent_id: str,
        client_id: str,
        due: str,
        note: str,
        request_id: str,
        idempotency_key: str,
    ) -> Tuple[Dict[str, Any], bool]:
        now_iso = datetime.now(timezone.utc).isoformat()
        task_id = f"TSK-{uuid.uuid4().hex[:8].upper()}"
        normalized_note = _normalize_task_note(note)

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            owner = conn.execute(
                "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                (agent_id, client_id.strip()),
            ).fetchone()
            if not owner:
                conn.rollback()
                raise PermissionError("Client does not belong to this agent.")
            resolved_cid = owner["client_id"]

            existing = conn.execute(
                """
                SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                       f.task_description, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.agent_id = ? AND (f.idempotency_key = ? OR f.request_id = ?)
                LIMIT 1
                """,
                (agent_id, idempotency_key, request_id),
            ).fetchone()
            if existing:
                self._assert_idempotency_matches(existing, resolved_cid, due, note)
                return self._row_to_task(existing), True

            # Semantic duplicate check: prevent duplicate PENDING callbacks with same client, date, and description.
            pending_candidates = conn.execute(
                """
                SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                       f.task_description, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.agent_id = ?
                  AND f.client_id = ?
                  AND f.scheduled_date = ?
                  AND UPPER(f.status) = 'PENDING'
                ORDER BY f.created_at ASC
                """,
                (agent_id, resolved_cid, due),
            ).fetchall()
            for candidate in pending_candidates:
                if _normalize_task_note(candidate["task_description"]) == normalized_note:
                    return self._row_to_task(candidate), True

            try:
                conn.execute(
                    """
                    INSERT INTO followups (
                        followup_id, client_id, agent_id, request_id, idempotency_key,
                        task_description, scheduled_date, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, 'PENDING', ?)
                    """,
                    (task_id, resolved_cid, agent_id, request_id, idempotency_key, note, due, now_iso),
                )
                conn.commit()
            except sqlite3.IntegrityError:
                conn.rollback()
                replay = conn.execute(
                    """
                    SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                           f.task_description, f.status, f.request_id, f.created_at
                    FROM followups f
                    JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                    WHERE f.agent_id = ? AND (f.idempotency_key = ? OR f.request_id = ?)
                    LIMIT 1
                    """,
                    (agent_id, idempotency_key, request_id),
                ).fetchone()
                if replay:
                    self._assert_idempotency_matches(replay, resolved_cid, due, note)
                    return self._row_to_task(replay), True
                raise

            created = conn.execute(
                """
                SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                       f.task_description, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.followup_id = ? AND f.agent_id = ?
                LIMIT 1
                """,
                (task_id, agent_id),
            ).fetchone()
            return self._row_to_task(created), False

    def list_tasks(
        self,
        agent_id: str,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        clauses = ["f.agent_id = ?"]
        params: List[Any] = [agent_id]
        if status and status.strip():
            clauses.append("LOWER(f.status) = LOWER(?)")
            params.append(status.strip())

        query = f"""
            SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                   f.task_description, f.status, f.request_id, f.created_at
            FROM followups f
            JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
            WHERE {' AND '.join(clauses)}
            ORDER BY f.scheduled_date ASC, f.created_at DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_task(r) for r in rows]

    def update_task(
        self,
        agent_id: str,
        task_id: str,
        status: Optional[str] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        updates: List[str] = []
        params: List[Any] = []
        if status is not None:
            updates.append("status = ?")
            params.append(status.strip().upper())
        if note is not None:
            updates.append("task_description = ?")
            params.append(note.strip())

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT followup_id FROM followups WHERE agent_id = ? AND UPPER(followup_id) = UPPER(?) LIMIT 1",
                (agent_id, task_id.strip()),
            ).fetchone()
            if not existing:
                return None
            resolved_tid = existing["followup_id"]

            if updates:
                params.extend([agent_id, resolved_tid])
                conn.execute(
                    f"UPDATE followups SET {', '.join(updates)} WHERE agent_id = ? AND followup_id = ?",
                    params,
                )
                conn.commit()

            refreshed = conn.execute(
                """
                SELECT f.followup_id, f.client_id, c.client_name, f.scheduled_date,
                       f.task_description, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.followup_id = ? AND f.agent_id = ?
                LIMIT 1
                """,
                (resolved_tid, agent_id),
            ).fetchone()
            return self._row_to_task(refreshed)

    def log_audit(
        self,
        agent_id: str,
        action: str,
        target_id: Optional[str],
        status: str,
        decision: str = "allow",
        reason_code: str = "ok",
    ) -> None:
        audit_id = f"AUD-{uuid.uuid4().hex[:10].upper()}"
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            resolved_client_id: Optional[str] = None
            if target_id:
                c_row = conn.execute(
                    "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                    (agent_id, target_id.strip()),
                ).fetchone()
                if c_row:
                    resolved_client_id = c_row["client_id"]
            conn.execute(
                """
                INSERT INTO audit_logs (
                    audit_id, agent_id, client_id, action, table_name, record_id,
                    status, decision, reason_code, created_at
                ) VALUES (?, ?, ?, ?, 'api_event', ?, ?, ?, ?, ?)
                """,
                (
                    audit_id,
                    agent_id,
                    resolved_client_id,
                    action,
                    target_id,
                    status or "ok",
                    decision or "allow",
                    reason_code or "ok",
                    now_iso,
                ),
            )
            conn.commit()

    def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(limit, 200))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT audit_id, agent_id, client_id, action, record_id,
                       status, decision, reason_code, created_at
                FROM audit_logs
                WHERE agent_id = ?
                ORDER BY rowid DESC
                LIMIT ?
                """,
                (agent_id, safe_limit),
            ).fetchall()
            results: List[Dict[str, Any]] = []
            for r in rows:
                created_at = r["created_at"]
                results.append(
                    {
                        "audit_id": r["audit_id"],
                        "agent_id": r["agent_id"],
                        "action": r["action"],
                        "target_id": r["record_id"] or r["client_id"],
                        "status": r["status"] or "ok",
                        "decision": r["decision"] or "allow",
                        "reason_code": r["reason_code"] or "ok",
                        "created_at": created_at,
                        "actor": r["agent_id"],
                        "operation": r["action"],
                        "timestamp": created_at,
                    }
                )
            return results

    def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            owner = conn.execute(
                "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                (agent_id, client_id.strip()),
            ).fetchone()
            if not owner:
                return {
                    "client_id": client_id,
                    "messaging_consent": False,
                    "channel": "none",
                    "voice_recording_consent": False,
                    "third_party_asr_consent": False,
                }
            resolved_cid = owner["client_id"]
            row = conn.execute(
                """
                SELECT client_id, consent_type, channel, is_granted, revoked_at,
                       voice_recording_consent, third_party_asr_consent, updated_at, recorded_at
                FROM consent
                WHERE client_id = ?
                ORDER BY recorded_at DESC, rowid DESC
                LIMIT 1
                """,
                (resolved_cid,),
            ).fetchone()
            if not row:
                return {
                    "client_id": resolved_cid,
                    "messaging_consent": False,
                    "channel": "none",
                    "voice_recording_consent": False,
                    "third_party_asr_consent": False,
                }
            messaging_granted = bool(row["is_granted"]) and not bool(row["revoked_at"])
            channel = (row["channel"] or row["consent_type"] or "none").lower()
            return {
                "client_id": resolved_cid,
                "messaging_consent": messaging_granted,
                "channel": channel,
                "voice_recording_consent": bool(row["voice_recording_consent"]),
                "third_party_asr_consent": bool(row["third_party_asr_consent"]),
                "updated_at": row["updated_at"] or row["recorded_at"],
            }

    def set_client_consent(
        self,
        agent_id: str,
        client_id: str,
        messaging_consent: bool,
        channel: str = "whatsapp",
        *,
        voice_recording_consent: Optional[bool] = None,
        third_party_asr_consent: Optional[bool] = None,
    ) -> Optional[Dict[str, Any]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_channel = (channel or "whatsapp").strip().lower()
        ctype = clean_channel.upper()
        if ctype not in ("SMS", "WHATSAPP", "EMAIL", "CALL", "OTHER"):
            ctype = "OTHER"

        conn = self._connect()
        try:
            with conn:
                owner = conn.execute(
                    "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                    (agent_id, client_id.strip()),
                ).fetchone()
                if not owner:
                    return None
                resolved_cid = owner["client_id"]

                existing = conn.execute(
                    """
                    SELECT consent_id, voice_recording_consent, third_party_asr_consent
                    FROM consent
                    WHERE client_id = ?
                    ORDER BY recorded_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (resolved_cid,),
                ).fetchone()
                revoked_at = None if messaging_consent else now_iso

                if existing:
                    next_voice = (
                        bool(voice_recording_consent)
                        if voice_recording_consent is not None
                        else bool(existing["voice_recording_consent"])
                    )
                    next_asr = (
                        bool(third_party_asr_consent)
                        if third_party_asr_consent is not None
                        else bool(existing["third_party_asr_consent"])
                    )
                    conn.execute(
                        """
                        UPDATE consent
                        SET agent_id = ?,
                            consent_type = ?,
                            channel = ?,
                            is_granted = ?,
                            voice_recording_consent = ?,
                            third_party_asr_consent = ?,
                            revoked_at = ?,
                            updated_at = ?
                        WHERE consent_id = ?
                        """,
                        (
                            agent_id,
                            ctype,
                            clean_channel,
                            1 if messaging_consent else 0,
                            1 if next_voice else 0,
                            1 if next_asr else 0,
                            revoked_at,
                            now_iso,
                            existing["consent_id"],
                        ),
                    )
                    voice_consent = next_voice
                    asr_consent = next_asr
                else:
                    next_voice = bool(voice_recording_consent) if voice_recording_consent is not None else False
                    next_asr = bool(third_party_asr_consent) if third_party_asr_consent is not None else False
                    conn.execute(
                        """
                        INSERT INTO consent (
                            consent_id, client_id, agent_id, consent_type, channel,
                            is_granted, voice_recording_consent, third_party_asr_consent,
                            recorded_at, updated_at, source, revoked_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'BACKEND_API', ?)
                        """,
                        (
                            f"CONS-{uuid.uuid4().hex[:8].upper()}",
                            resolved_cid,
                            agent_id,
                            ctype,
                            clean_channel,
                            1 if messaging_consent else 0,
                            1 if next_voice else 0,
                            1 if next_asr else 0,
                            now_iso,
                            now_iso,
                            revoked_at,
                        ),
                    )
                    voice_consent = next_voice
                    asr_consent = next_asr

            return {
                "client_id": resolved_cid,
                "messaging_consent": messaging_consent,
                "channel": clean_channel,
                "voice_recording_consent": voice_consent,
                "third_party_asr_consent": asr_consent,
                "updated_at": now_iso,
            }
        finally:
            conn.close()

    def set_voice_asr_consent(
        self,
        agent_id: str,
        client_id: str,
        voice_recording_consent: bool,
        third_party_asr_consent: bool,
        source: str = "BACKEND_API",
    ) -> Optional[Dict[str, Any]]:
        """Explicitly grant or revoke voice-recording and third-party ASR consent without altering messaging consent."""
        now_iso = datetime.now(timezone.utc).isoformat()
        clean_source = (source or "BACKEND_API").strip() or "BACKEND_API"
        voice_int = 1 if voice_recording_consent else 0
        asr_int = 1 if third_party_asr_consent else 0

        conn = self._connect()
        try:
            with conn:
                owner = conn.execute(
                    "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                    (agent_id, client_id.strip()),
                ).fetchone()
                if not owner:
                    return None
                resolved_cid = owner["client_id"]

                existing = conn.execute(
                    """
                    SELECT consent_id, is_granted, revoked_at, channel, consent_type
                    FROM consent
                    WHERE client_id = ?
                    ORDER BY recorded_at DESC, rowid DESC
                    LIMIT 1
                    """,
                    (resolved_cid,),
                ).fetchone()

                if existing:
                    conn.execute(
                        """
                        UPDATE consent
                        SET agent_id = ?,
                            voice_recording_consent = ?,
                            third_party_asr_consent = ?,
                            updated_at = ?,
                            source = ?
                        WHERE consent_id = ?
                        """,
                        (
                            agent_id,
                            voice_int,
                            asr_int,
                            now_iso,
                            clean_source,
                            existing["consent_id"],
                        ),
                    )
                    messaging_consent = bool(existing["is_granted"]) and not bool(existing["revoked_at"])
                    channel = (existing["channel"] or existing["consent_type"] or "none").lower()
                else:
                    conn.execute(
                        """
                        INSERT INTO consent (
                            consent_id, client_id, agent_id, consent_type, channel,
                            is_granted, voice_recording_consent, third_party_asr_consent,
                            recorded_at, updated_at, source, revoked_at
                        ) VALUES (?, ?, ?, 'OTHER', 'other', 0, ?, ?, ?, ?, ?, NULL)
                        """,
                        (
                            f"CONS-{uuid.uuid4().hex[:8].upper()}",
                            resolved_cid,
                            agent_id,
                            voice_int,
                            asr_int,
                            now_iso,
                            now_iso,
                            clean_source,
                        ),
                    )
                    messaging_consent = False
                    channel = "other"

            return {
                "client_id": resolved_cid,
                "messaging_consent": messaging_consent,
                "channel": channel,
                "voice_recording_consent": bool(voice_int),
                "third_party_asr_consent": bool(asr_int),
                "updated_at": now_iso,
            }
        finally:
            conn.close()


def get_repository(
    db_path: str | Path | None = None,
    *,
    app_env: Optional[str] = None,
) -> SQLiteM4Repository:
    """Entry point invoked by M3's ``load_m4_repository(settings)``."""
    return SQLiteM4Repository(db_path=db_path, app_env=app_env)
