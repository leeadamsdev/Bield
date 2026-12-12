# SPDX-License-Identifier: AGPL-3.0-only

from fastapi.testclient import TestClient

from bield.app import create_app


def test_liveness_is_independent_of_readiness() -> None:
    client = TestClient(create_app())
    live = client.get("/health/live")
    assert live.status_code == 200
    assert live.json() == {"status": "alive"}
    assert live.headers["cache-control"] == "no-store"

    ready = client.get("/health/ready")
    assert ready.status_code == 503
    assert ready.json() == {"status": "not_ready"}
    assert ready.headers["cache-control"] == "no-store"


def test_readiness_follows_each_instances_lifespan() -> None:
    first = create_app()
    second = create_app()
    with TestClient(first) as serving:
        response = serving.get("/health/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready"}
        assert response.headers["cache-control"] == "no-store"

        assert TestClient(second).get("/health/ready").status_code == 503
        with TestClient(second) as other:
            assert other.get("/health/ready").status_code == 200
        assert TestClient(second).get("/health/ready").status_code == 503
        assert serving.get("/health/ready").status_code == 200


def test_only_operational_endpoints_are_public() -> None:
    with TestClient(create_app()) as client:
        for path in ("/", "/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
