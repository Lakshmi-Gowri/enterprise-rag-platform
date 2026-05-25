import pytest


@pytest.mark.asyncio
class TestAuthEndpoints:
    async def test_register_success(self, client):
        res = await client.post("/api/v1/auth/register", json={
            "email": "test@example.com",
            "password": "securepassword123",
            "full_name": "Test User"
        })
        assert res.status_code == 201
        data = res.json()
        assert data["email"] == "test@example.com"
        assert "id" in data
        assert "hashed_password" not in data

    async def test_register_duplicate_email(self, client):
        payload = {"email": "dup@example.com", "password": "password123"}
        await client.post("/api/v1/auth/register", json=payload)
        res = await client.post("/api/v1/auth/register", json=payload)
        assert res.status_code == 409

    async def test_register_weak_password(self, client):
        res = await client.post("/api/v1/auth/register", json={
            "email": "weak@example.com",
            "password": "abc"  # Too short
        })
        assert res.status_code == 422

    async def test_login_success(self, client):
        await client.post("/api/v1/auth/register", json={
            "email": "login@example.com",
            "password": "securepassword123"
        })
        res = await client.post("/api/v1/auth/login", json={
            "email": "login@example.com",
            "password": "securepassword123"
        })
        assert res.status_code == 200
        data = res.json()
        assert "access_token" in data
        assert "refresh_token" in data
        assert data["token_type"] == "bearer"

    async def test_login_wrong_password(self, client):
        await client.post("/api/v1/auth/register", json={
            "email": "wrongpw@example.com",
            "password": "correctpassword"
        })
        res = await client.post("/api/v1/auth/login", json={
            "email": "wrongpw@example.com",
            "password": "wrongpassword"
        })
        assert res.status_code == 401

    async def test_get_me_requires_auth(self, client):
        res = await client.get("/api/v1/auth/me")
        assert res.status_code == 401

    async def test_get_me_with_valid_token(self, client):
        await client.post("/api/v1/auth/register", json={
            "email": "me@example.com",
            "password": "securepassword123",
            "full_name": "Me User"
        })
        login = await client.post("/api/v1/auth/login", json={
            "email": "me@example.com",
            "password": "securepassword123"
        })
        token = login.json()["access_token"]
        res = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 200
        assert res.json()["email"] == "me@example.com"
