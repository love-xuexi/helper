from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import weixin as wx
from app.api.wx_admin import router
from app.wx_callback import UsageCallback, UsageContext
from app.wx_usage import reserve


def test_management(tmp_path, monkeypatch):
    monkeypatch.setattr(wx, "HOME", tmp_path)
    monkeypatch.setattr(wx, "STORE", tmp_path / "session.bin")
    wx.STORE.touch()
    wx.profile("alice").touch()
    app = FastAPI()
    app.include_router(router)
    app.add_middleware(UsageContext)

    @app.get("/model")
    async def model():
        message = SimpleNamespace(
            usage_metadata={"input_tokens": 500, "output_tokens": 100, "total_tokens": 600}
        )
        UsageCallback().on_llm_end(
            SimpleNamespace(generations=[[SimpleNamespace(message=message)]])
        )
        return {}

    client = TestClient(app, base_url="http://localhost:9983", client=("127.0.0.1", 1234))

    def post(action, **kw):
        return client.post("/api/admin/weixin", json=dict(action=action, **kw))

    assert post("list").status_code == 403
    client.headers.update({"origin": "http://localhost:9983", "x-wx-admin": "1"})
    assert len(post("list").json()["users"]) == 2
    assert post("stop", account="@owner").status_code == 400
    assert not post("stop", account="alice").json()["users"][1]["enabled"]
    started = []
    monkeypatch.setattr(wx, "launch", started.append)
    assert post("start", account="alice").json()["users"][1]["enabled"]
    assert started == ["alice"]
    assert post("prices", incoming=10, outgoing=20).is_success
    assert post("limits", account="alice", budget=0.007).is_success
    key = reserve("alice")
    client.get("/model", headers={"x-wx-request": key})
    client.get("/model")
    row = post("list").json()["users"][1]
    assert row["tokens"] == 600 and row["daily"] == pytest.approx(0.007)
    assert reserve("alice") is None
    assert post("limits", account="@owner", requests=1).is_success
    assert reserve("@owner")
    assert reserve("@owner") is None
