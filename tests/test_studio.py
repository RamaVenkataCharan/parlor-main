from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from parlor import server


@pytest.mark.parametrize("available", [True, False])
def test_atlas_status_reports_engine_availability_without_session(monkeypatch, available):
    monkeypatch.setattr(server.llama, "is_healthy", lambda timeout: available)
    monkeypatch.setattr(server.llama, "model_label", lambda: "Test engine")
    monkeypatch.setattr(server.reasoner, "strict_local_locked", lambda: True)
    monkeypatch.setattr(server.reasoner, "enabled", lambda: False)
    component = object() if available else None
    service = SimpleNamespace(facial_extractor=SimpleNamespace(face_mesh=component))
    monkeypatch.setattr(server, "wellness_service", service if available else None)
    monkeypatch.setattr(server, "tts_backend", component)
    client = TestClient(server.app)
    assert client.get("/api/studio/status").json() == {
        "model_ready": available,
        "model_label": "Test engine",
        "engine_profile": server.llama.PROFILE,
        "context_tokens": server.llama.CTX,
        "face_ready": available,
        "speech_ready": available,
        "strict_local": True,
        "research_configured": False,
    }
    assert 'id="atlasCanvas"' in client.get("/studio").text
    assert 'id="landmarkOverlay"' in client.get("/").text


def test_reference_geometry_revalidates_from_browser_cache():
    client = TestClient(server.app)
    response = client.get("/static/face-reference.json")
    model = response.json()
    assert len(model["v"]) == 468
    assert all(len(face) == 3 and all(0 <= i < 468 for i in face) for face in model["f"])
    assert "no-cache" in response.headers["cache-control"]
    cached = client.get("/static/face-reference.json", headers={"If-None-Match": response.headers["etag"]})
    assert cached.status_code == 304


@pytest.mark.parametrize(("payload", "expected"), [(b'{"build_number":44}', "b44"), (b"invalid", "online")])
def test_model_metadata_is_optional_and_connection_closed(monkeypatch, payload, expected):
    requests = []
    connection = SimpleNamespace(
        request=lambda method, path: requests.append((method, path)),
        getresponse=lambda: SimpleNamespace(status=200, read=lambda: payload),
        close=lambda: requests.append("closed"),
    )
    monkeypatch.setattr(server.llama, "_connect", lambda timeout: connection)
    assert server._model_build() == expected
    assert requests == [("GET", "/props"), "closed"]
