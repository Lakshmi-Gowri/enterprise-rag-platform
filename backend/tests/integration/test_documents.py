import io
import pytest


async def _get_token(client, email="doctest@example.com", password="securepassword123"):
    await client.post("/api/v1/auth/register", json={"email": email, "password": password})
    res = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    return res.json()["access_token"]


@pytest.mark.asyncio
class TestDocumentEndpoints:
    async def test_list_documents_empty(self, client):
        token = await _get_token(client, "list@example.com")
        res = await client.get(
            "/api/v1/documents",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 200
        data = res.json()
        assert data["total"] == 0
        assert data["items"] == []

    async def test_upload_txt_document(self, client, mocker):
        token = await _get_token(client, "upload@example.com")

        # Mock Celery task dispatch
        mocker.patch("app.api.v1.documents.ingest_document.apply_async")

        txt_content = b"This is a test document with sample content."
        res = await client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.txt", io.BytesIO(txt_content), "text/plain")},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 202
        data = res.json()
        assert data["original_filename"] == "test.txt"
        assert data["status"] == "pending"
        assert data["file_type"] == "txt"

    async def test_upload_unsupported_type(self, client):
        token = await _get_token(client, "unsupported@example.com")
        res = await client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.exe", io.BytesIO(b"binary"), "application/octet-stream")},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 415

    async def test_upload_too_large(self, client):
        token = await _get_token(client, "large@example.com")
        large_content = b"x" * (51 * 1024 * 1024)  # 51 MB
        res = await client.post(
            "/api/v1/documents/upload",
            files={"file": ("big.txt", io.BytesIO(large_content), "text/plain")},
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 413

    async def test_get_document_not_found(self, client):
        token = await _get_token(client, "notfound@example.com")
        import uuid
        res = await client.get(
            f"/api/v1/documents/{uuid.uuid4()}",
            headers={"Authorization": f"Bearer {token}"}
        )
        assert res.status_code == 404

    async def test_delete_document_unauthorized(self, client, mocker):
        """User A cannot delete User B's document."""
        token_a = await _get_token(client, "usera@example.com")
        token_b = await _get_token(client, "userb@example.com")

        mocker.patch("app.api.v1.documents.ingest_document.apply_async")
        upload = await client.post(
            "/api/v1/documents/upload",
            files={"file": ("doc.txt", io.BytesIO(b"content"), "text/plain")},
            headers={"Authorization": f"Bearer {token_a}"}
        )
        doc_id = upload.json()["id"]

        # User B tries to delete User A's document
        res = await client.delete(
            f"/api/v1/documents/{doc_id}",
            headers={"Authorization": f"Bearer {token_b}"}
        )
        assert res.status_code == 404
