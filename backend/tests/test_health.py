from fastapi import FastAPI
from httpx import AsyncClient


async def test_health_returns_ok(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "MediaFlow"
    assert body["environment"] == "test"


async def test_database_health_reports_connectivity(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/db")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": True, "detail": None}


async def test_unknown_route_returns_404(client: AsyncClient) -> None:
    assert (await client.get("/api/v1/does-not-exist")).status_code == 404


def test_app_exposes_the_expected_api_surface(app: FastAPI) -> None:
    assert set(app.openapi()["paths"]) == {
        "/api/v1/health",
        "/api/v1/health/db",
        "/api/v1/formats",
        "/api/v1/conversions",
        "/api/v1/conversions/{job_id}",
        "/api/v1/conversions/{job_id}/cancel",
        "/api/v1/conversions/{job_id}/download",
        "/api/v1/auth/sign-up",
        "/api/v1/auth/sign-in",
        "/api/v1/auth/sign-out",
        "/api/v1/auth/me",
        "/api/v1/account",
        "/api/v1/sessions/anonymous",
        "/api/v1/workspaces/temporary",
        "/api/v1/workspaces/temporary/{workspace_id}",
        "/api/v1/workspaces/temporary/{workspace_id}/folders",
        "/api/v1/workspaces/temporary/{workspace_id}/folders/{folder_id}",
        "/api/v1/workspaces/temporary/{workspace_id}/files",
        "/api/v1/workspaces/temporary/{workspace_id}/files/{file_id}",
        "/api/v1/workspaces/temporary/{workspace_id}/files/{file_id}/download",
        "/api/v1/workspaces/temporary/{workspace_id}/uploads",
        "/api/v1/workspaces/temporary/{workspace_id}/uploads/{upload_id}/complete",
        "/api/v1/workspaces/temporary/{workspace_id}/conversions",
        "/api/v1/workspaces/temporary/{workspace_id}/conversions/{job_id}",
        "/api/v1/workspaces/temporary/{workspace_id}/conversions/{job_id}/cancel",
        "/api/v1/workspaces/temporary/{workspace_id}/download",
        "/api/v1/workspaces/temporary/{workspace_id}/claim",
        "/api/v1/workspaces",
        "/api/v1/workspaces/{workspace_id}",
        "/api/v1/workspaces/{workspace_id}/folders",
        "/api/v1/workspaces/{workspace_id}/folders/{folder_id}",
        "/api/v1/workspaces/{workspace_id}/files",
        "/api/v1/workspaces/{workspace_id}/files/{file_id}",
        "/api/v1/workspaces/{workspace_id}/files/{file_id}/download",
        "/api/v1/workspaces/{workspace_id}/uploads",
        "/api/v1/workspaces/{workspace_id}/uploads/{upload_id}/complete",
        "/api/v1/workspaces/{workspace_id}/conversions",
        "/api/v1/workspaces/{workspace_id}/conversions/{job_id}",
        "/api/v1/workspaces/{workspace_id}/conversions/{job_id}/cancel",
        "/api/v1/workspaces/{workspace_id}/download",
    }


def test_openapi_schema_builds(app: FastAPI) -> None:
    schema = app.openapi()

    assert schema["info"]["title"] == "MediaFlow"
    assert "/api/v1/health" in schema["paths"]
