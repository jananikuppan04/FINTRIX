"""Mocked tests for POST /api/voice/transcribe, Sarvam Saaras v4 adapter, consent, and audio validation."""

from __future__ import annotations

import io
import json
import struct
import wave
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.core.audio_validation import BoundedAudioUpload
from app.core.logging import redact_sensitive_text
from app.integrations.m4_db import M4RepositoryAdapter
from app.main import create_app
from tests.conftest import auth_headers
from tests.test_m2_and_m4_contracts import FakeM4Repository


def _make_wav_bytes(duration_seconds: float, sample_rate: int = 16000) -> bytes:
    buf = io.BytesIO()
    nframes = int(duration_seconds * sample_rate)
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(b"\x00\x00" * nframes)
    return buf.getvalue()


def _ebml_element(eid_bytes: bytes, payload: bytes) -> bytes:
    size = len(payload)
    # Use 4-byte VINT size encoding for simplicity (values up to 2^28-2)
    vint_size = (0x10000000 | size).to_bytes(4, "big")
    return eid_bytes + vint_size + payload


def _make_webm_bytes(duration_seconds: float) -> bytes:
    """Build a minimal valid EBML/WebM container with Segment -> Info -> TimestampScale + Duration."""
    ebml_header = _ebml_element(
        b"\x1a\x45\xdf\xa3",
        _ebml_element(b"\x42\x82", b"webm"),
    )
    ts_scale = _ebml_element(b"\x2a\xd7\xb1", (1_000_000).to_bytes(4, "big"))
    dur_ms = duration_seconds * 1000.0
    duration_el = _ebml_element(b"\x44\x89", struct.pack(">d", dur_ms))
    info = _ebml_element(b"\x15\x49\xa9\x66", ts_scale + duration_el)
    segment = _ebml_element(b"\x18\x53\x80\x67", info)
    return ebml_header + segment


def _ebml_unknown_size_element(eid_bytes: bytes, payload: bytes) -> bytes:
    return eid_bytes + b"\x01\xff\xff\xff\xff\xff\xff\xff" + payload


def _make_streaming_webm_bytes(
    cluster_timestamps_ms: list[int],
    *,
    last_block_rel_ms: int = 40,
    use_block_group: bool = False,
) -> bytes:
    """Build a live-MediaRecorder-style WebM without Info.Duration and with unknown-size Segment/Clusters."""
    ebml_header = _ebml_element(
        b"\x1a\x45\xdf\xa3",
        _ebml_element(b"\x42\x82", b"webm"),
    )
    ts_scale = _ebml_element(b"\x2a\xd7\xb1", (1_000_000).to_bytes(4, "big"))
    info = _ebml_element(b"\x15\x49\xa9\x66", ts_scale)
    tracks = _ebml_element(b"\x16\x54\xae\x6b", b"\x00\x00\x00\x00")

    clusters = bytearray()
    for idx, ts_ms in enumerate(cluster_timestamps_ms):
        cluster_ts_el = _ebml_element(b"\xe7", ts_ms.to_bytes(4, "big"))
        rel_ts = last_block_rel_ms if idx == len(cluster_timestamps_ms) - 1 else 0
        block_payload = b"\x81" + struct.pack(">h", rel_ts) + b"\x80\xaa\xbb"
        if use_block_group:
            block_item = _ebml_element(b"\xa0", _ebml_element(b"\xa1", block_payload))
        else:
            block_item = _ebml_element(b"\xa3", block_payload)
        clusters.extend(_ebml_unknown_size_element(b"\x1f\x43\xb6\x75", cluster_ts_el + block_item))

    segment = _ebml_unknown_size_element(b"\x18\x53\x80\x67", info + tracks + bytes(clusters))
    return ebml_header + segment


class VoiceConsentFakeM4(FakeM4Repository):
    """Fake M4 repository extended to return voice & third-party ASR consent flags."""

    def __init__(self, voice_consent: bool = True, asr_consent: bool = True) -> None:
        super().__init__()
        self._consents["C001"] = {
            "client_id": "C001",
            "messaging_consent": True,
            "voice_recording_consent": voice_consent,
            "third_party_asr_consent": asr_consent,
            "channel": "voice",
        }


def _voice_settings(
    tmp_path: Path,
    *,
    sarvam_enabled: bool = True,
    sarvam_api_key: str = "sarvam-test-secret-key",
    max_audio_mb: int = 1,
    rate_limit_voice_max: int = 20,
    max_concurrency: int = 5,
) -> Settings:
    return Settings(
        app_name="FINTRIX Voice Test API",
        app_env="test",
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        database_path=str(tmp_path / "voice_test.db"),
        sarvam_enabled=sarvam_enabled,
        sarvam_api_key=sarvam_api_key,
        sarvam_base_url="https://api.sarvam.ai",
        sarvam_model="saaras:v4",
        sarvam_mode="codemix",
        sarvam_timeout_seconds=5.0,
        sarvam_max_audio_mb=max_audio_mb,
        sarvam_max_duration_seconds=30.0,
        sarvam_max_concurrency=max_concurrency,
        rate_limit_voice_max=rate_limit_voice_max,
        rate_limit_voice_window_seconds=60,
        rate_limit_voice_global_max=50,
        demo_ag1_password="ag1-test-password",
    )


def test_voice_requires_auth_and_authorized_role(tmp_path: Path) -> None:
    settings = _voice_settings(tmp_path)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))
    wav = _make_wav_bytes(1.0)

    with TestClient(app) as client:
        # Missing JWT -> 401
        unauth = client.post(
            "/api/voice/transcribe",
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert unauth.status_code == 401

        # Guest role -> 403
        now = datetime.now(timezone.utc)
        guest_token = jwt.encode(
            {"sub": "AG1", "name": "Guest", "role": "guest", "iat": int(now.timestamp()), "exp": int((now + timedelta(minutes=10)).timestamp())},
            settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
        forbidden = client.post(
            "/api/voice/transcribe",
            headers={"Authorization": f"Bearer {guest_token}"},
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert forbidden.status_code == 403
        assert forbidden.json()["code"] == "forbidden"


def test_voice_consent_fails_closed_under_current_m4_contract(tmp_path: Path) -> None:
    # Default TemporaryM4SQLiteRepository only has messaging_consent=True, NOT voice/ASR consent.
    settings = _voice_settings(tmp_path)
    app = create_app(settings=settings)
    wav = _make_wav_bytes(1.0)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")

        # Even if client passes consent_acknowledged=true, backend must fail closed (403)
        r_with_client = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001", "consent_acknowledged": "true"},
        )
        assert r_with_client.status_code == 403
        assert r_with_client.json()["code"] == "voice_consent_required"

        # Without client_id -> fails closed (403)
        r_no_client = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
        )
        assert r_no_client.status_code == 403
        assert r_no_client.json()["code"] == "voice_consent_required"

        # Unowned client C004 -> 404
        r_other_client = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C004"},
        )
        assert r_other_client.status_code == 404


def test_voice_partial_consent_denied(tmp_path: Path) -> None:
    settings = _voice_settings(tmp_path)
    # Voice consent True, third-party ASR consent False -> must refuse
    fake = VoiceConsentFakeM4(voice_consent=True, asr_consent=False)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(fake))
    wav = _make_wav_bytes(1.0)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        resp = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert resp.status_code == 403
        assert resp.json()["code"] == "voice_consent_required"


def test_voice_feature_disabled_returns_503(tmp_path: Path) -> None:
    settings = _voice_settings(tmp_path, sarvam_enabled=False, sarvam_api_key="")
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))
    wav = _make_wav_bytes(1.0)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        resp = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert resp.status_code == 503
        assert resp.json()["code"] == "voice_provider_disabled"


def test_voice_valid_wav_and_webm_sarvam_codemix_request_and_response(tmp_path: Path, monkeypatch) -> None:
    settings = _voice_settings(tmp_path)
    fake_m4 = VoiceConsentFakeM4()
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(fake_m4))

    captured: Dict[str, Any] = {}
    original_post = httpx.Client.post

    class FakeSarvamResp:
        status_code = 200
        headers: Dict[str, str] = {}

        def json(self) -> dict:
            return {
                "request_id": "sarvam-req-123",
                "transcript": "Ravi Kumar Medchal యొక్క monthly SIP ఎంత?",
                "language_code": "te-IN",
                "language_probability": 0.94,
            }

    def fake_post(self, url, *args, **kwargs):
        if "api.sarvam.ai/speech-to-text" not in str(url):
            return original_post(self, url, *args, **kwargs)
        captured["url"] = str(url)
        captured["headers"] = dict(kwargs.get("headers") or {})
        captured["data"] = dict(kwargs.get("data") or {})
        captured["files"] = kwargs.get("files")
        return FakeSarvamResp()

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")

        # 1. Valid WAV upload
        wav = _make_wav_bytes(2.0)
        resp_wav = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("query.wav", wav, "audio/wav")},
            data={"client_id": "C001", "language_code": "te", "client_request_id": "ui-te-001"},
        )
        assert resp_wav.status_code == 200
        body = resp_wav.json()
        assert body["transcript_id"].startswith("VTR-")
        assert body["client_request_id"] == "ui-te-001"
        assert body["transcript"] == "Ravi Kumar Medchal యొక్క monthly SIP ఎంత?"
        assert body["detected_language"] == "te-IN"
        assert body["language_probability"] == 0.94
        assert body["provider"] == "sarvam"
        assert body["model"] == "saaras:v4"
        assert body["mode"] == "codemix"
        assert body["review_required"] is True
        assert body["provider_request_id"] == "sarvam-req-123"

        # Verify exact Sarvam outbound request contract
        assert captured["url"] == "https://api.sarvam.ai/speech-to-text"
        assert captured["headers"]["api-subscription-key"] == "sarvam-test-secret-key"
        assert captured["data"]["model"] == "saaras:v4"
        assert captured["data"]["mode"] == "codemix"
        assert captured["data"]["language_code"] == "te-IN"

        # 2. Valid WebM/Opus upload (browser MediaRecorder format)
        webm = _make_webm_bytes(3.5)
        resp_webm = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("mic.webm", webm, "audio/webm;codecs=opus")},
            data={"client_id": "C001"},
        )
        assert resp_webm.status_code == 200
        assert captured["data"]["language_code"] == "unknown"

        # Verify audit log does NOT store raw audio or transcript text
        serialized_audits = json.dumps(fake_m4.audit_calls)
        assert "sarvam-test-secret-key" not in serialized_audits
        assert "monthly SIP ఎంత" not in serialized_audits
        assert any(a["action"] == "voice_transcribe" and a["decision"] == "allow" for a in fake_m4.audit_calls)


def test_voice_empty_corrupt_unsupported_oversized_and_overduration(tmp_path: Path) -> None:
    settings = _voice_settings(tmp_path, max_audio_mb=1)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")

        # Empty audio -> 422 empty_audio
        r_empty = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("empty.wav", b"", "audio/wav")},
            data={"client_id": "C001"},
        )
        assert r_empty.status_code == 422
        assert r_empty.json()["code"] == "empty_audio"

        # Corrupt WAV -> 422 invalid_audio
        r_corrupt = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("bad.wav", b"RIFF1234WAVEgarbagebytes", "audio/wav")},
            data={"client_id": "C001"},
        )
        assert r_corrupt.status_code == 422
        assert r_corrupt.json()["code"] == "invalid_audio"

        # Disguised non-audio PDF -> 415 unsupported_audio_format
        r_pdf = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("fake.wav", b"%PDF-1.7-fake-document-contents", "application/pdf")},
            data={"client_id": "C001"},
        )
        assert r_pdf.status_code == 415
        assert r_pdf.json()["code"] == "unsupported_audio_format"

        # Oversized (> 1 MB) -> 413 payload_too_large
        oversized = b"RIFF" + (b"\x00" * (1024 * 1024 + 5000))
        r_big = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("huge.wav", oversized, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert r_big.status_code == 413
        assert r_big.json()["code"] == "payload_too_large"

        # Over-duration WAV (> 30s) -> 422 audio_duration_exceeded
        long_wav = _make_wav_bytes(31.0, sample_rate=8000)
        r_long_wav = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("long.wav", long_wav, "audio/wav")},
            data={"client_id": "C001"},
        )
        assert r_long_wav.status_code == 422
        assert r_long_wav.json()["code"] == "audio_duration_exceeded"

        # Over-duration WebM (> 30s) -> 422 audio_duration_exceeded
        long_webm = _make_webm_bytes(35.0)
        r_long_webm = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("long.webm", long_webm, "audio/webm")},
            data={"client_id": "C001"},
        )
        assert r_long_webm.status_code == 422
        assert r_long_webm.json()["code"] == "audio_duration_exceeded"

        # Verify existing JSON endpoint still enforces 65,536-byte limit
        big_json = client.post(
            "/api/ask",
            headers=headers,
            content=b'{"text":"' + (b"a" * 70000) + b'","language":"en"}',
            params=None,
        )
        assert big_json.status_code == 413


def test_streaming_webm_unknown_size_clusters_and_real_m4_consent_flow(tmp_path: Path, monkeypatch) -> None:
    """Verify MediaRecorder-style unknown-size WebM streams (no Info.Duration) and real M4 consent enforcement."""
    from app.core.audio_validation import validate_audio_upload

    # 1. Unknown-size Segment with 6 unknown-size Clusters (> old depth limit 4) and no Info.Duration
    streaming_ok = _make_streaming_webm_bytes([0, 1000, 2000, 3000, 4000, 5000], last_block_rel_ms=120)
    validated = validate_audio_upload(
        BoundedAudioUpload(
            audio_buffer=io.BytesIO(streaming_ok),
            filename="fintrix-query.webm",
            declared_content_type="audio/webm;codecs=opus",
            fields={},
        ),
        max_duration_seconds=30.0,
    )
    assert validated.container == "webm"
    assert validated.mime_type == "audio/webm"
    assert validated.duration_seconds == 5.12

    # 2. BlockGroup-based streaming WebM with >30s duration is rejected
    over_duration_streaming = _make_streaming_webm_bytes([0, 10000, 20000, 30500], use_block_group=True)
    with pytest.raises(Exception) as exc_info:
        validate_audio_upload(
            BoundedAudioUpload(
                audio_buffer=io.BytesIO(over_duration_streaming),
                filename="long-stream.webm",
                declared_content_type="audio/webm",
                fields={},
            ),
            max_duration_seconds=30.0,
        )
    assert getattr(exc_info.value, "code", None) == "audio_duration_exceeded"

    # 3. Single-timestamp empty duration streaming WebM is rejected cleanly (422 invalid_audio)
    zero_dur_streaming = _make_streaming_webm_bytes([0], last_block_rel_ms=0)
    with pytest.raises(Exception) as zero_exc:
        validate_audio_upload(
            BoundedAudioUpload(
                audio_buffer=io.BytesIO(zero_dur_streaming),
                filename="zero.webm",
                declared_content_type="audio/webm",
                fields={},
            ),
            max_duration_seconds=30.0,
        )
    assert getattr(zero_exc.value, "code", None) == "invalid_audio"

    # 4. Real M4 integration (no fake M4): seeded C002 has voice+ASR consent, C001 fails closed (403)
    settings = _voice_settings(tmp_path)
    app = create_app(settings=settings)

    class FakeSarvamCodemixResp:
        status_code = 200
        headers: Dict[str, str] = {}

        def json(self) -> dict:
            return {
                "request_id": "sarvam-stream-001",
                "transcript": "Please मेरे account का balance बताइए",
                "language_code": "hi-IN",
                "language_probability": 0.91,
            }

    original_post = httpx.Client.post
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, *a, **kw: FakeSarvamCodemixResp()
        if "api.sarvam.ai/speech-to-text" in str(url)
        else original_post(self, url, *a, **kw),
    )

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")

        # C001 remains fail-closed (0, 0)
        refused = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("stream.webm", streaming_ok, "audio/webm;codecs=opus")},
            data={"client_id": "C001", "language_code": "ta-IN"},
        )
        assert refused.status_code == 403
        assert refused.json()["code"] == "voice_consent_required"

        # Seeded demo voice-consented client C002 succeeds end-to-end with streaming WebM
        accepted = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("stream.webm", streaming_ok, "audio/webm;codecs=opus")},
            data={"client_id": "C002", "language_code": "hi-IN"},
        )
        assert accepted.status_code == 200
        assert accepted.json()["review_required"] is True
        assert accepted.json()["transcript"] == "Please मेरे account का balance बताइए"

        # Revoking consent fails closed immediately on subsequent ASR requests (no external Sarvam call).
        app.state.db_repo._target.set_voice_asr_consent("AG1", "C002", False, False, source="TEST_REVOKE")
        monkeypatch.setattr(
            httpx.Client,
            "post",
            lambda self, url, *a, **kw: (_ for _ in ()).throw(AssertionError("Sarvam must not be called after revocation"))
            if "api.sarvam.ai/speech-to-text" in str(url)
            else original_post(self, url, *a, **kw),
        )
        revoked = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("stream.webm", streaming_ok, "audio/webm;codecs=opus")},
            data={"client_id": "C002", "language_code": "ta-IN"},
        )
        assert revoked.status_code == 403
        assert revoked.json()["code"] == "voice_consent_required"


@pytest.mark.parametrize(
    ("lang_code", "transcript"),
    [
        ("ta-IN", "எனக்கு savings account details சொல்லுங்கள்"),
        ("te-IN", "నాకు savings account details చెప్పండి"),
        ("hi-IN", "मुझे savings account details बताइए"),
        ("en-IN", "Please मेरे account का balance बताइए"),
    ],
)
def test_voice_codemix_pairs_contract_and_review_required(
    tmp_path: Path, monkeypatch, lang_code: str, transcript: str
) -> None:
    """Verify all 4 code-mixed language pairs preserve review_required=True and redact logs/audits."""
    settings = _voice_settings(tmp_path)
    fake_m4 = VoiceConsentFakeM4()
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(fake_m4))
    wav = _make_wav_bytes(1.5)

    class FakeCodemixResp:
        status_code = 200
        headers: Dict[str, str] = {}

        def json(self) -> dict:
            return {
                "request_id": f"sarvam-{lang_code}",
                "transcript": transcript,
                "language_code": lang_code,
                "language_probability": 0.92,
            }

    original_post = httpx.Client.post
    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, *a, **kw: FakeCodemixResp()
        if "api.sarvam.ai/speech-to-text" in str(url)
        else original_post(self, url, *a, **kw),
    )

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        resp = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", wav, "audio/wav")},
            data={"client_id": "C001", "language_code": lang_code},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["transcript"] == transcript
        assert body["detected_language"] == lang_code
        assert body["mode"] == "codemix"
        assert body["review_required"] is True
        assert transcript not in json.dumps(fake_m4.audit_calls)


@pytest.mark.parametrize(
    ("sarvam_status", "expected_http", "expected_code"),
    [
        (401, 502, "provider_auth_error"),
        (403, 502, "provider_auth_error"),
        (429, 503, "provider_rate_limited"),
        (500, 503, "provider_unavailable"),
        (503, 503, "provider_unavailable"),
    ],
)
def test_sarvam_provider_error_mapping_and_no_retries(
    tmp_path: Path,
    monkeypatch,
    sarvam_status: int,
    expected_http: int,
    expected_code: str,
) -> None:
    settings = _voice_settings(tmp_path)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))
    calls = {"count": 0}
    original_post = httpx.Client.post

    class ErrResp:
        status_code = sarvam_status
        headers = {"Retry-After": "15"} if sarvam_status == 429 else {}

        def json(self) -> dict:
            return {"error": {"message": "upstream err", "code": "err"}}

    def fake_post(self, url, *args, **kwargs):
        if "api.sarvam.ai" not in str(url):
            return original_post(self, url, *args, **kwargs)
        calls["count"] += 1
        return ErrResp()

    monkeypatch.setattr(httpx.Client, "post", fake_post)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        resp = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", _make_wav_bytes(1.0), "audio/wav")},
            data={"client_id": "C001"},
        )
        assert resp.status_code == expected_http
        assert resp.json()["code"] == expected_code
        if sarvam_status == 429:
            assert resp.headers.get("retry-after") == "15"
        # Must NEVER automatically retry paid transcription requests
        assert calls["count"] == 1


def test_sarvam_timeout_returns_504_and_no_retries(tmp_path: Path, monkeypatch) -> None:
    settings = _voice_settings(tmp_path)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))
    calls = {"count": 0}
    original_post = httpx.Client.post

    def timeout_post(self, url, *args, **kwargs):
        if "api.sarvam.ai" not in str(url):
            return original_post(self, url, *args, **kwargs)
        calls["count"] += 1
        raise httpx.ReadTimeout("Simulated Sarvam timeout")

    monkeypatch.setattr(httpx.Client, "post", timeout_post)

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        resp = client.post(
            "/api/voice/transcribe",
            headers=headers,
            files={"file": ("clip.wav", _make_wav_bytes(1.0), "audio/wav")},
            data={"client_id": "C001"},
        )
        assert resp.status_code == 504
        assert resp.json()["code"] == "provider_timeout"
        assert calls["count"] == 1


def test_voice_rate_limit_concurrency_cleanup_and_log_redaction(tmp_path: Path, monkeypatch) -> None:
    settings = _voice_settings(tmp_path, rate_limit_voice_max=2, max_concurrency=1)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))
    original_post = httpx.Client.post

    class OkResp:
        status_code = 200
        headers: Dict[str, str] = {}

        def json(self) -> dict:
            return {"request_id": "r1", "transcript": "Ravi Kumar SIP", "language_code": "en-IN", "language_probability": 0.99}

    monkeypatch.setattr(
        httpx.Client,
        "post",
        lambda self, url, *a, **kw: OkResp() if "api.sarvam.ai" in str(url) else original_post(self, url, *a, **kw),
    )

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")
        wav = _make_wav_bytes(1.0)

        assert client.post("/api/voice/transcribe", headers=headers, files={"file": ("1.wav", wav, "audio/wav")}, data={"client_id": "C001"}).status_code == 200
        assert client.post("/api/voice/transcribe", headers=headers, files={"file": ("2.wav", wav, "audio/wav")}, data={"client_id": "C001"}).status_code == 200
        limited = client.post("/api/voice/transcribe", headers=headers, files={"file": ("3.wav", wav, "audio/wav")}, data={"client_id": "C001"})
        assert limited.status_code == 429
        assert limited.json()["code"] == "rate_limit_exceeded"

    # Verify BoundedAudioUpload zeros and closes BytesIO buffer cleanly
    buf = io.BytesIO(b"SENSITIVE_AUDIO_PAYLOAD")
    upload = BoundedAudioUpload(audio_buffer=buf, filename="a.wav", declared_content_type="audio/wav", fields={})
    upload.close()
    assert buf.closed is True

    # Verify Sarvam header/key redaction in logs
    redacted = redact_sensitive_text("api-subscription-key=super-secret-sarvam-key sarvam_api_key=abc123")
    assert "super-secret-sarvam-key" not in redacted
    assert "abc123" not in redacted


def test_voice_concurrency_exhaustion_and_existing_ask_unchanged(tmp_path: Path) -> None:
    settings = _voice_settings(tmp_path, max_concurrency=1)
    app = create_app(settings=settings, db_repo=M4RepositoryAdapter(VoiceConsentFakeM4()))

    with TestClient(app) as client:
        headers = auth_headers(client, "ag1", "ag1-test-password")

        # Hold the bounded semaphore to simulate an active concurrent Sarvam request
        assert app.state.sarvam_client._semaphore.acquire(blocking=False) is True
        try:
            busy = client.post(
                "/api/voice/transcribe",
                headers=headers,
                files={"file": ("clip.wav", _make_wav_bytes(1.0), "audio/wav")},
                data={"client_id": "C001"},
            )
            assert busy.status_code == 503
            assert busy.json()["code"] == "provider_concurrency_limit"
        finally:
            app.state.sarvam_client._semaphore.release()

        # Verify existing /api/ask contract remains completely unchanged
        ask_resp = client.post(
            "/api/ask",
            headers=headers,
            json={"text": "Ravi Kumar Medchal SIP", "language": "en"},
        )
        assert ask_resp.status_code == 200
        assert ask_resp.json()["decision"] == "answer"
        assert "₹5,000" in ask_resp.json()["reply"]

