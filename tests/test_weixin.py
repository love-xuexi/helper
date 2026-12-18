import json
import httpx
import pytest
from app import weixin as wx


def test_routes():
    calls = []

    def mock(req):
        calls.append(json.loads(req.content))
        if req.url.path == "/api/chat":
            return httpx.Response(
                200, json={"data": {"answer": "yes", "citations": [{"document": "paper.md"}]}}
            )
        assert req.url.path == "/api/aiops"
        return httpx.Response(200, text='data: {"type":"complete","response":"done"}\n\n')

    state = dict(session="test", mode="rag")
    with httpx.Client(transport=httpx.MockTransport(mock), base_url="http://localhost") as api:
        assert "paper.md" in wx.answer(api, state, "hello")
        assert calls[-1]["kb_ids"] == ["paper", "aiops"]
        assert wx.answer(api, state, "/agent test") == "done"
        assert calls[-1]["multi_agent"] and state["mode"] == "rag"
        wx.answer(api, state, "/agent")
        assert wx.answer(api, state, "test") == "done"
        wx.answer(api, state, "/rag")
        wx.answer(api, state, "/new")
        assert state["mode"] == "rag" and state["session"] != "test"


def test_owner_and_duplicates(monkeypatch):
    state = {"owner": "self", "seen": []}
    sent = []
    monkeypatch.setattr(wx, "save", lambda _: None)
    monkeypatch.setattr(wx, "call", lambda *a, **kw: sent.append(kw["msg"]))
    msg = dict(
        message_type=1,
        from_user_id="self",
        message_id=1,
        context_token="ctx",
        item_list=[dict(type=1, text_item=dict(text="/help"))],
    )
    for change in [
        dict(from_user_id="stranger"),
        dict(group_id="group"),
        dict(message_type=2),
        dict(context_token=""),
    ]:
        wx.handle(None, None, state, {**msg, **change})
    assert not sent
    for _ in range(2):
        wx.handle(None, None, state, msg)
    assert len(sent) == 1 and sent[0]["to_user_id"] == "self"


def test_reject_invalid_redirect():
    for url in [
        "http://ilinkai.weixin.qq.com",
        "https://example.com",
        "https://weixin.qq.com.invalid",
    ]:
        with pytest.raises(ValueError):
            wx.trusted(url)


def test_windows_storage(tmp_path, monkeypatch):
    pytest.importorskip("win32crypt")
    f = tmp_path / "session.bin"
    monkeypatch.setattr(wx, "STORE", f)
    wx.save({"token": "private-test-value"})
    assert b"private-test-value" not in f.read_bytes()
    assert wx.load()["token"] == "private-test-value"
