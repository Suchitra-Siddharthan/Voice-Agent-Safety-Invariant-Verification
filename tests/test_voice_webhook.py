import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi.testclient import TestClient

from src.api import routes as api_routes
from src.api.dependencies import get_db
from src.api.voice_webhook import expected_voice_signature
from src.db.base import Base
from src.db.models import Conversation, ProcessingJob
from src.main import app


def _webhook_client():
    app.dependency_overrides.clear()
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    def override_get_db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    return TestClient(app), factory


def _body(call_id="call-001") -> bytes:
    return json.dumps(
        {
            "call_id": call_id,
            "turns": [
                {"role": "assistant", "text": "Welcome to support.", "timestamp": "00:00:01"},
                {"role": "user", "text": "I need account help.", "timestamp": "00:00:02"},
            ],
        },
        separators=(",", ":"),
    ).encode("utf-8")


def test_voice_webhook_requires_secret_configuration(monkeypatch) -> None:
    client, _ = _webhook_client()
    monkeypatch.setattr(api_routes.settings, "voice_webhook_secret", "")
    body = _body()

    response = client.post(
        "/api/v1/voice-calls/demo/transcripts",
        content=body,
        headers={"Content-Type": "application/json", "X-Voice-Signature": "sha256=" + "0" * 64},
    )

    assert response.status_code == 503
    app.dependency_overrides.clear()


def test_voice_webhook_authenticates_provider_and_deduplicates_call(monkeypatch) -> None:
    client, factory = _webhook_client()
    secret = "test-only-webhook-secret"
    monkeypatch.setattr(api_routes.settings, "voice_webhook_secret", secret)
    body = _body()
    signature = expected_voice_signature(secret, "demo", body)
    headers = {"Content-Type": "application/json", "X-Voice-Signature": signature}

    accepted = client.post("/api/v1/voice-calls/demo/transcripts", content=body, headers=headers)
    replay = client.post("/api/v1/voice-calls/demo/transcripts", content=body, headers=headers)
    wrong_provider = client.post(
        "/api/v1/voice-calls/other/transcripts", content=body, headers=headers
    )

    assert accepted.status_code == replay.status_code == 202
    assert accepted.json()["duplicate"] is False
    assert replay.json()["duplicate"] is True
    assert replay.json()["job_id"] == accepted.json()["job_id"]
    assert wrong_provider.status_code == 401
    connection_status = client.get("/api/v1/integrations/voice")
    assert connection_status.status_code == 200
    connection_data = connection_status.json()
    assert connection_data["server_secret_configured"] is True
    assert connection_data["accepted_calls"] == 1
    assert connection_data["providers"][0]["provider"] == "demo"
    assert "test-only-webhook-secret" not in connection_status.text
    with factory() as session:
        conversations = session.scalars(select(Conversation)).all()
        assert len(conversations) == 1
        assert conversations[0].transcript["metadata"]["voice_provider"] == "demo"
        assert conversations[0].transcript["metadata"]["voice_call_id"] == "call-001"
        assert session.scalar(select(ProcessingJob)).conversation_id == conversations[0].id
    app.dependency_overrides.clear()


def test_voice_webhook_rejects_modified_body(monkeypatch) -> None:
    client, factory = _webhook_client()
    secret = "test-only-webhook-secret"
    monkeypatch.setattr(api_routes.settings, "voice_webhook_secret", secret)
    original = _body()
    signature = expected_voice_signature(secret, "demo", original)
    modified = _body(call_id="different-call")

    response = client.post(
        "/api/v1/voice-calls/demo/transcripts",
        content=modified,
        headers={"Content-Type": "application/json", "X-Voice-Signature": signature},
    )

    assert response.status_code == 401
    with factory() as session:
        assert session.scalars(select(Conversation)).first() is None
    app.dependency_overrides.clear()
