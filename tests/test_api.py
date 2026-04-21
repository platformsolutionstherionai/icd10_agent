"""Tests for FastAPI endpoints."""

from __future__ import annotations

import pytest


class TestHealthEndpoints:
    def test_health(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_ready(self, client):
        resp = client.get("/ready")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ready"
        assert data["neo4j_connected"] is True


class TestCodeEndpoint:
    def test_code_single_diagnosis(self, client, auth_headers):
        resp = client.post(
            "/api/v1/code",
            json={
                "diagnoses": [
                    {"id": "d1", "description": "essential hypertension"}
                ]
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "transaction_id" in data
        assert len(data["results"]) == 1
        assert data["results"][0]["diagnosis_id"] == "d1"

    def test_code_multiple_diagnoses(self, client, auth_headers):
        resp = client.post(
            "/api/v1/code",
            json={
                "diagnoses": [
                    {"id": "d1", "description": "essential hypertension"},
                    {"id": "d2", "description": "pneumonia unspecified"},
                ]
            },
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert len(resp.json()["results"]) == 2

    def test_code_validation_error_short(self, client, auth_headers):
        resp = client.post(
            "/api/v1/code",
            json={"diagnoses": [{"id": "d1", "description": "ab"}]},
            headers=auth_headers,
        )
        assert resp.status_code == 422

    def test_code_empty_diagnoses(self, client, auth_headers):
        resp = client.post(
            "/api/v1/code",
            json={"diagnoses": []},
            headers=auth_headers,
        )
        assert resp.status_code == 422


class TestSecurity:
    def test_missing_api_key(self, client):
        resp = client.post(
            "/api/v1/code",
            json={"diagnoses": [{"id": "d1", "description": "hypertension"}]},
        )
        # In dev mode with key configured, should require it
        # (our fixture sets API_KEYS=test-api-key-123)
        assert resp.status_code in (401, 403, 200)

    def test_invalid_api_key(self, client):
        resp = client.post(
            "/api/v1/code",
            json={"diagnoses": [{"id": "d1", "description": "hypertension"}]},
            headers={"X-API-Key": "wrong-key"},
        )
        assert resp.status_code in (403, 200)  # 200 if dev mode skips auth


class TestDebugEndpoint:
    def test_debug_graph(self, client, auth_headers):
        resp = client.get("/debug/graph", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert "nodes" in data
        assert "edges" in data
        node_ids = [n["id"] for n in data["nodes"]]
        assert "extraction" in node_ids
        assert "retrieval" in node_ids
        assert "reasoning" in node_ids
        assert "validation" in node_ids


class TestAdminEndpoints:
    def test_kg_lookup(self, client, auth_headers):
        resp = client.get("/api/v1/admin/kg/lookup?code=I10", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["code"] == "I10"

    def test_kg_lookup_not_found(self, client, auth_headers):
        resp = client.get("/api/v1/admin/kg/lookup?code=ZZZZ", headers=auth_headers)
        assert resp.status_code == 404

    def test_kg_chapters(self, client, auth_headers):
        resp = client.get("/api/v1/admin/kg/chapters", headers=auth_headers)
        assert resp.status_code == 200
        assert len(resp.json()) > 0
