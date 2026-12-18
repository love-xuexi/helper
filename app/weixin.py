"""Windows personal Weixin ClawBot text bridge, independent of the API process."""

import base64
import re
import subprocess
from contextlib import contextmanager
import json
import secrets
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

HOME = Path(__file__).resolve().parents[1] / "data" / "weixin"
STORE = HOME / "session.bin"
BASE = "https://ilinkai.weixin.qq.com"
HEADERS = {"iLink-App-Id": "bot", "iLink-App-ClientVersion": str(0x02040A)}
HELP = "/agent 问题  单次多 Agent\n/agent  切换多 Agent\n/rag  返回双库\n/new  新会话\n/help  帮助"


def trusted(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not (u.hostname or "").endswith((".weixin.qq.com", ".wechat.com"))
        or u.username
        or u.port not in (443, None)
    ):
        raise ValueError("unexpected iLink host")
    return url.rstrip("/")


def save(state, path=None):
    path = path or STORE
    import win32crypt

    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(
        win32crypt.CryptProtectData(
            json.dumps(state).encode(), "Helper Weixin", None, None, None, 1
        )
    )
    tmp.replace(path)


def load(path=None):
    path = path or STORE
    import win32crypt

    return json.loads(win32crypt.CryptUnprotectData(path.read_bytes(), None, None, None, 1)[1])


AUTH_URL = "https://weixin110.qq.com/security/acct/botrealnameverifycgi"


def draw_qr(canvas, content):
    import qrcode

    matrix = qrcode.QRCode(border=4)
    matrix.add_data(content)
    grid = matrix.get_matrix()
    scale = max(3, 420 // len(grid))
    canvas.config(width=len(grid) * scale, height=len(grid) * scale)
    canvas.delete("all")
    for y, row in enumerate(grid):
        for x, black in enumerate(row):
            if black:
                canvas.create_rectangle(
                    x * scale,
                    y * scale,
                    (x + 1) * scale,
                    (y + 1) * scale,
                    fill="black",
                    outline="",
                )


def authorize(client, display):
    def request(step, **fields):
        response = (
            client.get(AUTH_URL, params={"step": step, **fields}, timeout=12)
            .raise_for_status()
            .json()
        )
        if response.get("ret") or response.get("errcode"):
            raise ValueError("授权请求失败")
        return response.get("data", response)

    data = request("get_auth_url", plugin_version="3.0.0-beta-1")
    ticket = data["bot_spam_ticket"]
    url = data["auth_url"]
    if not re.fullmatch("[a-fA-F0-9]{32}", ticket):
        raise ValueError("授权响应无效")
    trusted(url)
    deadline = min(time.time() + 480, int(data["expire_time"]))
    display(url)
    while time.time() < deadline:
        status = int(request("query_auth_result", bot_spam_ticket=ticket)["auth_status"])
        if status == 1:
            return ticket
        if status != 0:
            sys.exit("实名授权未通过或已失效，请重新添加。")
        for _ in range(15):
            display(None)
            time.sleep(0.1)
    sys.exit("实名授权超时，请重新添加。")


def login(client, alias=None):
    import tkinter as tk
    from tkinter import simpledialog

    root = tk.Tk()
    root.title("Helper · 微信 ClawBot")
    root.attributes("-topmost", True)
    label = tk.Label(root, text="请用本人微信扫码，确认连接到 Helper。关闭窗口可取消。")
    label.pack(padx=16, pady=12)
    canvas = tk.Canvas(root, highlightthickness=0, bg="white")
    canvas.pack()
    root.protocol("WM_DELETE_WINDOW", lambda: sys.exit(0))
    base = BASE
    params = {}
    try:
        ticket = None
        if alias:

            def display(url):
                if url:
                    label.config(text=f"1/2 管理员本人扫码实名授权 · {alias}（此码不要转发）")
                    draw_qr(canvas, url)
                root.update()

            ticket = authorize(client, display)
        while True:
            if not params:
                base = BASE
                url = BASE + "/ilink/bot/get_bot_qrcode"
                if ticket:
                    label.config(text=f"2/2 仅请受邀人 {alias} 用自己的微信扫码绑定")
                    response = client.post(
                        url,
                        params={"bot_type": "3"},
                        json={"local_token_list": [], "bot_spam_ticket": ticket},
                    )
                else:
                    response = client.get(url, params={"bot_type": "3"})
                qr = response.raise_for_status().json()
                params = {"qrcode": qr["qrcode"]}
                draw_qr(canvas, qr["qrcode_img_content"])
            root.update()
            try:
                data = (
                    client.get(base + "/ilink/bot/get_qrcode_status", params=params, timeout=3)
                    .raise_for_status()
                    .json()
                )
            except httpx.ReadTimeout:
                continue
            status = data.get("status")
            if status == "confirmed":
                state = dict(
                    token=data["bot_token"],
                    owner=data["ilink_user_id"],
                    base=trusted(data.get("baseurl") or base),
                    session=secrets.token_hex(16),
                    mode="rag",
                    cursor="",
                    seen=[],
                )
                if not state["owner"] or not state["token"]:
                    raise ValueError("owner missing")
                return state
            if status == "scaned_but_redirect":
                base = trusted("https://" + data["redirect_host"])
            elif status == "scaned":
                label.config(text="请扫码者在微信中确认绑定")
            elif status == "need_verifycode":
                code = simpledialog.askstring(
                    "微信验证", "请输入微信显示的验证码", show="*", parent=root
                )
                if not code:
                    sys.exit(0)
                params["verify_code"] = code
            elif status in ("expired", "verify_code_blocked"):
                params = {}
                base = BASE
            elif status != "wait":
                print("微信返回未完成状态", status, flush=True)
                sys.exit(1)
            time.sleep(0.6)
    finally:
        root.destroy()


def call(client, state, method, **body):
    headers = {
        "AuthorizationType": "ilink_bot_token",
        "Authorization": "Bearer " + state["token"],
        "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode()).decode(),
    }
    data = (
        client.post(
            trusted(state["base"]) + "/ilink/bot/" + method,
            headers=headers,
            json={**body, "base_info": {"channel_version": "2.4.10", "bot_agent": "Helper"}},
        )
        .raise_for_status()
        .json()
    )
    if -14 in (data.get("ret"), data.get("errcode")):
        print("登录失效。本人用 start-weixin.bat --login，受邀账号用管理菜单 4。", flush=True)
        sys.exit(1)
    if data.get("ret") or data.get("errcode"):
        raise RuntimeError("iLink request failed")
    return data


def answer(api, state, text):
    if text == "/help":
        return HELP
    if text == "/new":
        state["session"] = secrets.token_hex(16)
        return "已开启新会话"
    if text in ("/rag", "/agent"):
        state["mode"] = text[1:]
        return "已切换到" + ("双库问答" if text == "/rag" else "多 Agent，可联网搜索")
    cmd, _, question = text.partition(" ")
    mode = state["mode"]
    if cmd in ("/agent", "/rag") and question.strip():
        mode, text = cmd[1:], question.strip()
    account = getattr(api, "wx_account", None)
    if account:
        from app.wx_usage import reserve
        key = reserve(account)
        if not key:
            return "今日使用额度已用完，请明天再试或联系管理员。"
        api.headers["X-WX-Request"] = key
    sid = "wx-" + state["session"] + "-" + mode
    if mode == "rag":
        result = (
            api.post("/api/chat", json={"Id": sid, "Question": text, "kb_ids": ["paper", "aiops"]})
            .raise_for_status()
            .json()["data"]
        )
        if not result.get("answer"):
            raise RuntimeError("empty answer")
        docs = list(dict.fromkeys(x["document"] for x in result.get("citations", [])))
        return result["answer"] + ("\n参考资料：" + "、".join(docs) if docs else "")
    with api.stream(
        "POST", "/api/aiops", json={"multi_agent": True, "session_id": sid, "task": text}
    ) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if line.startswith("data:"):
                event = json.loads(line[5:])
                if event.get("type") == "complete" and event.get("response"):
                    return event["response"]
                if event.get("type") == "error":
                    break
    raise RuntimeError("agent incomplete")


def handle(client, api, state, msg, *, persist=None, active=lambda: True):
    persist = persist or save
    if (
        msg.get("message_type") != 1
        or msg.get("from_user_id") != state["owner"]
        or msg.get("group_id")
        or msg.get("room_id")
        or not msg.get("context_token")
    ):
        return
    mid = msg.get("message_id") or msg.get("client_id")
    if not mid or mid in state["seen"]:
        return
    text = next(
        (
            i["text_item"]["text"].strip()
            for i in msg.get("item_list", [])
            if i.get("type") == 1 and i.get("text_item", {}).get("text")
        ),
        "",
    )
    state["seen"] = (state["seen"] + [mid])[-200:]
    persist(state)
    try:
        reply = answer(api, state, text) if text else "目前仅支持文字消息。" + HELP
    except Exception as e:
        print("本地请求失败", type(e).__name__, flush=True)
        reply = "助手暂时无法完成请求，请检查本地服务后重试。"
    persist(state)
    for i in range(0, len(reply), 1500):
        if not active():
            return
        call(
            client,
            state,
            "sendmessage",
            msg=dict(
                from_user_id="",
                to_user_id=state["owner"],
                client_id="helper-" + secrets.token_hex(16),
                message_type=2,
                message_state=2,
                context_token=msg["context_token"],
                item_list=[{"type": 1, "text_item": {"text": reply[i : i + 1500]}}],
            ),
        )
    print("已回复本人消息", flush=True)


def profile(alias):
    if not re.fullmatch(r"[a-z0-9_-]{1,24}", alias):
        raise ValueError("invalid alias")
    return HOME / f"guest-{alias}.bin"


def accounts():
    return sorted(p.stem[6:] for p in HOME.glob("guest-*.bin"))


@contextmanager
def exclusive(path):
    import msvcrt

    with path.open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("此账号或绑定操作已在运行。")
        yield


def register(alias, state):
    dest = profile(alias)
    if dest.exists():
        raise ValueError("alias exists")
    for existing in [STORE, *(profile(a) for a in accounts())]:
        if existing.exists() and load(existing)["owner"] == state["owner"]:
            sys.exit("该微信已经绑定，未覆盖原来的凭证。")
    save(state, dest)


def launch(alias):
    path = profile(alias)
    if not path.exists() or path.with_suffix(".disabled").exists():
        return
    with path.with_suffix(".log").open("ab") as log:
        subprocess.Popen(
            [sys.executable, "-u", "-m", "app.weixin", "--guest", alias],
            cwd=HOME.parents[1],
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )


def manage():
    print("本人账号：" + ("已绑定" if STORE.exists() else "未绑定"))
    for name in accounts():
        print(name, "已停用" if profile(name).with_suffix(".disabled").exists() else "已启用")
    action = input("1 添加受邀用户   2 停用   3 启用或启动   4 重新绑定   0 退出：").strip()
    if action not in ("1", "2", "3", "4"):
        return
    alias = input("输入用户代号（英文、数字、下划线或短横线）：").strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{1,24}", alias):
        sys.exit("代号仅支持 1 到 24 个英文字母、数字、短横线或下划线。")
    path = profile(alias)
    flag = path.with_suffix(".disabled")
    if action in ("1", "4"):
        with (
            exclusive(HOME / "enroll.lock"),
            httpx.Client(headers=HEADERS, trust_env=False, timeout=40) as client,
        ):
            if action == "1" and path.exists():
                sys.exit("用户代号已存在")
            if not STORE.exists():
                sys.exit("请先绑定本人微信")
            if action == "4":
                if not path.exists() or not flag.exists():
                    sys.exit("请先停用该用户，待轮询退出后再重新绑定。")
                with exclusive(path.with_suffix(".lock")):
                    old = load(path)
                    fresh = login(client, alias)
                    if old["owner"] != fresh["owner"]:
                        sys.exit("账号不匹配，未覆盖原凭证。")
                    fresh.update(session=old["session"], mode=old["mode"])
                    save(fresh, path)
            else:
                register(alias, login(client, alias))
    elif not path.exists():
        sys.exit("无此用户")
    if action == "2":
        flag.touch()
        print("已停用。不会处理新消息。")
    else:
        flag.unlink(missing_ok=True)
        launch(alias)
        print("已启用，请受邀人发送 /help 测试。")


def main():
    HOME.mkdir(parents=True, exist_ok=True)
    if "--manage" in sys.argv:
        return manage()
    alias = sys.argv[2] if sys.argv[1:2] == ["--guest"] else None
    if not alias:
        for guest in accounts():
            launch(guest)
    path = profile(alias) if alias else STORE

    def active():
        return not alias or not path.with_suffix(".disabled").exists()

    def persist(state):
        save(state, path)

    with (
        exclusive(path.with_suffix(".lock") if alias else HOME / "lock"),
        httpx.Client(headers=HEADERS, trust_env=False, timeout=40) as client,
        httpx.Client(base_url="http://127.0.0.1:9983", trust_env=False, timeout=300) as api,
    ):
        if not active():
            return
        api.wx_account = sys.argv[2] if sys.argv[1:2] == ["--guest"] and len(sys.argv) > 2 else "@owner"
        api.get("/api/health", timeout=5).raise_for_status()
        if not alias and (not STORE.exists() or "--login" in sys.argv):
            state = login(client)
            if STORE.exists() and load()["owner"] != state["owner"]:
                sys.exit("本人账号不匹配，拒绝覆盖。")
            persist(state)
        else:
            state = load(path)
        print("微信桥接已启动", flush=True)
        while active():
            try:
                batch = call(client, state, "getupdates", get_updates_buf=state["cursor"])
                for msg in batch.get("msgs") or []:
                    if not active():
                        return
                    handle(client, api, state, msg, persist=persist, active=active)
                cursor = batch.get("get_updates_buf")
                if cursor and cursor != state["cursor"]:
                    state["cursor"] = cursor
                    persist(state)
                if not batch.get("msgs"):
                    time.sleep(1)
            except Exception as e:
                print("微信收发异常，稍后重试", type(e).__name__, flush=True)
                time.sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as e:
        sys.exit("启动失败，请确认 9983 服务和微信网络可用：" + type(e).__name__)
