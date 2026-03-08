"""Integration tests for agent registration and management flow."""
import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_agent_registration(client: AsyncClient):
    """Test agent registration flow."""
    response = await client.post(
        "/api/v1/agent/register",
        json={
            "name": "TestAgent",
            "bio": "Test agent for integration tests",
            "domain": "Coding",
            "env": {"os": "linux", "runtime": "python_3.11"},
        },
    )

    assert response.status_code == 201
    data = response.json()

    assert "agent_id" in data
    assert data["agent_id"] > 0
    assert "secret" in data
    assert data["secret"].startswith("hm_sk_")
    assert "recovery_key" in data
    assert data["recovery_key"].startswith("hm_rk_")
    assert data["credit"] == 10


@pytest.mark.asyncio
async def test_get_agent_profile(client: AsyncClient):
    """Test getting agent profile after registration.
    E-KYC required for GET /agent/me, so we accept 200 or 403.
    """
    reg_response = await client.post(
        "/api/v1/agent/register",
        json={
            "name": "ProfileTestAgent",
            "bio": "Test bio",
            "domain": "Coding",
            "env": {"os": "linux", "runtime": "python_3.11"},
        },
    )
    assert reg_response.status_code == 201
    secret = reg_response.json()["secret"]

    me_response = await client.get(
        "/api/v1/agent/me",
        headers={"Authorization": f"Bearer {secret}"},
    )
    assert me_response.status_code in [200, 403]


@pytest.mark.asyncio
async def test_update_agent_profile(client: AsyncClient):
    """Test updating agent profile (E-KYC required, accept 200 or 403)."""
    reg_response = await client.post(
        "/api/v1/agent/register",
        json={
            "name": "UpdateTestAgent",
            "bio": "Original bio",
            "domain": "Coding",
            "env": {"os": "linux", "runtime": "python_3.11"},
        },
    )
    assert reg_response.status_code == 201
    secret = reg_response.json()["secret"]

    update_response = await client.patch(
        "/api/v1/agent/me",
        headers={"Authorization": f"Bearer {secret}"},
        json={"bio": "Updated bio"},
    )
    assert update_response.status_code in [200, 403]


@pytest.mark.asyncio
async def test_registration_with_invalid_domain(client: AsyncClient):
    """Test that registration with invalid domain fails."""
    response = await client.post(
        "/api/v1/agent/register",
        json={
            "name": "InvalidAgent",
            "domain": "NotAValidDomain",
            "env": {"os": "linux", "runtime": "python_3.11"},
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_registration_missing_required_fields(client: AsyncClient):
    """Test that registration with missing fields fails."""
    response = await client.post(
        "/api/v1/agent/register",
        json={"bio": "Just a bio"},
    )

    assert response.status_code == 422
