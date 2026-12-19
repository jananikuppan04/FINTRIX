"""Agent-scoped, parameterized database query functions."""
from .connection import get_connection

def get_client_sip(client_id, agent_id, db_path=None):
    """Fetch a client's SIP only when the client belongs to the supplied agent."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT c.client_id, c.client_name, c.location, c.agent_id,
                   s.sip_id, s.fund_name, s.sip_amount_paise,
                   s.due_date, s.status, s.source_id
            FROM clients AS c
            JOIN sip_records AS s ON s.client_id = c.client_id
            WHERE c.client_id = ? AND c.agent_id = ?
            """,
            (client_id, agent_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def get_client(client_id, agent_id, db_path=None):
    """Fetch a client profile only within the authenticated agent's scope."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """SELECT client_id, client_name, location, preferred_language
               FROM clients WHERE client_id = ? AND agent_id = ?""",
            (client_id, agent_id),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()

def create_followup(followup_id, client_id, agent_id, request_id,
                    task_description=None, scheduled_date=None, db_path=None):
    """Create a callback; duplicate request IDs for the same agent are rejected."""
    conn = get_connection(db_path)
    try:
        # Ownership check prevents an agent creating a follow-up for another agent's client.
        owner = conn.execute(
            "SELECT 1 FROM clients WHERE client_id = ? AND agent_id = ?",
            (client_id, agent_id),
        ).fetchone()
        if owner is None:
            raise PermissionError("Client does not belong to this agent.")
        conn.execute(
            """INSERT INTO followups
               (followup_id, client_id, agent_id, request_id, task_description, scheduled_date)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (followup_id, client_id, agent_id, request_id, task_description, scheduled_date),
        )
        conn.commit()
    finally:
        conn.close()

def list_agent_clients(agent_id, db_path=None):
    """List only clients assigned to the supplied agent."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """SELECT client_id, client_name, location
               FROM clients WHERE agent_id = ? ORDER BY client_id""",
            (agent_id,),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()
