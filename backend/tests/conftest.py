"""Pytest fixtures providing isolated temporary SQLite databases and TestClient."""

from __future__ import annotations

from pathlib import Path
from typing import Generator

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.integrations.m1_ai import TemporaryM1AIEngine
from app.integrations.m4_db import TemporaryM4SQLiteRepository
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    db_file = tmp_path / "fintrix_test.db"
    return Settings(
        app_name="FINTRIX Test API",
        app_env="test",
        app_debug=False,
        jwt_secret_key="test-secret-key-at-least-32-bytes-long-1234",
        jwt_algorithm="HS256",
        jwt_expire_minutes=60,
        allowed_origins=["http://localhost:5173"],
        database_path=str(db_file),
        gemini_api_key="",
        gemini_model="gemini-2.5-flash",
        gemini_timeout_seconds=2.0,
        demo_ag1_password="ag1-test-password",
        demo_ag2_password="ag2-test-password",
        demo_ag3_password="ag3-test-password",
    )


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    # Explicit M3 test doubles for legacy 3-client API contract tests;
    # real M4 integration is verified separately in test_m4_real_integration.py.
    app = create_app(
        settings=test_settings,
        db_repo=TemporaryM4SQLiteRepository(
            db_path=test_settings.database_path,
            settings=test_settings,
        ),
        ai_engine=TemporaryM1AIEngine(settings=test_settings),
    )
    with TestClient(app) as test_client:
        yield test_client


def auth_headers(test_client: TestClient, username: str, password: str) -> dict[str, str]:
    response = test_client.post(
        "/api/login",
        json={"username": username, "password": password},
    )
    assert response.status_code == 200, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}
