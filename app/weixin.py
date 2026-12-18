"""Windows personal Weixin ClawBot text bridge, independent of the API process."""

import base64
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


def save(state):
    import win32crypt

    tmp = STORE.with_suffix(".tmp")
    tmp.write_bytes(
        win32crypt.CryptProtectData(
            json.dumps(state).encode(), "Helper Weixin", None, None, None, 1
        )
    )
    tmp.replace(STORE)


def load():
    import win32crypt

    return json.loads(win32crypt.CryptUnprotectData(STORE.read_bytes(), None, None, None, 1)[1])


def login(client):
    import tkinter as tk
    from tkinter import simpledialog
    import qrcode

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
        while True:
            if not params:
                qr = (
                    client.get(BASE + "/ilink/bot/get_bot_qrcode", params={"bot_type": "3"})
                    .raise_for_status()
                    .json()
                )
                params = {"qrcode": qr["qrcode"]}
                matrix = qrcode.QRCode(border=4)
                matrix.add_data(qr["qrcode_img_content"])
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
                save(state)
                return state
            if status == "scaned_but_redirect":
                base = trusted("https://" + data["redirect_host"])
            elif status == "scaned":
                label.config(text="请在微信中确认绑定")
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
        print("登录已失效，请运行 start-weixin.bat --login", flush=True)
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


def handle(client, api, state, msg):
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
    save(state)
    try:
        reply = answer(api, state, text) if text else "目前仅支持文字消息。" + HELP
    except Exception as e:
        print("本地请求失败", type(e).__name__, flush=True)
        reply = "助手暂时无法完成请求，请检查本地服务后重试。"
    save(state)
    for i in range(0, len(reply), 1500):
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


def main():
    import msvcrt

    HOME.mkdir(parents=True, exist_ok=True)
    with (
        (HOME / "lock").open("a+b") as lock,
        httpx.Client(headers=HEADERS, trust_env=False, timeout=40) as client,
        httpx.Client(base_url="http://127.0.0.1:9983", trust_env=False, timeout=300) as api,
    ):
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            sys.exit("微信桥接已在运行")
        api.wx_account = sys.argv[2] if sys.argv[1:2] == ["--guest"] and len(sys.argv) > 2 else "@owner"
        api.get("/api/health", timeout=5).raise_for_status()
        state = load() if STORE.exists() and "--login" not in sys.argv else login(client)
        print("已连接本人微信，等待私聊。Ctrl+C 停止。", flush=True)
        while True:
            try:
                batch = call(client, state, "getupdates", get_updates_buf=state["cursor"])
                for msg in batch.get("msgs") or []:
                    handle(client, api, state, msg)
                cursor = batch.get("get_updates_buf")
                if cursor and cursor != state["cursor"]:
                    state["cursor"] = cursor
                    save(state)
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
