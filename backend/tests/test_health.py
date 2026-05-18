import pytest


@pytest.mark.asyncio
async def test_health_returns_service_metadata(client):
    response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "ai-article-creator-api",
        "version": "0.1.0",
    }
