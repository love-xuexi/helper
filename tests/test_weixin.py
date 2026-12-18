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


def test_guest_authorization():
    steps = []

    def reply(req):
        steps.append(req.url.params["step"])
        if steps[-1] == "get_auth_url":
            data = dict(
                bot_spam_ticket="a" * 32,
                auth_url="https://liteapp.weixin.qq.com/auth",
                expire_time=wx.time.time() + 90,
            )
        else:
            assert req.url.params["bot_spam_ticket"] == "a" * 32
            data = dict(auth_status=1)
        return httpx.Response(200, json=dict(ret=0, data=data))

    shown = []
    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        assert wx.authorize(client, shown.append) == "a" * 32
    assert steps == ["get_auth_url", "query_auth_result"]
    assert shown == ["https://liteapp.weixin.qq.com/auth"]


def test_independent_users(tmp_path, monkeypatch):
    pytest.importorskip("win32crypt")
    monkeypatch.setattr(wx, "HOME", tmp_path)
    monkeypatch.setattr(wx, "STORE", tmp_path / "session.bin")
    wx.save(dict(owner="admin"))
    before = wx.STORE.read_bytes()
    for alias in ["alice", "bob"]:
        wx.register(alias, dict(owner=alias, session=alias, mode="rag", seen=[], cursor=alias))
    with pytest.raises(SystemExit):
        wx.register("duplicate", dict(owner="admin"))
    assert wx.accounts() == ["alice", "bob"]
    with pytest.raises(ValueError):
        wx.profile("../escape")
    messages = []
    monkeypatch.setattr(wx, "call", lambda *args, **kwargs: messages.append(kwargs["msg"]))
    for alias in wx.accounts():
        path = wx.profile(alias)
        state = wx.load(path)
        for sender in ["alice", "bob"]:
            msg = dict(
                message_type=1,
                from_user_id=sender,
                message_id=1,
                context_token="ctx",
                item_list=[
                    dict(type=1, text_item=dict(text="/agent" if sender == "alice" else "/help"))
                ],
            )
            wx.handle(None, None, state, msg, persist=lambda x, p=path: wx.save(x, p))
    assert [x["to_user_id"] for x in messages] == ["alice", "bob"]
    assert wx.load(wx.profile("alice"))["mode"] == "agent"
    assert wx.load(wx.profile("bob"))["mode"] == "rag"
    assert wx.STORE.read_bytes() == before
    wx.profile("alice").with_suffix(".disabled").touch()
    monkeypatch.setattr(wx.subprocess, "Popen", lambda *a, **kw: pytest.fail("disabled"))
    wx.launch("alice")
