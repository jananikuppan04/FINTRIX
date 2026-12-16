"""M4 Database repository contract, external module adapter, and isolated temporary SQLite double.

NOTE FOR M4 TEAM MEMBER:
`database/` currently contains only `.gitkeep`. M3 business logic depends strictly on
`M4DatabaseProtocol` and never imports SQLite directly outside this module. When M4 merges
its repository into `database/`, `M4RepositoryAdapter` normalizes M4 outputs (including
dict hydration of `sip_records` and `insurance_policies`) without changing M3 services/routes.
"""

from __future__ import annotations

import importlib
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol, Tuple

from app.config import Settings
from app.core.exceptions import IdempotencyConflictError
from app.core.logging import get_logger
from app.core.security import hash_password

logger = get_logger("fintrix.m4_db")


def escape_sql_like(value: str) -> str:
    """Escape SQL LIKE wildcards (`\\`, `%`, `_`) so user text matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass(frozen=True)
class AgentRecord:
    """Stored agent credentials and profile."""

    agent_id: str
    username: str
    name: str
    role: str
    password_hash: str


class M4DatabaseProtocol(Protocol):
    """Repository interface M4 must implement (or be adapted to)."""

    integration_mode: str

    def health_check(self) -> bool: ...

    def get_agent_for_login(self, identifier: str) -> Optional[AgentRecord]: ...

    def list_clients(self, agent_id: str) -> List[Dict[str, Any]]: ...

    def find_clients(
        self,
        agent_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
    ) -> List[Dict[str, Any]]: ...

    def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]: ...

    def create_client(
        self,
        agent_id: str,
        name: str,
        town: str,
        risk_preference: str = "low",
        preferred_language: str = "en",
    ) -> Dict[str, Any]: ...

    def update_client(
        self,
        agent_id: str,
        client_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
        risk_preference: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]: ...

    def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]: ...

    def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]: ...

    def create_task(
        self,
        agent_id: str,
        client_id: str,
        due: str,
        note: str,
        request_id: str,
        idempotency_key: str,
    ) -> Tuple[Dict[str, Any], bool]: ...

    def list_tasks(
        self,
        agent_id: str,
        status: Optional[str] = None,
    ) -> List[Dict[str, Any]]: ...

    def update_task(
        self,
        agent_id: str,
        task_id: str,
        status: Optional[str] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]: ...

    def log_audit(
        self,
        agent_id: str,
        action: str,
        target_id: Optional[str],
        status: str,
        decision: str = "allow",
        reason_code: str = "ok",
    ) -> None: ...

    def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]: ...

    def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]: ...

    def set_client_consent(
        self,
        agent_id: str,
        client_id: str,
        messaging_consent: bool,
        channel: str = "whatsapp",
    ) -> Optional[Dict[str, Any]]: ...


class M4RepositoryAdapter:
    """Adapter wrapping an external M4 repository/module to guarantee M3's contract."""

    integration_mode = "m4_database_module"

    def __init__(self, target: Any) -> None:
        self._target = target

    def health_check(self) -> bool:
        if hasattr(self._target, "health_check"):
            return bool(self._target.health_check())
        return True

    def get_agent_for_login(self, identifier: str) -> Optional[AgentRecord]:
        row = self._target.get_agent_for_login(identifier)
        if row is None:
            return None
        if isinstance(row, AgentRecord):
            return row
        return AgentRecord(
            agent_id=str(row["agent_id"]),
            username=str(row["username"]),
            name=str(row["name"]),
            role=str(row.get("role", "distributor")),
            password_hash=str(row["password_hash"]),
        )

    def _normalize_client(self, agent_id: str, row: Dict[str, Any]) -> Dict[str, Any]:
        client_id = str(row.get("client_id") or row.get("id"))
        sips = row.get("sip_records")
        if sips is None and hasattr(self._target, "get_sips"):
            sips = self._target.get_sips(agent_id, client_id)
        policies = row.get("insurance_policies")
        if policies is None and hasattr(self._target, "get_policies"):
            policies = self._target.get_policies(agent_id, client_id)
        return {
            "client_id": client_id,
            "name": str(row["name"]),
            "town": str(row["town"]),
            "risk_preference": str(row.get("risk_preference") or row.get("risk") or "low"),
            "preferred_language": str(row.get("preferred_language") or "en"),
            "sip_records": list(sips or []),
            "insurance_policies": list(policies or []),
        }

    def list_clients(self, agent_id: str) -> List[Dict[str, Any]]:
        rows = self._target.list_clients(agent_id)
        return [self._normalize_client(agent_id, dict(r)) for r in rows]

    def find_clients(
        self,
        agent_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        rows = self._target.find_clients(agent_id=agent_id, name=name, town=town)
        return [self._normalize_client(agent_id, dict(r)) for r in rows]

    def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]:
        row = self._target.get_client_by_id(agent_id, client_id)
        if not row:
            return None
        return self._normalize_client(agent_id, dict(row))

    def create_client(
        self,
        agent_id: str,
        name: str,
        town: str,
        risk_preference: str = "low",
        preferred_language: str = "en",
    ) -> Dict[str, Any]:
        row = self._target.create_client(
            agent_id=agent_id,
            name=name,
            town=town,
            risk_preference=risk_preference,
            preferred_language=preferred_language,
        )
        return self._normalize_client(agent_id, dict(row))

    def update_client(
        self,
        agent_id: str,
        client_id: str,
        name: Optional[str] = None,
        town: Optional[str] = None,
        risk_preference: Optional[str] = None,
        preferred_language: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        row = self._target.update_client(
            agent_id=agent_id,
            client_id=client_id,
            name=name,
            town=town,
            risk_preference=risk_preference,
            preferred_language=preferred_language,
        )
        if not row:
            return None
        return self._normalize_client(agent_id, dict(row))

    def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._target.get_sips(agent_id, client_id)]

    def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._target.get_policies(agent_id, client_id)]

    def create_task(
        self,
        agent_id: str,
        client_id: str,
        due: str,
        note: str,
        request_id: str,
        idempotency_key: str,
    ) -> Tuple[Dict[str, Any], bool]:
        task, duplicate = self._target.create_task(
            agent_id=agent_id,
            client_id=client_id,
            due=due,
            note=note,
            request_id=request_id,
            idempotency_key=idempotency_key,
        )
        return dict(task), bool(duplicate)

    def list_tasks(self, agent_id: str, status: Optional[str] = None) -> List[Dict[str, Any]]:
        return [dict(r) for r in self._target.list_tasks(agent_id, status)]

    def update_task(
        self,
        agent_id: str,
        task_id: str,
        status: Optional[str] = None,
        note: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        row = self._target.update_task(agent_id=agent_id, task_id=task_id, status=status, note=note)
        return dict(row) if row else None

    def log_audit(
        self,
        agent_id: str,
        action: str,
        target_id: Optional[str],
        status: str,
        decision: str = "allow",
        reason_code: str = "ok",
    ) -> None:
        try:
            self._target.log_audit(agent_id, action, target_id, status, decision, reason_code)
        except TypeError:
            self._target.log_audit(agent_id, action, target_id, status)

    def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        rows = [dict(r) for r in self._target.list_audit_logs(agent_id, limit)]
        for row in rows:
            row.setdefault("actor", row.get("agent_id", agent_id))
            row.setdefault("operation", row.get("action", "unknown"))
            row.setdefault("decision", row.get("status", "allow"))
            row.setdefault("reason_code", "ok")
            row.setdefault("timestamp", row.get("created_at", ""))
        return rows

    def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]:
        if hasattr(self._target, "get_client_consent"):
            return dict(self._target.get_client_consent(agent_id, client_id))
        return {"client_id": client_id, "messaging_consent": True, "channel": "whatsapp"}

    def set_client_consent(
        self,
        agent_id: str,
        client_id: str,
        messaging_consent: bool,
        channel: str = "whatsapp",
    ) -> Optional[Dict[str, Any]]:
        if hasattr(self._target, "set_client_consent"):
            row = self._target.set_client_consent(agent_id, client_id, messaging_consent, channel)
            return dict(row) if row else None
        return None


class TemporaryM4SQLiteRepository:
    """Isolated M3 test-double/temporary SQLite implementation of M4's contract."""

    integration_mode = "temporary_m3_sqlite_double"

    def __init__(self, db_path: str, settings: Settings) -> None:
        self.db_path = db_path
        self._settings = settings
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema_and_seed()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _initialize_schema_and_seed(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS agents (
                    agent_id TEXT PRIMARY KEY,
                    username TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'distributor',
                    password_hash TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS clients (
                    client_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    town TEXT NOT NULL,
                    risk_preference TEXT NOT NULL DEFAULT 'low',
                    preferred_language TEXT NOT NULL DEFAULT 'en',
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS sip_records (
                    sip_id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    fund_name TEXT NOT NULL,
                    amount_inr INTEGER,
                    next_due TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    FOREIGN KEY (client_id) REFERENCES clients(client_id),
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS insurance_policies (
                    policy_id TEXT PRIMARY KEY,
                    client_id TEXT NOT NULL,
                    agent_id TEXT NOT NULL,
                    policy_name TEXT NOT NULL,
                    premium_inr INTEGER,
                    renewal_date TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    FOREIGN KEY (client_id) REFERENCES clients(client_id),
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS followups (
                    task_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    client_id TEXT NOT NULL,
                    due TEXT NOT NULL,
                    note TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    request_id TEXT NOT NULL,
                    idempotency_key TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id),
                    FOREIGN KEY (client_id) REFERENCES clients(client_id)
                );

                CREATE TABLE IF NOT EXISTS consent (
                    client_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    messaging_consent INTEGER NOT NULL DEFAULT 1,
                    channel TEXT NOT NULL DEFAULT 'whatsapp',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (client_id) REFERENCES clients(client_id),
                    FOREIGN KEY (agent_id) REFERENCES agents(agent_id)
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    audit_id TEXT PRIMARY KEY,
                    agent_id TEXT NOT NULL,
                    action TEXT NOT NULL,
                    target_id TEXT,
                    status TEXT NOT NULL,
                    decision TEXT NOT NULL DEFAULT 'allow',
                    reason_code TEXT NOT NULL DEFAULT 'ok',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._seed_demo_data(conn)

    def _seed_demo_data(self, conn: sqlite3.Connection) -> None:
        existing = conn.execute("SELECT COUNT(*) AS cnt FROM agents").fetchone()
        if existing and existing["cnt"] > 0:
            return

        agents = [
            ("AG1", "ag1", "Arun Sharma", "distributor", hash_password(self._settings.demo_ag1_password)),
            ("AG2", "ag2", "Priya Nair", "distributor", hash_password(self._settings.demo_ag2_password)),
            ("AG3", "ag3", "Vikram Rao", "distributor", hash_password(self._settings.demo_ag3_password)),
        ]
        conn.executemany(
            "INSERT INTO agents (agent_id, username, name, role, password_hash) VALUES (?, ?, ?, ?, ?)",
            agents,
        )

        clients = [
            ("C001", "AG1", "Ravi Kumar", "Medchal", "low", "te"),
            ("C002", "AG1", "Ravi Kumar", "Warangal", "moderate", "te"),
            ("C003", "AG1", "Fatima", "Medchal", "low", "ur"),
            ("C004", "AG2", "Anita", "Hyderabad", "low", "en"),
        ]
        conn.executemany(
            "INSERT INTO clients (client_id, agent_id, name, town, risk_preference, preferred_language) VALUES (?, ?, ?, ?, ?, ?)",
            clients,
        )

        sips = [
            ("SIP001", "C001", "AG1", "Balanced Advantage Fund", 5000, "2027-01-10", "active"),
            ("SIP002", "C002", "AG1", "Nifty 50 Index Fund", 3000, "2027-01-12", "active"),
            ("SIP003", "C004", "AG2", "Flexi Cap Fund", 7500, "2027-01-20", "active"),
        ]
        conn.executemany(
            "INSERT INTO sip_records (sip_id, client_id, agent_id, fund_name, amount_inr, next_due, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            sips,
        )

        policies = [
            ("POL001", "C003", "AG1", "Term Life Shield", 12000, "2027-01-15", "active"),
            ("POL002", "C004", "AG2", "Health Guard Plus", 18000, "2027-02-01", "active"),
        ]
        conn.executemany(
            "INSERT INTO insurance_policies (policy_id, client_id, agent_id, policy_name, premium_inr, renewal_date, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
            policies,
        )

        now_iso = datetime.now(timezone.utc).isoformat()
        consents = [
            ("C001", "AG1", 1, "whatsapp", now_iso),
            ("C002", "AG1", 1, "whatsapp", now_iso),
            ("C003", "AG1", 1, "whatsapp", now_iso),
            ("C004", "AG2", 1, "whatsapp", now_iso),
        ]
        conn.executemany(
            "INSERT INTO consent (client_id, agent_id, messaging_consent, channel, updated_at) VALUES (?, ?, ?, ?, ?)",
            consents,
        )

    def health_check(self) -> bool:
        try:
            with self._connect() as conn:
                conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def get_agent_for_login(self, identifier: str) -> Optional[AgentRecord]:
        normalized = identifier.strip()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT agent_id, username, name, role, password_hash
                FROM agents
                WHERE LOWER(username) = LOWER(?) OR UPPER(agent_id) = UPPER(?)
                LIMIT 1
                """,
                (normalized, normalized),
            ).fetchone()
        if not row:
            return None
        return AgentRecord(
            agent_id=row["agent_id"],
            username=row["username"],
            name=row["name"],
            role=row["role"],
            password_hash=row["password_hash"],
        )

    def _hydrate_client(self, conn: sqlite3.Connection, row: sqlite3.Row) -> Dict[str, Any]:
        client_id = row["client_id"]
        agent_id = row["agent_id"]
        sips = [
            dict(r)
            for r in conn.execute(
                """
                SELECT sip_id, client_id, fund_name, amount_inr, next_due, status
                FROM sip_records
                WHERE agent_id = ? AND client_id = ?
                ORDER BY sip_id ASC
                """,
                (agent_id, client_id),
            ).fetchall()
        ]
        policies = [
            dict(r)
            for r in conn.execute(
                """
                SELECT policy_id, client_id, policy_name, premium_inr, renewal_date, status
                FROM insurance_policies
                WHERE agent_id = ? AND client_id = ?
                ORDER BY policy_id ASC
                """,
                (agent_id, client_id),
            ).fetchall()
        ]
        return {
            "client_id": row["client_id"],
            "name": row["name"],
            "town": row["town"],
            "risk_preference": row["risk_preference"],
            "preferred_language": row["preferred_language"],
            "sip_records": sips,
            "insurance_policies": policies,
        }

    def list_clients(self, agent_id: str) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT client_id, agent_id, name, town, risk_preference, preferred_language
                FROM clients
                WHERE agent_id = ?
                ORDER BY client_id ASC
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
        clauses = ["agent_id = ?"]
        params: List[Any] = [agent_id]

        if name and name.strip():
            escaped_name = escape_sql_like(name.strip())
            clauses.append(r"LOWER(name) LIKE LOWER(?) ESCAPE '\'")
            params.append(f"%{escaped_name}%")
        if town and town.strip():
            clauses.append("LOWER(town) = LOWER(?)")
            params.append(town.strip())

        query = (
            "SELECT client_id, agent_id, name, town, risk_preference, preferred_language "
            f"FROM clients WHERE {' AND '.join(clauses)} ORDER BY client_id ASC"
        )
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._hydrate_client(conn, row) for row in rows]

    def get_client_by_id(self, agent_id: str, client_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT client_id, agent_id, name, town, risk_preference, preferred_language
                FROM clients
                WHERE agent_id = ? AND UPPER(client_id) = UPPER(?)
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
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO clients (client_id, agent_id, name, town, risk_preference, preferred_language)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (client_id, agent_id, name.strip(), town.strip(), risk_preference, preferred_language),
            )
            conn.execute(
                """
                INSERT INTO consent (client_id, agent_id, messaging_consent, channel, updated_at)
                VALUES (?, ?, 1, 'whatsapp', ?)
                """,
                (client_id, agent_id, now_iso),
            )
            row = conn.execute(
                """
                SELECT client_id, agent_id, name, town, risk_preference, preferred_language
                FROM clients
                WHERE agent_id = ? AND client_id = ?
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
        updates: List[str] = []
        params: List[Any] = []
        if name is not None:
            updates.append("name = ?")
            params.append(name.strip())
        if town is not None:
            updates.append("town = ?")
            params.append(town.strip())
        if risk_preference is not None:
            updates.append("risk_preference = ?")
            params.append(risk_preference.strip().lower())
        if preferred_language is not None:
            updates.append("preferred_language = ?")
            params.append(preferred_language.strip().lower())

        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT client_id, agent_id, name, town, risk_preference, preferred_language
                FROM clients
                WHERE agent_id = ? AND UPPER(client_id) = UPPER(?)
                LIMIT 1
                """,
                (agent_id, client_id.strip()),
            ).fetchone()
            if not existing:
                return None

            if updates:
                params.extend([agent_id, existing["client_id"]])
                conn.execute(
                    f"UPDATE clients SET {', '.join(updates)} WHERE agent_id = ? AND client_id = ?",
                    params,
                )

            refreshed = conn.execute(
                """
                SELECT client_id, agent_id, name, town, risk_preference, preferred_language
                FROM clients
                WHERE agent_id = ? AND client_id = ?
                LIMIT 1
                """,
                (agent_id, existing["client_id"]),
            ).fetchone()
            return self._hydrate_client(conn, refreshed)

    def get_sips(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        clauses = ["agent_id = ?"]
        params: List[Any] = [agent_id]
        if client_id and client_id.strip():
            clauses.append("UPPER(client_id) = UPPER(?)")
            params.append(client_id.strip())
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT sip_id, client_id, fund_name, amount_inr, next_due, status
                FROM sip_records
                WHERE {' AND '.join(clauses)}
                ORDER BY sip_id ASC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_policies(self, agent_id: str, client_id: Optional[str] = None) -> List[Dict[str, Any]]:
        clauses = ["agent_id = ?"]
        params: List[Any] = [agent_id]
        if client_id and client_id.strip():
            clauses.append("UPPER(client_id) = UPPER(?)")
            params.append(client_id.strip())
        with self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT policy_id, client_id, policy_name, premium_inr, renewal_date, status
                FROM insurance_policies
                WHERE {' AND '.join(clauses)}
                ORDER BY policy_id ASC
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def _row_to_task(self, row: sqlite3.Row) -> Dict[str, Any]:
        return {
            "task_id": row["task_id"],
            "client_id": row["client_id"],
            "client_name": row["client_name"],
            "due": row["due"],
            "note": row["note"],
            "status": row["status"],
            "request_id": row["request_id"],
            "created_at": row["created_at"],
        }

    def _assert_idempotency_payload_matches(
        self,
        existing: sqlite3.Row,
        client_id: str,
        due: str,
        note: str,
    ) -> None:
        if (
            existing["client_id"] != client_id
            or existing["due"] != due
            or existing["note"] != note
        ):
            raise IdempotencyConflictError(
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
        """Insert a confirmed callback task idempotently inside a transaction."""
        now_iso = datetime.now(timezone.utc).isoformat()
        task_id = f"TSK-{uuid.uuid4().hex[:8].upper()}"

        with self._connect() as conn:
            existing = conn.execute(
                """
                SELECT f.task_id, f.client_id, c.name AS client_name, f.due, f.note, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.idempotency_key = ? AND f.agent_id = ?
                LIMIT 1
                """,
                (idempotency_key, agent_id),
            ).fetchone()
            if existing:
                self._assert_idempotency_payload_matches(existing, client_id, due, note)
                return self._row_to_task(existing), True

            try:
                conn.execute(
                    """
                    INSERT INTO followups (
                        task_id, agent_id, client_id, due, note, status, request_id, idempotency_key, created_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', ?, ?, ?)
                    """,
                    (task_id, agent_id, client_id, due, note, request_id, idempotency_key, now_iso),
                )
            except sqlite3.IntegrityError:
                row = conn.execute(
                    """
                    SELECT f.task_id, f.client_id, c.name AS client_name, f.due, f.note, f.status, f.request_id, f.created_at
                    FROM followups f
                    JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                    WHERE f.idempotency_key = ? AND f.agent_id = ?
                    LIMIT 1
                    """,
                    (idempotency_key, agent_id),
                ).fetchone()
                if row:
                    self._assert_idempotency_payload_matches(row, client_id, due, note)
                    return self._row_to_task(row), True
                raise

            created = conn.execute(
                """
                SELECT f.task_id, f.client_id, c.name AS client_name, f.due, f.note, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.task_id = ? AND f.agent_id = ?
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
            SELECT f.task_id, f.client_id, c.name AS client_name, f.due, f.note, f.status, f.request_id, f.created_at
            FROM followups f
            JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
            WHERE {' AND '.join(clauses)}
            ORDER BY f.due ASC, f.created_at DESC
        """
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_task(row) for row in rows]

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
            params.append(status.strip().lower())
        if note is not None:
            updates.append("note = ?")
            params.append(note.strip())

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT task_id FROM followups WHERE agent_id = ? AND UPPER(task_id) = UPPER(?) LIMIT 1",
                (agent_id, task_id.strip()),
            ).fetchone()
            if not existing:
                return None

            if updates:
                params.extend([agent_id, existing["task_id"]])
                conn.execute(
                    f"UPDATE followups SET {', '.join(updates)} WHERE agent_id = ? AND task_id = ?",
                    params,
                )

            refreshed = conn.execute(
                """
                SELECT f.task_id, f.client_id, c.name AS client_name, f.due, f.note, f.status, f.request_id, f.created_at
                FROM followups f
                JOIN clients c ON c.client_id = f.client_id AND c.agent_id = f.agent_id
                WHERE f.task_id = ? AND f.agent_id = ?
                LIMIT 1
                """,
                (existing["task_id"], agent_id),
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
            conn.execute(
                """
                INSERT INTO audit_logs (audit_id, agent_id, action, target_id, status, decision, reason_code, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (audit_id, agent_id, action, target_id, status, decision, reason_code, now_iso),
            )

    def list_audit_logs(self, agent_id: str, limit: int = 50) -> List[Dict[str, Any]]:
        safe_limit = max(1, min(limit, 200))
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT audit_id, agent_id, action, target_id, status, decision, reason_code, created_at
                FROM audit_logs
                WHERE agent_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (agent_id, safe_limit),
            ).fetchall()
            results: List[Dict[str, Any]] = []
            for r in rows:
                item = dict(r)
                item["actor"] = item["agent_id"]
                item["operation"] = item["action"]
                item["timestamp"] = item["created_at"]
                results.append(item)
            return results

    def get_client_consent(self, agent_id: str, client_id: str) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT client_id, messaging_consent, channel, updated_at
                FROM consent
                WHERE agent_id = ? AND UPPER(client_id) = UPPER(?)
                LIMIT 1
                """,
                (agent_id, client_id.strip()),
            ).fetchone()
            if not row:
                return {"client_id": client_id, "messaging_consent": False, "channel": "none"}
            return {
                "client_id": row["client_id"],
                "messaging_consent": bool(row["messaging_consent"]),
                "channel": row["channel"],
                "updated_at": row["updated_at"],
            }

    def set_client_consent(
        self,
        agent_id: str,
        client_id: str,
        messaging_consent: bool,
        channel: str = "whatsapp",
    ) -> Optional[Dict[str, Any]]:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            client_row = conn.execute(
                "SELECT client_id FROM clients WHERE agent_id = ? AND UPPER(client_id) = UPPER(?) LIMIT 1",
                (agent_id, client_id.strip()),
            ).fetchone()
            if not client_row:
                return None
            resolved_id = client_row["client_id"]
            conn.execute(
                """
                INSERT INTO consent (client_id, agent_id, messaging_consent, channel, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(client_id) DO UPDATE SET
                    messaging_consent = excluded.messaging_consent,
                    channel = excluded.channel,
                    updated_at = excluded.updated_at
                """,
                (resolved_id, agent_id, 1 if messaging_consent else 0, channel.strip().lower(), now_iso),
            )
            return {
                "client_id": resolved_id,
                "messaging_consent": messaging_consent,
                "channel": channel.strip().lower(),
                "updated_at": now_iso,
            }


def load_m4_repository(settings: Settings) -> M4DatabaseProtocol:
    """Load M4's repository if available in `database/`, otherwise return the isolated M3 double."""
    try:
        m4_mod = importlib.import_module("database")
        if hasattr(m4_mod, "get_repository"):
            repo = m4_mod.get_repository(settings.database_path)
            logger.info("Loaded external M4 database module via database.get_repository")
            return M4RepositoryAdapter(repo)
        if hasattr(m4_mod, "find_clients") and hasattr(m4_mod, "create_task"):
            logger.info("Loaded external M4 database module functions")
            return M4RepositoryAdapter(m4_mod)
    except ImportError:
        pass

    logger.info("Initializing M4 database integration (mode=temporary_m3_sqlite_double)")
    return TemporaryM4SQLiteRepository(db_path=settings.database_path, settings=settings)
