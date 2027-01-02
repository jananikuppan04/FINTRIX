"""Promise-to-Proof repository verification tests."""

from contextlib import closing
import pytest

from database import get_connection, get_repository
from database.payment_commitments import PaymentCommitmentError


TODAY = "2027-01-02"
DUE = "2027-01-12"


@pytest.fixture
def repo(tmp_path):
    return get_repository(
        tmp_path / "promise-test.db",
        app_env="development",
    )


def create(repo, **overrides):
    payload = {
        "agent_id": "AG1",
        "client_id": "C002",
        "product_type": "sip",
        "product_id": "SIP002",
        "amount_paise": 300000,
        "due_date": DUE,
        "request_id": "test-promise-001",
        "today": TODAY,
        "confirmed": True,
    }
    payload.update(overrides)
    return repo.create_payment_commitment(**payload)


def insert_payment(repo, payment_id, payment_date, status="PAID",
                   amount=300000, client_id="C002", sip_id="SIP002"):
    with closing(get_connection(repo.db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO payments
            (payment_id, client_id, sip_id, amount_paise,
             payment_date, payment_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (payment_id, client_id, sip_id, amount, payment_date, status),
        )


def confirm(repo, commitment_id, payment_id, **overrides):
    payload = {
        "agent_id": "AG1",
        "commitment_id": commitment_id,
        "payment_id": payment_id,
        "today": "2027-01-12",
        "confirmed": True,
    }
    payload.update(overrides)
    return repo.confirm_payment_proof(**payload)


def test_explicit_confirmation_and_ownership(repo):
    for overrides in (
        {"confirmed": False},
        {"agent_id": "AG2"},
        {"product_id": "SIP001"},
        {"amount_paise": 123},
        {"due_date": "2027-01-01"},
    ):
        with pytest.raises(PaymentCommitmentError):
            create(repo, **overrides)

    assert repo.list_payment_commitments("AG1", TODAY) == []
    assert repo.list_payment_commitments("AG2", TODAY) == []


def test_create_and_idempotency(repo):
    first = create(repo)
    second = create(repo)

    assert first["duplicate_prevented"] is False
    assert second["duplicate_prevented"] is True
    assert (
        first["commitment"]["commitment_id"] ==
        second["commitment"]["commitment_id"]
    )

    with pytest.raises(PaymentCommitmentError, match="Request ID"):
        create(repo, due_date="2027-01-13")

    assert len(repo.list_payment_commitments("AG1", TODAY)) == 1
    assert repo.list_payment_commitments("AG2", TODAY) == []


def test_payment_candidates_are_not_automatic_proof(repo):
    commitment = create(repo)["commitment"]
    assert commitment["verification_state"] == "awaiting_evidence"
    assert commitment["payment_candidates"] == []

    insert_payment(repo, "TEST-PAID", "2027-01-10")
    insert_payment(repo, "TEST-OLD", "2026-12-20")
    insert_payment(repo, "TEST-FUTURE", "2027-01-20")
    insert_payment(repo, "TEST-PENDING", "2027-01-10", "PENDING")
    insert_payment(repo, "TEST-FAILED", "2027-01-10", "FAILED")
    insert_payment(repo, "TEST-REFUNDED", "2027-01-10", "REFUNDED")
    insert_payment(repo, "TEST-WRONG-AMOUNT", "2027-01-10", amount=500000)
    insert_payment(
        repo, "TEST-WRONG-CLIENT", "2027-01-10",
        client_id="C001", sip_id="SIP001",
    )

    with closing(get_connection(repo.db_path)) as conn, conn:
        conn.execute(
            """
            INSERT INTO sip_records
            (sip_id, client_id, fund_name, sip_amount_paise, status)
            VALUES ('SIP-OTHER', 'C002', 'Synthetic Fund', 300000, 'ACTIVE')
            """
        )

    insert_payment(
        repo, "TEST-WRONG-PRODUCT", "2027-01-10",
        sip_id="SIP-OTHER",
    )

    row = repo.list_payment_commitments("AG1", DUE)[0]

    assert row["verification_state"] == "candidate_found"
    assert row["status"] == "OPEN"
    assert row["proof"] is None
    assert [p["payment_id"] for p in row["payment_candidates"]] == ["TEST-PAID"]


def test_proof_requires_confirmation_and_cannot_be_reused(repo):
    first = create(repo)["commitment"]
    second = create(
        repo,
        request_id="test-promise-002",
        due_date="2027-01-13",
    )["commitment"]

    insert_payment(repo, "TEST-PROOF", "2027-01-10")

    cid = first["commitment_id"]

    with pytest.raises(PaymentCommitmentError):
        confirm(repo, cid, "TEST-PROOF", confirmed=False)

    with pytest.raises(PaymentCommitmentError):
        confirm(repo, cid, "TEST-PROOF", agent_id="AG2")

    with pytest.raises(PaymentCommitmentError):
        confirm(repo, cid, "NONEXISTENT")

    result = confirm(repo, cid, "TEST-PROOF")
    row = result["commitment"]

    assert row["verification_state"] == "verified"
    assert row["status"] == "COMPLETED"
    assert row["paid_on_time"] is True
    assert row["proof"]["payment_id"] == "TEST-PROOF"

    repeated = confirm(repo, cid, "TEST-PROOF")
    assert repeated["duplicate_prevented"] is True

    with pytest.raises(PaymentCommitmentError):
        confirm(repo, second["commitment_id"], "TEST-PROOF")


def test_overdue_without_evidence_and_late_payment(repo):
    row = create(repo)["commitment"]
    cid = row["commitment_id"]

    pending = repo.list_payment_commitments("AG1", "2027-01-13")[0]

    assert pending["verification_state"] == "overdue_review"
    assert pending["status"] == "OPEN"
    assert pending["is_overdue"] is True

    insert_payment(repo, "TEST-LATE", "2027-01-14")

    result = confirm(
        repo, cid, "TEST-LATE", today="2027-01-14"
    )["commitment"]

    assert result["verification_state"] == "verified"
    assert result["paid_on_time"] is False
    assert result["is_overdue"] is False


def test_refunded_payment_invalidates_verification(repo):
    cid = create(repo)["commitment"]["commitment_id"]
    insert_payment(repo, "TEST-REVERSAL", "2027-01-10")

    confirm(repo, cid, "TEST-REVERSAL")

    with closing(get_connection(repo.db_path)) as conn, conn:
        conn.execute(
            "UPDATE payments SET payment_status = 'REFUNDED' WHERE payment_id = ?",
            ("TEST-REVERSAL",),
        )

    row = repo.list_payment_commitments("AG1", DUE)[0]

    assert row["verification_state"] == "proof_invalidated"
    assert row["proof"] is None
    assert row["paid_on_time"] is None
