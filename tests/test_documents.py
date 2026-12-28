from __future__ import annotations

import io
import json

from httpx import AsyncClient

from tests.conftest import SAMPLE_TEXT, wait_for_job


async def test_text_document_ingest(client: AsyncClient, knowledge_base: dict) -> None:
    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={
            "title": "sample",
            "text": SAMPLE_TEXT,
            "metadata": {"origin": "unit-test"},
        },
    )
    assert response.status_code == 202
    body = response.json()
    assert body["document"]["status"] == "pending"
    assert body["document"]["filename"] == "sample.txt"
    assert body["document"]["metadata"] == {"origin": "unit-test"}

    job = await wait_for_job(client, body["job"]["id"])
    assert job["status"] == "succeeded"
    assert job["progress"] == 1.0

    document_id = body["document"]["id"]
    response = await client.get(f"/api/v1/documents/{document_id}")
    assert response.status_code == 200
    document = response.json()
    assert document["status"] == "ready"
    assert document["chunk_count"] >= 1
    assert document["entity_count"] >= 1
    assert document["error"] is None

    response = await client.get(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        params={"status": "ready"},
    )
    assert response.status_code == 200
    assert response.json()["total"] == 1


async def test_file_upload_dedupe_and_unsupported(
    client: AsyncClient,
    knowledge_base: dict,
) -> None:
    files = {"file": ("notes.txt", SAMPLE_TEXT.encode(), "text/plain")}
    data = {"metadata": json.dumps({"source": "upload"})}
    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        files=files,
        data=data,
    )
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["document"]["metadata"] == {"source": "upload"}
    job = await wait_for_job(client, body["job"]["id"])
    assert job["status"] == "succeeded"

    duplicate = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        files={"file": ("copy.txt", SAMPLE_TEXT.encode(), "text/plain")},
    )
    assert duplicate.status_code == 409
    error = duplicate.json()["error"]
    assert error["code"] == "duplicate_document"
    assert error["details"]["document_id"] == body["document"]["id"]

    unsupported = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    )
    assert unsupported.status_code == 415
    assert unsupported.json()["error"]["code"] == "unsupported_extension"

    invalid_metadata = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={"title": "x", "text": "some text", "metadata": []},
    )
    assert invalid_metadata.status_code == 422


async def test_delete_document_cleans_index(
    client: AsyncClient,
    knowledge_base: dict,
) -> None:
    response = await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents")
    assert response.status_code == 200

    upload = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={"title": "cleanup", "text": SAMPLE_TEXT},
    )
    document = upload.json()["document"]
    await wait_for_job(client, upload.json()["job"]["id"])

    stats_before = await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/stats")
    assert stats_before.json()["chunks"] > 0

    response = await client.delete(f"/api/v1/documents/{document['id']}")
    assert response.status_code == 204

    stats_after = await client.get(f"/api/v1/knowledge-bases/{knowledge_base['id']}/stats")
    assert stats_after.json()["entities"] == 0
    assert stats_after.json()["relations"] == 0

    response = await client.get(f"/api/v1/documents/{document['id']}")
    assert response.status_code == 404


async def test_reprocess_document(client: AsyncClient, knowledge_base: dict) -> None:
    upload = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={"title": "reprocess", "text": SAMPLE_TEXT},
    )
    document = upload.json()["document"]
    first_job = await wait_for_job(client, upload.json()["job"]["id"])
    assert first_job["status"] == "succeeded"

    response = await client.post(f"/api/v1/documents/{document['id']}/reprocess")
    assert response.status_code == 202
    job = await wait_for_job(client, response.json()["id"])
    assert job["status"] == "succeeded"

    response = await client.get(f"/api/v1/documents/{document['id']}")
    assert response.json()["status"] == "ready"


async def test_document_preview_and_download(client: AsyncClient, knowledge_base: dict) -> None:
    upload = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents/text",
        json={"title": "preview.txt", "text": SAMPLE_TEXT},
    )
    document = upload.json()["document"]
    await wait_for_job(client, upload.json()["job"]["id"])

    response = await client.get(f"/api/v1/documents/{document['id']}/preview")
    assert response.status_code == 200
    preview = response.json()
    assert preview["kind"] == "text"
    assert "张伟" in preview["text"]
    assert preview["truncated"] is False
    assert preview["download_url"].endswith(f"/documents/{document['id']}/download")

    response = await client.get(f"/api/v1/documents/{document['id']}/file")
    assert response.status_code == 200
    assert "张伟" in response.content.decode("utf-8")
    assert "inline" in response.headers["content-disposition"]

    response = await client.get(f"/api/v1/documents/{document['id']}/download")
    assert response.status_code == 200
    assert "张伟" in response.content.decode("utf-8")
    assert "attachment" in response.headers["content-disposition"]


async def test_docx_preview(client: AsyncClient, knowledge_base: dict) -> None:
    import docx

    buffer = io.BytesIO()
    document = docx.Document()
    document.add_paragraph("DOCX 预览测试内容：知识图谱与对象存储。")
    document.save(buffer)

    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        files={
            "file": (
                "preview.docx",
                buffer.getvalue(),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
    )
    assert response.status_code == 202, response.text
    body = response.json()
    job = await wait_for_job(client, body["job"]["id"])
    assert job["status"] == "succeeded", job

    response = await client.get(f"/api/v1/documents/{body['document']['id']}/preview")
    assert response.status_code == 200
    preview = response.json()
    assert preview["kind"] == "text"
    assert "DOCX 预览测试内容" in preview["text"]

    response = await client.get(f"/api/v1/documents/{body['document']['id']}/download")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )


async def test_ingest_failure_is_reported(client: AsyncClient, knowledge_base: dict) -> None:
    from pypdf import PdfWriter

    buffer = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.write(buffer)

    response = await client.post(
        f"/api/v1/knowledge-bases/{knowledge_base['id']}/documents",
        files={"file": ("blank.pdf", buffer.getvalue(), "application/pdf")},
    )
    assert response.status_code == 202
    body = response.json()

    job = await wait_for_job(client, body["job"]["id"])
    assert job["status"] == "failed"
    assert "未能从文档中提取到文本" in job["error"]

    document = await client.get(f"/api/v1/documents/{body['document']['id']}")
    assert document.json()["status"] == "failed"
    assert "未能从文档中提取到文本" in document.json()["error"]

    response = await client.get(f"/api/v1/documents/{body['document']['id']}/preview")
    assert response.status_code == 200
    assert response.json()["kind"] == "pdf"

    response = await client.get(f"/api/v1/documents/{body['document']['id']}/file")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/pdf")
