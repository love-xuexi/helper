"""Local same-origin controls for the Windows bridge."""

import os
import subprocess
import sys
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app import weixin as wx
from app.wx_usage import ledger

router = APIRouter()


class Command(BaseModel):
    action: Literal["list", "invite", "stop", "start", "limits", "prices"]
    account: str = Field(default="", pattern=r"^(@owner|[a-z0-9_-]{1,24})?$")
    requests: int = Field(default=0, ge=0, le=1000000)
    budget: float = Field(default=0, ge=0, le=1000000)
    incoming: float = Field(default=0, ge=0, le=1000000)
    outgoing: float = Field(default=0, ge=0, le=1000000)


def running(lock):
    if os.name != "nt" or not lock.exists():
        return False
    try:
        with wx.exclusive(lock):
            return False
    except SystemExit:
        return True


@router.post("/api/admin/weixin")
def manage(request: Request, cmd: Command):
    host = request.headers.get("host")
    if (
        not request.client
        or request.client.host not in ("127.0.0.1", "::1")
        or host not in ("localhost:9983", "127.0.0.1:9983", "[::1]:9983")
        or request.headers.get("origin") != "http://" + host
        or request.headers.get("x-wx-admin") != "1"
    ):
        raise HTTPException(403, "请从本机 localhost:9983/admin 操作")
    a = cmd.account
    guests = wx.accounts()
    accounts = (["@owner"] if wx.STORE.exists() else []) + guests
    if cmd.action == "invite":
        if not wx.STORE.exists() or not a or a == "@owner" or a in guests:
            raise HTTPException(400, "请先绑定本人微信，并使用未占用的代号")
        if running(wx.HOME / "enroll.lock"):
            raise HTTPException(409, "已有扫码任务")
        if os.name != "nt":
            raise HTTPException(400, "需要 Windows 桌面")
        with (wx.HOME / "enroll.log").open("ab") as log:
            child = subprocess.Popen(
                [sys.executable, "-u", "-m", "app.weixin", "--manage"],
                cwd=wx.HOME.parents[1],
                stdin=subprocess.PIPE,
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW,
                env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
            child.stdin.write(f"1\n{a}\n".encode())
            child.stdin.close()
    if cmd.action in ("stop", "start"):
        if a not in guests:
            raise HTTPException(400, "请选择受邀用户")
        flag = wx.profile(a).with_suffix(".disabled")
        if cmd.action == "stop":
            flag.touch()
        else:
            flag.unlink(missing_ok=True)
            wx.launch(a)
    with ledger() as db:
        if cmd.action == "prices":
            if not cmd.incoming or not cmd.outgoing:
                raise HTTPException(400, "请填写两项正单价")
            db.execute("INSERT OR REPLACE INTO prices VALUES(1,?,?)", (cmd.incoming, cmd.outgoing))
        rates = db.execute("SELECT incoming,outgoing FROM prices").fetchone()
        if cmd.action == "limits":
            if a not in accounts or (cmd.budget and not rates):
                raise HTTPException(400, "请检查账号，设置费用上限前先保存单价")
            db.execute("INSERT OR REPLACE INTO limits VALUES(?,?,?)", (a, cmd.requests, cmd.budget))
        rows = []
        for name in accounts:
            owner = name == "@owner"
            path = wx.STORE if owner else wx.profile(name)
            limit = db.execute(
                "SELECT requests,budget FROM limits WHERE account=?", (name,)
            ).fetchone()
            stats = db.execute(
                """SELECT count(*) total, sum(stamp>=:day) today,
                sum(tokens) tokens, sum(cost) cost, sum(case when stamp>=:day then cost else 0 end) daily,
                sum(reports=0 OR missing>0) incomplete, sum(incoming=0) unpriced, max(stamp) last
                FROM calls WHERE account=:name""",
                {"day": date.today().isoformat(), "name": name},
            ).fetchone()
            rows.append(
                dict(
                    stats,
                    account=name,
                    enabled=owner or not path.with_suffix(".disabled").exists(),
                    running=running(wx.HOME / "lock" if owner else path.with_suffix(".lock")),
                    **(dict(limit) if limit else {"requests": 0, "budget": 0}),
                )
            )
        return {
            "users": rows,
            "prices": dict(rates) if rates else None,
            "enrolling": running(wx.HOME / "enroll.lock"),
        }
