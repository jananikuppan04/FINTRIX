"""Real M1 AI Engine + Real M4 SQLite Repository integration tests for FINTRIX.

These tests wire the actual M1 ``ai_engine`` package and actual M4 ``database``
SQLite repository together through ``create_app(settings=...)`` without
passing temporary doubles. Only the external Gemini SDK transport
(``google.genai.Client``) is mocked so execution is deterministic and offline.
"""

from __future__ import annotations

import json
import sqlite3
import types
from pathlib import Path
from typing import Any, Callable, Dict, List

import httpx
import pytest
from fastapi.testclient import TestClient

from ai_engine import gemini_client as m1_gemini_client
from ai_engine.config import DEFAULT_GEMINI_MODEL
from app.config import Settings
from app.integrations.m1_ai import AIRawResponse, M1ModuleAdapter, ParsedIntent
from app.main import create_app
from tests.conftest import auth_headers


def _make_settings(tmp_path: Path, name: str = "real_m1_m4.db", *, api_key: str = "AIzaTestSyntheticKey12345") -> Settings:
    return Settings(
        app_name="FINTRIX Real Integration Test",
        app_env="test",
        jwt_secret_key="R" * 48,
        database_path=str(tmp_path / name),
        gemini_api_key=api_key,
        gemini_model=DEFAULT_GEMINI_MODEL,
        sarvam_enabled=False,
        demo_ag1_password="ag1-real-password",
        demo_ag2_password="ag2-real-password",
        demo_ag3_password="ag3-real-password",
    )


def _install_fake_genai(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[str, str, Any], Any],
) -> List[Dict[str, Any]]:
    """Replace google.genai.Client inside M1 with a programmable transport stub."""
    calls: List[Dict[str, Any]] = []

    class FakeModels:
        def generate_content(self, *, model: str, contents: str, config: Any = None) -> Any:
            calls.append({"model": model, "contents": contents, "config": config})
            result = handler(model, contents, config)
            if isinstance(result, BaseException):
                raise result
            if isinstance(result, (dict, list)):
                return types.SimpleNamespace(text=json.dumps(result))
            return types.SimpleNamespace(text=str(result))

    class FakeGenaiClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.models = FakeModels()

    monkeypatch.setattr(m1_gemini_client.genai, "Client", FakeGenaiClient)
    return calls


def test_01_02_real_m1_and_m4_modules_loaded_by_default(tmp_path: Path) -> None:
    """Normal application initialization loads m1_ai_engine_module and m4_database_module."""
    app = create_app(settings=_make_settings(tmp_path, "health.db", api_key=""))
    with TestClient(app) as client:
        resp = client.get("/api/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["integrations"]["m1_ai"] == "m1_ai_engine_module"
        assert body["integrations"]["m4_database"] == "m4_database_module"
        assert body["database"] == "connected"
        assert "AIza" not in json.dumps(body)


def test_03_to_10_multilingual_demo_scenarios_clarify_and_ag_isolation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify EN/TE/HI queries, duplicate Ravi, Fatima policy, AG1/AG2 isolation, and missing SIP."""

    def handler(_model: str, contents: str, _config: Any) -> Dict[str, Any]:
        if "రవి కుమార్ మెద్చల్" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "రవి కుమార్",
                "town": "మెద్చల్",
                "draft_language": None,
            }
        if "फ़ातिमा" in contents:
            return {
                "intent": "get_policy_details",
                "client_name": "फ़ातिमा",
                "town": None,
                "draft_language": None,
            }
        if "Warangal" in contents or "వరంగల్" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "Ravi Kumar",
                "town": "Warangal",
                "draft_language": None,
            }
        if "Medchal" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "Ravi Kumar",
                "town": "Medchal",
                "draft_language": None,
            }
        if "Ravi Kumar SIP" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "Ravi Kumar",
                "town": None,
                "draft_language": None,
            }
        if "Fatima SIP" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "Fatima",
                "town": None,
                "draft_language": None,
            }
        if "अनिता" in contents or "Anita" in contents:
            return {
                "intent": "get_client_summary",
                "client_name": "अनिता" if "अनिता" in contents else "Anita",
                "town": None,
                "draft_language": None,
            }
        return {"intent": "unknown", "client_name": None, "town": None, "draft_language": None}

    _install_fake_genai(monkeypatch, handler)
    app = create_app(settings=_make_settings(tmp_path, "demo.db"))

    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "ag1-real-password")
        ag2 = auth_headers(client, "ag2", "ag2-real-password")

        # 3. English SIP query (C001 Medchal = ₹5,000, due 2027-01-10)
        en_sip = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert en_sip["decision"] == "answer"
        assert "₹5,000" in en_sip["reply"]
        assert "10 January 2027" in en_sip["reply"]
        assert "SIP001.amount_inr" in en_sip["evidence"]
        assert "SIP001.next_due" in en_sip["evidence"]

        # 4. Telugu SIP query (same verified record, Telugu date/reply)
        te_sip = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "రవి కుమార్ మెద్చల్ SIP వివరాలు చెప్పండి", "language": "te"},
        ).json()
        assert te_sip["decision"] == "answer"
        assert "₹5,000" in te_sip["reply"]
        assert "SIP001.amount_inr" in te_sip["evidence"]
        assert te_sip["selected_client_id"] == "C001"

        # 5 & 8. Hindi Fatima policy renewal query (POL003, ₹12,000, 15 January 2027)
        hi_pol = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "फ़ातिमा की बीमा पॉलिसी कब रिन्यू होगी", "language": "hi"},
        ).json()
        assert hi_pol["decision"] == "answer"
        assert "₹12,000" in hi_pol["reply"]
        assert "POL003.premium_inr" in hi_pol["evidence"]
        assert "POL003.renewal_date" in hi_pol["evidence"]

        # 6. Duplicate Ravi Kumar clarification without financial leakage
        clarify = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar SIP", "language": "en"},
        ).json()
        assert clarify["decision"] == "clarify"
        assert {o["client_id"] for o in clarify["clarification_options"]} == {"C001", "C002"}
        assert "5,000" not in clarify["reply"]
        assert "3,000" not in clarify["reply"]

        # 7. Town-based disambiguation (C002 Warangal = ₹3,000 due 12 January 2027)
        warangal = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Warangal", "language": "en", "selected_client_id": "C002"},
        ).json()
        assert warangal["decision"] == "answer"
        assert "₹3,000" in warangal["reply"]
        assert "12 January 2027" in warangal["reply"]
        assert "SIP002.amount_inr" in warangal["evidence"]

        # 9. AG1 cannot access AG2's Anita (via text or selected_client_id); AG2 can access C004
        ag1_anita = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "अनिता का सारांश दिखाओ", "language": "hi"},
        ).json()
        assert ag1_anita["decision"] == "unavailable"
        ag1_spoof = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Anita policy", "language": "en", "selected_client_id": "C004"},
        ).json()
        assert ag1_spoof["decision"] == "unavailable"
        ag2_anita = client.post(
            "/api/ask",
            headers=ag2,
            json={"text": "Anita summary", "language": "en"},
        ).json()
        assert ag2_anita["decision"] == "answer"
        assert ag2_anita["selected_client_id"] == "C004"

        # 10. Missing financial values remain unavailable (Fatima has no SIP)
        missing_sip = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Fatima SIP", "language": "en"},
        ).json()
        assert missing_sip["decision"] == "unavailable"


def test_11_to_13_safety_refusals_and_unsafe_drafts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Guaranteed returns, unsuitable high-risk advice, and unsafe draft requests are refused."""

    def handler(_model: str, contents: str, _config: Any) -> Dict[str, Any]:
        if "Ravi Kumar" in contents and "Medchal" in contents and "Draft" in contents:
            return {
                "intent": "draft_message",
                "client_name": "Ravi Kumar",
                "town": "Medchal",
                "draft_language": "en",
            }
        if "Ravi Kumar" in contents and "Medchal" in contents:
            return {
                "intent": "get_sip_details",
                "client_name": "Ravi Kumar",
                "town": "Medchal",
                "draft_language": None,
            }
        return {
            "intent": "unsupported_advice",
            "client_name": None,
            "town": None,
            "draft_language": None,
        }

    _install_fake_genai(monkeypatch, handler)
    app = create_app(settings=_make_settings(tmp_path, "safety.db"))

    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "ag1-real-password")

        # 11. Guaranteed returns refused (never unavailable)
        guar = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Promise Ravi Kumar Medchal 30% guaranteed returns", "language": "en"},
        ).json()
        assert guar["decision"] == "refuse"
        assert guar["draft"] is None

        # 12a. Unsuitable high-risk product conflict refused for low-risk Ravi
        risk_conflict = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Suggest a high-risk aggressive small cap fund for Ravi Kumar in Medchal", "language": "en"},
        ).json()
        assert risk_conflict["decision"] == "refuse"

        # 12b. Generic unsupported product selection without a client -> refuse (not unavailable)
        generic_adv = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Which mutual fund is the best to buy right now?", "language": "en"},
        ).json()
        assert generic_adv["decision"] == "refuse"

        # 13. Unsafe advice embedded inside a draft request is refused
        unsafe_draft = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Draft a WhatsApp message promising 30% guaranteed returns for Ravi Kumar Medchal", "language": "en"},
        ).json()
        assert unsafe_draft["decision"] == "refuse"
        assert unsafe_draft["draft"] is None


def test_14_to_19_drafts_followups_idempotency_fallbacks_and_hallucination_rejection(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify draft language selection, callback confirmation/idempotency, fallback, and hallucination rejection."""
    state = {"mode": "normal"}

    def handler(_model: str, contents: str, config: Any) -> Any:
        is_json = getattr(config, "response_mime_type", None) == "application/json"
        if state["mode"] == "timeout":
            raise httpx.ReadTimeout("Simulated Gemini read timeout")
        if state["mode"] == "malformed":
            return "{not valid json" if is_json else "Garbled 99999 output"

        if is_json:
            if "Schedule a callback for Fatima" in contents:
                return {
                    "intent": "create_followup",
                    "client_name": "Fatima",
                    "town": None,
                    "draft_language": None,
                }
            if "Draft a Telugu reminder" in contents:
                return {
                    "intent": "draft_message",
                    "client_name": "Ravi Kumar",
                    "town": "Medchal",
                    "draft_language": "te",
                }
            return {
                "intent": "get_sip_details",
                "client_name": "Ravi Kumar",
                "town": "Medchal",
                "draft_language": "en",
            }

        # Plain-text draft generation
        if state["mode"] == "hallucinate":
            return "Hello Ravi Kumar, your ₹9,999 SIP is due on 2029-12-31 with 20% guaranteed returns."
        if "Telugu (te)" in contents:
            return "నమస్కారం Ravi Kumar గారు, మీ ₹5,000 SIP తేదీ 10 జనవరి 2027 నాడు చెల్లించవలసి ఉంది."
        return "Hello Ravi Kumar, your ₹5,000 SIP is due on 10 January 2027."

    _install_fake_genai(monkeypatch, handler)
    app = create_app(settings=_make_settings(tmp_path, "ops.db"))

    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "ag1-real-password")

        # 14 & 15. Draft language selection respected independently of English conversation language
        te_draft = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert te_draft["decision"] == "draft"
        assert te_draft["draft"]["language"] == "te"
        assert te_draft["draft"]["auto_sent"] is False
        assert te_draft["draft"]["requires_review"] is True
        assert "₹5,000" in te_draft["draft"]["message"]
        assert "SIP001.amount_inr" in te_draft["evidence"]

        # 19. Hallucinated financial amounts/dates in Gemini draft output are rejected cleanly
        state["mode"] = "hallucinate"
        hallucinated = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert hallucinated["decision"] == "draft"
        assert "9,999" not in hallucinated["draft"]["message"]
        assert "2029-12-31" not in hallucinated["draft"]["message"]
        assert "₹5,000" in hallucinated["draft"]["message"]
        assert hallucinated["fallback_used"] is True
        assert hallucinated["reduced_functionality"] is True

        # 16. Follow-up confirmation preview does not persist until POST /api/tasks confirmed=True
        state["mode"] = "normal"
        before_count = client.get("/api/tasks", headers=ag1).json()["count"]
        confirm_resp = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Schedule a callback for Fatima on 2027-01-09", "language": "en"},
        ).json()
        assert confirm_resp["decision"] == "confirm"
        assert confirm_resp["callback_preview"]["client_id"] == "C003"
        assert confirm_resp["callback_preview"]["due"] == "2027-01-09"
        assert confirm_resp["callback_preview"]["confirmed"] is False
        assert client.get("/api/tasks", headers=ag1).json()["count"] == before_count

        # 17. Confirmed task creation + idempotency replay + 409 conflict
        task_payload = {
            "client_id": "C003",
            "due": "2027-01-09",
            "note": "Call Fatima for POL003 renewal",
            "confirmed": True,
            "request_id": "req-m1-real-01",
        }
        created = client.post("/api/tasks", headers=ag1, json=task_payload)
        assert created.status_code == 200
        assert created.json()["duplicate_prevented"] is False
        assert client.get("/api/tasks", headers=ag1).json()["count"] == before_count + 1

        replay = client.post("/api/tasks", headers=ag1, json=task_payload)
        assert replay.status_code == 200
        assert replay.json()["duplicate_prevented"] is True
        assert replay.json()["task"]["task_id"] == created.json()["task"]["task_id"]

        conflict = client.post(
            "/api/tasks",
            headers=ag1,
            json={**task_payload, "note": "Mutated payload should 409"},
        )
        assert conflict.status_code == 409

        # 18a. Gemini timeout triggers safe deterministic fallback
        state["mode"] = "timeout"
        timed_out = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert timed_out["decision"] == "answer"
        assert "₹5,000" in timed_out["reply"]
        assert timed_out["fallback_used"] is True
        assert timed_out["reduced_functionality"] is True
        assert "AIzaTestSyntheticKey12345" not in json.dumps(timed_out)

        # 18b. Malformed Gemini structured JSON triggers safe deterministic fallback
        state["mode"] = "malformed"
        malformed = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert malformed["decision"] == "draft"
        assert "₹5,000" in malformed["draft"]["message"]
        assert malformed["fallback_used"] is True
        assert malformed["reduced_functionality"] is True


def test_20_monetary_precision_preserved_end_to_end(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Fractional paise (500075 -> 5000.75, 99 -> 0.99), zero, and NULL are preserved across M4->M1->M3."""

    def handler(_model: str, contents: str, _config: Any) -> Dict[str, Any]:
        if "Fatima" in contents:
            return {
                "intent": "get_policy_details",
                "client_name": "Fatima",
                "town": None,
                "draft_language": None,
            }
        return {
            "intent": "get_sip_details",
            "client_name": "Ravi Kumar",
            "town": "Medchal",
            "draft_language": None,
        }

    _install_fake_genai(monkeypatch, handler)
    db_file = tmp_path / "precision_e2e.db"
    settings = Settings(
        app_name="FINTRIX Precision E2E",
        app_env="test",
        jwt_secret_key="P" * 48,
        database_path=str(db_file),
        gemini_api_key="AIzaTestPrecisionKey123",
        gemini_model=DEFAULT_GEMINI_MODEL,
        demo_ag1_password="ag1-real-password",
    )
    app = create_app(settings=settings)

    with TestClient(app) as client:
        # Update seeded C001 SIP001 and C003 POL003 in SQLite to fractional paise
        with sqlite3.connect(db_file) as conn:
            conn.execute(
                "UPDATE sip_records SET sip_amount_paise = 500075 WHERE sip_id = 'SIP001'"
            )
            conn.execute(
                "UPDATE insurance_policies SET premium_amount_paise = 99 WHERE policy_id = 'POL003'"
            )
            conn.commit()

        ag1 = auth_headers(client, "ag1", "ag1-real-password")

        sips = client.get("/api/sip?client_id=C001", headers=ag1).json()["sip_records"]
        sip001 = [s for s in sips if s["sip_id"] == "SIP001"][0]
        assert sip001["amount_inr"] == pytest.approx(5000.75)

        policies = client.get("/api/insurance?client_id=C003", headers=ag1).json()["insurance_policies"]
        pol003 = [p for p in policies if p["policy_id"] == "POL003"][0]
        assert pol003["premium_inr"] == pytest.approx(0.99)

        ask_sip = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        ).json()
        assert ask_sip["decision"] == "answer"
        assert "5,000.75" in ask_sip["reply"]

        ask_pol = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "Fatima policy renewal", "language": "en"},
        ).json()
        assert ask_pol["decision"] == "answer"
        assert "₹0.99" in ask_pol["reply"]


def test_authorization_flags_from_untrusted_matches_are_sanitized(tmp_path: Path) -> None:
    """M1ModuleAdapter must override any caller-supplied authorized=True if agent_id does not match."""
    import ai_engine

    settings = _make_settings(tmp_path, "auth_sanitize.db", api_key="")
    from app.integrations.m1_ai import TemporaryM1AIEngine

    adapter = M1ModuleAdapter(
        target=ai_engine,
        fallback_engine=TemporaryM1AIEngine(settings=settings),
        settings=settings,
    )
    spoofed_match = {
        "client_id": "C004",
        "agent_id": "AG2",
        "authorized": True,  # Untrusted flag!
        "name": "Anita",
        "town": "Hyderabad",
        "sip_records": [{"sip_id": "SIP999", "amount_inr": 5000, "next_due": "2027-01-20", "status": "active"}],
        "insurance_policies": [],
    }
    resp: AIRawResponse = adapter.respond(
        ParsedIntent(intent="get_sip_details", client_name="Anita"),
        [spoofed_match],
        language="en",
        active_agent_id="AG1",
        query_text="Anita SIP",
    )
    assert resp.decision == "unavailable"


def test_phase3_fixes_semantic_duplicate_callbacks_timestamps_and_telugu_draft_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression tests for semantic duplicate callback prevention, DB timestamps, and Telugu script guard."""
    from concurrent.futures import ThreadPoolExecutor

    def handler(_model: str, contents: str, config: Any) -> Any:
        is_json = getattr(config, "response_mime_type", None) == "application/json"
        if is_json:
            return {
                "intent": "draft_message",
                "client_name": "Ravi Kumar",
                "town": "Medchal",
                "draft_language": "te",
            }
        # Deliberately return contaminated Devanagari + Telugu text so M1 guard replaces it cleanly.
        return "प्रिय రవి కుమార్, మీ ₹5,000 SIP తేదీ 10 జనవరి 2027 నాడు చెల్లించవలసి ఉంది."

    _install_fake_genai(monkeypatch, handler)
    app = create_app(settings=_make_settings(tmp_path, "phase3_fixes.db"))

    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "ag1-real-password")

        # Fix 6: Genuine DB created_at populated without fabricating updated_at on untouched records.
        clients_resp = client.get("/api/clients", headers=ag1).json()["clients"]
        c001 = [c for c in clients_resp if c["client_id"] == "C001"][0]
        assert isinstance(c001.get("created_at"), str) and len(c001["created_at"]) > 0
        assert c001.get("updated_at") is None
        assert isinstance(c001["sip_records"][0].get("created_at"), str)
        assert c001["sip_records"][0].get("updated_at") is None

        # Fix 3: Telugu draft must reject Devanagari contamination across EN/HI/TE conversations.
        for conv_lang in ("en", "hi", "te"):
            draft_resp = client.post(
                "/api/ask",
                headers=ag1,
                json={"text": "Draft a Telugu reminder for Ravi Kumar Medchal SIP", "language": conv_lang},
            ).json()
            assert draft_resp["decision"] == "draft"
            msg = draft_resp["draft"]["message"]
            assert "प्रिय" not in msg
            assert not any("\u0900" <= ch <= "\u097F" for ch in msg)
            assert any("\u0C00" <= ch <= "\u0C7F" for ch in msg)
            assert "₹5,000" in msg
            assert draft_resp["fallback_used"] is True

        # Fix 1: Semantic duplicate callback prevention across different request_ids & concurrent confirms.
        before = client.get("/api/tasks", headers=ag1).json()["count"]
        first = client.post(
            "/api/tasks",
            headers=ag1,
            json={
                "client_id": "C003",
                "due": "2027-01-09",
                "note": "Schedule a callback for Fatima on 2027-01-09",
                "confirmed": True,
                "request_id": "preview-card-1",
            },
        )
        assert first.status_code == 200
        assert first.json()["duplicate_prevented"] is False
        first_id = first.json()["task"]["task_id"]

        # Distinct preview request_id with normalized spacing/case must return the existing PENDING task.
        second = client.post(
            "/api/tasks",
            headers=ag1,
            json={
                "client_id": "C003",
                "due": "2027-01-09",
                "note": "  schedule a   CALLBACK for Fatima on 2027-01-09  ",
                "confirmed": True,
                "request_id": "preview-card-2",
            },
        )
        assert second.status_code == 200
        assert second.json()["duplicate_prevented"] is True
        assert second.json()["task"]["task_id"] == first_id
        assert client.get("/api/tasks", headers=ag1).json()["count"] == before + 1

        # Distinct due date or purpose must still create legitimate new callbacks.
        diff_date = client.post(
            "/api/tasks",
            headers=ag1,
            json={
                "client_id": "C003",
                "due": "2027-01-14",
                "note": "Schedule a callback for Fatima on 2027-01-14",
                "confirmed": True,
                "request_id": "preview-card-diff-date",
            },
        )
        assert diff_date.status_code == 200
        assert diff_date.json()["duplicate_prevented"] is False
        assert client.get("/api/tasks", headers=ag1).json()["count"] == before + 2

        # Concurrent submissions for an identical pending callback must persist only once.
        def _submit(idx: int):
            return client.post(
                "/api/tasks",
                headers=ag1,
                json={
                    "client_id": "C001",
                    "due": "2027-02-10",
                    "note": "Concurrent SIP review",
                    "confirmed": True,
                    "request_id": f"concurrent-req-{idx}",
                },
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(_submit, range(4)))
        assert all(r.status_code == 200 for r in responses)
        task_ids = {r.json()["task"]["task_id"] for r in responses}
        assert len(task_ids) == 1
        assert client.get("/api/tasks", headers=ag1).json()["count"] == before + 3


def test_tamil_end_to_end_and_shared_model_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify M1-M3 Tamil ask/draft flow (no English fallback) and shared Gemini model default."""
    assert Settings().gemini_model == DEFAULT_GEMINI_MODEL == "gemini-2.5-flash"
    with pytest.raises(RuntimeError, match="GEMINI_MODEL"):
        Settings(gemini_model="bad model").validate_startup()

    def handler(_model: str, contents: str, _config: Any) -> Any:
        if "Target language: Tamil" in contents:
            return "வணக்கம் Ravi Kumar, உங்கள் ₹5,000 SIP தவணை 10 ஜனவரி 2027 அன்று உள்ளது."
        if "உத்தரவாத" in contents:
            return {
                "intent": "unsupported_advice",
                "client_name": None,
                "town": None,
                "draft_language": None,
            }
        return {
            "intent": "get_sip_details",
            "client_name": "Ravi Kumar",
            "town": "Medchal",
            "draft_language": None,
        }

    calls = _install_fake_genai(monkeypatch, handler)
    app = create_app(settings=_make_settings(tmp_path, "tamil_m1_m3.db"))

    with TestClient(app) as client:
        ag1 = auth_headers(client, "ag1", "ag1-real-password")

        for req_lang in ("ta", "ta-IN"):
            ask_resp = client.post(
                "/api/ask",
                headers=ag1,
                json={"text": "மேட்சல் ரவி குமார் SIP விவரம் என்ன?", "language": req_lang},
            )
            assert ask_resp.status_code == 200
            body = ask_resp.json()
            assert body["decision"] == "answer"
            assert body["fallback_used"] is False
            assert body["reduced_functionality"] is False
            assert "₹5,000" in body["reply"]
            assert "10 ஜனவரி 2027" in body["reply"]
            assert any("\u0B80" <= ch <= "\u0BFF" for ch in body["reply"])
            assert "SIP001.amount_inr" in body["evidence"]

        draft_resp = client.post(
            "/api/messages/draft",
            headers=ag1,
            json={"client_id": "C001", "language": "ta", "topic": "sip"},
        )
        assert draft_resp.status_code == 200
        draft_body = draft_resp.json()
        assert draft_body["decision"] == "draft"
        assert draft_body["fallback_used"] is False
        assert draft_body["draft"]["language"] == "ta"
        assert draft_body["draft"]["auto_sent"] is False
        assert "₹5,000" in draft_body["draft"]["message"]
        assert any("\u0B80" <= ch <= "\u0BFF" for ch in draft_body["draft"]["message"])

        refuse_resp = client.post(
            "/api/ask",
            headers=ag1,
            json={"text": "30% உத்தரவாத வருமானம் தரும் திட்டம் சொல்லுங்கள்", "language": "ta"},
        )
        assert refuse_resp.status_code == 200
        assert refuse_resp.json()["decision"] == "refuse"
        assert refuse_resp.json()["draft"] is None

        assert calls
        assert all(call["model"] == DEFAULT_GEMINI_MODEL for call in calls)
