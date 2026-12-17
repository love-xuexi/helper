import json

import httpx
import pytest

from app.config import config
from app.services.kb_api_client import KbApiError, QianwenKbApiClient


@pytest.mark.asyncio
async def test_retrieve_maps_qianwen_response_and_request(monkeypatch):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"code": "Success", "success": True, "data": {"nodes": [
            {"score": 0.85, "text": "正文", "metadata": {"_id": "c1", "doc_id": "d1", "doc_name": "手册"}}
        ]}})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(config, "qianwen_kb_api_key", "test-key")
    monkeypatch.setattr(config, "kb_top_k", 5)
    result = await QianwenKbApiClient().retrieve("查询", kb_ids=["kb1"])
    assert json.loads(requests[0].content) == {"index_id": "kb1", "query": "查询", "top_k": 5}
    assert requests[0].url.path == "/api/v1/indices/rag/index/retrieve"
    assert requests[0].headers["Authorization"] == "Bearer test-key"
    assert (result.chunks[0].content, result.chunks[0].chunk_id, result.chunks[0].document_name) == ("正文", "c1", "手册")
    assert result.chunks[0].similarity == 0.85


@pytest.mark.asyncio
async def test_missing_index_and_unsupported_upload_fail_explicitly(monkeypatch):
    monkeypatch.setattr(config, "kb_default_kb_ids", "")
    client = QianwenKbApiClient()
    with pytest.raises(KbApiError, match="KB_DEFAULT_KB_IDS"):
        await client.retrieve("查询")
    with pytest.raises(KbApiError, match="上传尚未迁移"):
        await client.upload_document(kb_id="kb", file_content=b"", filename="test.txt")


def test_qianwen_business_errors_are_not_silenced():
    request = httpx.Request("POST", "https://example.com")
    response = httpx.Response(200, request=request, json={"code": "Index.Invalid", "success": False, "request_id": "req1"})
    with pytest.raises(KbApiError, match="Index.Invalid"):
        QianwenKbApiClient()._handle_response(response, "检索")

@pytest.mark.asyncio
async def test_list_paginates_and_maps_documents(monkeypatch):
    def handler(request):
        page = int(request.url.params["page_number"])
        row = {"doc_id": f"d{page}", "doc_name": f"file{page}"}
        return httpx.Response(200, json={"code": "Success", "data": {"total_count": 2, "rows": [row]}})
    real_client = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setattr(config, "qianwen_kb_api_key", "test-key")
    documents = await QianwenKbApiClient().list_documents("kb")
    assert [(item.id, item.name, item.kb_id) for item in documents] == [("d1", "file1", "kb"), ("d2", "file2", "kb")]
