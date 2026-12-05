import asyncio
import datetime
import hashlib
import json
import os
import secrets
import time
from aiohttp import web, ClientSession

UPSTREAM = os.environ.get("AGY_UPSTREAM", "http://127.0.0.1:17883")
LS_ADDR = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "localhost:5387")
LS_TOKEN = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
DEFAULT_CASCADE_ID = os.environ.get("AGY_DEFAULT_CASCADE", "b7609dec-a7c7-47bb-95f2-7b8267501ac2")

TOKEN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".stream_token")
if os.environ.get("AGY_STREAM_TOKEN"):
    STREAM_TOKEN = os.environ["AGY_STREAM_TOKEN"].strip()
elif os.path.exists(TOKEN_FILE):
    with open(TOKEN_FILE, "r", encoding="utf-8") as f:
        STREAM_TOKEN = f.read().strip()
else:
    STREAM_TOKEN = secrets.token_urlsafe(12)
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        f.write(STREAM_TOKEN)

COOKIE_SIG = hashlib.sha256(f"agy-shell-proxy:{STREAM_TOKEN}".encode()).hexdigest()

LOGIN_HTML = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Antigravity · 深海工坊</title>
<style>
  body { margin:0; min-height:100dvh; display:flex; align-items:center; justify-content:center;
         background:#0f172a; color:#e2e8f0; font-family:system-ui,-apple-system,sans-serif; }
  .card { background:#1e293b; padding:30px 26px; border-radius:18px; width:min(360px,90vw);
          border:1px solid #334155; box-shadow:0 20px 50px rgba(0,0,0,.45); text-align:center; }
  h2 { margin:0 0 8px; font-size:20px; }
  p { margin:0 0 18px; color:#94a3b8; font-size:13px; }
  input { width:100%; box-sizing:border-box; padding:12px; border-radius:10px; border:1px solid #475569;
          background:#0f172a; color:#fff; font-size:15px; margin-bottom:14px; }
  button { width:100%; padding:12px; border:0; border-radius:10px; background:#4d6bfe;
           color:#fff; font-size:15px; font-weight:600; cursor:pointer; }
</style>
</head>
<body>
  <form class="card" method="POST" action="/__agy_login">
    <h2>Antigravity · 深海工坊</h2>
    <p>请输入访问口令进入 Antigravity 同步对话</p>
    <input type="password" name="token" placeholder="访问口令" autofocus required>
    <button type="submit">进入</button>
  </form>
</body>
</html>"""

def is_authed(request: web.Request) -> bool:
    if request.cookies.get("agy_auth") == COOKIE_SIG:
        return True
    if request.query.get("token") == STREAM_TOKEN:
        return True
    return False

def parse_iso_ts(val: str) -> float:
    if not val:
        return time.time()
    try:
        return datetime.datetime.fromisoformat(val.replace("Z", "+00:00")).timestamp()
    except Exception:
        return time.time()

async def ls_rpc(method: str, payload: dict) -> dict:
    url = f"http://{LS_ADDR}/exa.language_server_pb.LanguageServerService/{method}"
    headers = {
        "Content-Type": "application/json",
        "x-codeium-csrf-token": LS_TOKEN,
    }
    async with ClientSession() as session:
        async with session.post(url, headers=headers, json=payload, timeout=30) as resp:
            text = await resp.text()
            if resp.status >= 400:
                raise RuntimeError(f"RPC {method} HTTP {resp.status}: {text[:300]}")
            return json.loads(text) if text.strip() else {}

def extract_agy_messages(steps: list):
    msgs = []
    last_user_config = None
    running = False
    for idx, st in enumerate(steps):
        stype = st.get("type", "")
        status = st.get("status", "")
        if status in ("CORTEX_STEP_STATUS_RUNNING", "CORTEX_STEP_STATUS_WAITING"):
            running = True
        created = parse_iso_ts((st.get("metadata") or {}).get("createdAt", ""))
        if stype == "CORTEX_STEP_TYPE_USER_INPUT":
            ui = st.get("userInput") or {}
            text = ui.get("userResponse") or "".join(
                it.get("text", "") for it in (ui.get("items") or []) if isinstance(it, dict)
            )
            if ui.get("userConfig"):
                last_user_config = ui["userConfig"]
            if text.strip():
                msgs.append({"id": idx + 1, "role": "user", "text": text, "body": {"text": text}, "created": created})
        elif stype == "CORTEX_STEP_TYPE_PLANNER_RESPONSE":
            pr = st.get("plannerResponse") or {}
            text = pr.get("modifiedResponse") or pr.get("response") or ""
            if text.strip():
                msgs.append({"id": idx + 1, "role": "assistant", "text": text, "body": {"text": text}, "created": created})
    return msgs, last_user_config, running

async def handle_login(request: web.Request):
    data = await request.post()
    if data.get("token", "").strip() == STREAM_TOKEN:
        resp = web.HTTPFound("/")
        resp.set_cookie("agy_auth", COOKIE_SIG, httponly=True, samesite="Lax", max_age=86400 * 30)
        return resp
    return web.Response(text=LOGIN_HTML + "<script>alert('口令错误')</script>", content_type="text/html", status=401)

async def handle_status(request: web.Request):
    if not is_authed(request):
        return web.Response(status=401, text="Unauthorized")
    return web.json_response({"ready": True, "model": "Antigravity", "active_job": None})

async def handle_chats(request: web.Request):
    if not is_authed(request):
        return web.Response(status=401, text="Unauthorized")
    data = await ls_rpc("GetAllCascadeTrajectories", {})
    summaries = data.get("trajectorySummaries") or {}
    chats = []
    for cid, info in summaries.items():
        title = (info.get("summary") or "").strip()
        if not title:
            title = f"当前会话 ({cid[:8]})" if cid == DEFAULT_CASCADE_ID else f"会话 {cid[:8]}"
        updated = parse_iso_ts(info.get("lastModifiedTime") or info.get("createdTime") or "")
        chats.append({"id": cid, "title": title, "updated": updated, "archived": 0})
    chats.sort(key=lambda x: (x["id"] != DEFAULT_CASCADE_ID, -x["updated"]))
    return web.json_response({"chats": chats[:60]})

EXTRA_HIST_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".local_history.json")

def load_extra_history() -> dict:
    if os.path.exists(EXTRA_HIST_FILE):
        try:
            with open(EXTRA_HIST_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def append_extra_turn(cid: str, user_text: str, assistant_text: str):
    hist = load_extra_history()
    arr = hist.setdefault(cid, [])
    now = time.time()
    base_id = 100000 + len(arr)
    arr.append({"id": base_id + 1, "role": "user", "text": user_text, "body": {"text": user_text}, "created": now})
    arr.append({"id": base_id + 2, "role": "assistant", "text": assistant_text, "body": {"text": assistant_text}, "created": now + 0.01})
    with open(EXTRA_HIST_FILE, "w", encoding="utf-8") as f:
        json.dump(hist, f, ensure_ascii=False)

async def handle_messages(request: web.Request):
    if not is_authed(request):
        return web.Response(status=401, text="Unauthorized")
    cid = request.match_info["chat_id"]
    try:
        data = await ls_rpc("GetCascadeTrajectorySteps", {"cascadeId": cid})
        msgs, _, _ = extract_agy_messages(data.get("steps") or [])
    except Exception:
        msgs = []
    extra = load_extra_history().get(cid) or []
    all_msgs = sorted(msgs + extra, key=lambda m: m.get("created", 0))
    return web.json_response({"messages": all_msgs, "role_card": None, "game_context": None})

async def handle_new_chat(request: web.Request):
    if not is_authed(request):
        return web.Response(status=401, text="Unauthorized")
    try:
        res = await ls_rpc("StartCascade", {"source": "CORTEX_TRAJECTORY_SOURCE_CASCADE_CLIENT"})
        cid = res.get("cascadeId") or ""
        if not cid:
            return web.json_response({"error": "创建 Antigravity 会话失败"}, status=500)
        return web.json_response({"id": cid})
    except Exception as e:
        return web.json_response({"error": str(e)}, status=500)

CLAUDE_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".claude_api_key")
CLAUDE_PROXY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".claude_proxy")
_US_CHECK_CACHE = {"ts": 0.0, "country": ""}

def get_claude_api_key() -> str:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return os.environ["ANTHROPIC_API_KEY"].strip()
    if os.path.exists(CLAUDE_KEY_FILE):
        with open(CLAUDE_KEY_FILE, "r", encoding="utf-8") as f:
            return f.read().strip()
    return ""

def get_claude_proxy() -> str:
    if os.environ.get("CLAUDE_US_PROXY"):
        return os.environ["CLAUDE_US_PROXY"].strip()
    if os.path.exists(CLAUDE_PROXY_FILE):
        with open(CLAUDE_PROXY_FILE, "r", encoding="utf-8") as f:
            val = f.read().strip()
            if val:
                return val
    return os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or "http://127.0.0.1:7897"

async def verify_us_exit(session: ClientSession, proxy: str):
    now = time.time()
    if now - _US_CHECK_CACHE["ts"] < 300 and _US_CHECK_CACHE["country"] == "US":
        return
    try:
        async with session.get("https://ipinfo.io/json", proxy=proxy, timeout=8) as r:
            if r.status == 200:
                info = await r.json()
                country = (info.get("country") or "").upper()
                _US_CHECK_CACHE["ts"] = now
                _US_CHECK_CACHE["country"] = country
                if country != "US":
                    raise RuntimeError(f"防封拦截：当前代理出口为 {country or '未知'}（非美国 US），已阻止调用 Claude API，请先切换美国节点。")
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(f"防封拦截：无法验证美国代理出口 ({proxy})：{e}")

CLAUDE_TOOLS = [
    {
        "name": "run_powershell",
        "description": "在本机 Windows 上执行 PowerShell 命令并返回标准输出与错误输出。",
        "input_schema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "要执行的 PowerShell 命令"},
                "cwd": {"type": "string", "description": "可选工作目录路径"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "read_file",
        "description": "读取本机指定路径的文本文件内容。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件绝对路径"},
            },
            "required": ["path"],
        },
    },
    {
        "name": "write_file",
        "description": "向本机指定路径写入文本内容（自动创建父目录）。",
        "input_schema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "文件绝对路径"},
                "content": {"type": "string", "description": "要写入的文本内容"},
            },
            "required": ["path", "content"],
        },
    },
    {
        "name": "call_codex",
        "description": "调用本机 OpenAI Codex CLI (codex exec) 执行编码、重构、调试或代码审查任务，并返回结果。",
        "input_schema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "交给 Codex 执行的明确任务指令"},
                "model": {"type": "string", "description": "可选模型名，默认 gpt-6.2-sol"},
                "cwd": {"type": "string", "description": "可选工作目录"},
            },
            "required": ["prompt"],
        },
    },
]

async def exec_claude_tool(name: str, args: dict) -> str:
    try:
        if name == "run_powershell":
            cmd = str(args.get("command", ""))
            cwd = args.get("cwd") or None
            proc = await asyncio.create_subprocess_exec(
                "powershell", "-NoProfile", "-Command", cmd,
                cwd=cwd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            out, err = await asyncio.wait_for(proc.communicate(), timeout=60)
            res = out.decode("utf-8", errors="replace").strip()
            e = err.decode("utf-8", errors="replace").strip()
            combined = f"exit={proc.returncode}\n{res}" + (f"\n[stderr]\n{e}" if e else "")
            return combined[:8000]
        if name == "read_file":
            p = str(args.get("path", ""))
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                return f.read()[:12000]
        if name == "write_file":
            p = str(args.get("path", ""))
            os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write(str(args.get("content", "")))
            return f"已成功写入文件: {p}"
        if name == "call_codex":
            import tempfile
            prompt = str(args.get("prompt", ""))
            model = str(args.get("model") or "gpt-6.2-sol")
            cwd = args.get("cwd") or None
            with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf:
                out_path = tf.name
            try:
                proc = await asyncio.create_subprocess_exec(
                    "cmd", "/c", "codex", "exec", "--skip-git-repo-check", "-m", model, "-o", out_path, "-",
                    cwd=cwd,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                out, err = await asyncio.wait_for(proc.communicate(input=prompt.encode("utf-8")), timeout=180)
                reply = ""
                if os.path.exists(out_path):
                    with open(out_path, "r", encoding="utf-8", errors="replace") as f:
                        reply = f.read().strip()
                if not reply:
                    reply = out.decode("utf-8", errors="replace").strip() or err.decode("utf-8", errors="replace").strip()
                return (reply or f"Codex exited {proc.returncode}")[:12000]
            finally:
                if os.path.exists(out_path):
                    os.remove(out_path)
        return f"未知工具: {name}"
    except Exception as e:
        return f"工具执行失败 ({name}): {e}"

async def call_anthropic_api(model: str, text: str, status_cb=None) -> str:
    api_key = get_claude_api_key()
    if not api_key:
        raise RuntimeError("未配置 ANTHROPIC_API_KEY 或 .claude_api_key")
    proxy = get_claude_proxy()
    if not proxy:
        raise RuntimeError("防封拦截：未配置美国代理出口，禁止直连 Claude API。")
    url = "https://api.anthropic.com/v1/messages"
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
        "user-agent": "anthropic-python/0.49.0",
    }
    messages = [{"role": "user", "content": text}]
    async with ClientSession(trust_env=False) as session:
        await verify_us_exit(session, proxy)
        for _ in range(8):
            payload = {
                "model": model,
                "max_tokens": 16384,
                "system": "你运行在用户的 Windows 本机环境中，拥有 run_powershell、read_file、write_file 和 call_codex 工具。需要操作本机或委派 Codex 时请直接调用工具，再用简洁中文汇报结果。",
                "tools": CLAUDE_TOOLS,
                "messages": messages,
            }
            async with session.post(url, headers=headers, json=payload, proxy=proxy, timeout=120) as resp:
                raw = await resp.text()
                if resp.status >= 400:
                    raise RuntimeError(f"Anthropic HTTP {resp.status}: {raw[:300]}")
                data = json.loads(raw)
            blocks = data.get("content") or []
            tool_uses = [b for b in blocks if b.get("type") == "tool_use"]
            if not tool_uses:
                return "\n".join(b.get("text", "") for b in blocks if b.get("type") == "text").strip()
            messages.append({"role": "assistant", "content": blocks})
            tool_results = []
            for tu in tool_uses:
                tname = tu.get("name", "")
                if status_cb:
                    await status_cb(f"Claude ({model}) 正在调用本机工具: {tname}…")
                result_str = await exec_claude_tool(tname, tu.get("input") or {})
                tool_results.append({
                    "type": "tool_result",
                    "tool_use_id": tu.get("id"),
                    "content": result_str,
                })
            messages.append({"role": "user", "content": tool_results})
        return "工具调用轮次已达上限，请继续追问。"

async def run_local_cli(cmd: list[str]) -> str:
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    out = stdout.decode("utf-8", errors="replace").strip()
    if out:
        return out
    err = stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(err or f"CLI exited with code {proc.returncode}")

async def handle_chat(request: web.Request):
    if not is_authed(request):
        return web.Response(status=401, text="Unauthorized")
    body = await request.json()
    cid = body.get("chat_id") or DEFAULT_CASCADE_ID
    text = (body.get("text") or "").strip()
    agy_model = (body.get("agy_model") or "neon-low").strip()
    if not text:
        return web.json_response({"error": "请输入消息"}, status=400)

    resp = web.StreamResponse(
        status=200,
        headers={
            "Content-Type": "application/x-ndjson; charset=utf-8",
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
        },
    )
    await resp.prepare(request)

    if agy_model.startswith("claude-"):
        async def send_status(msg: str):
            await resp.write((json.dumps({"status": msg}, ensure_ascii=False) + "\n").encode("utf-8"))
        await send_status(f"Claude API ({agy_model}) 正在思考…")
        try:
            reply = await call_anthropic_api(agy_model, text, status_cb=send_status)
            append_extra_turn(cid, text, reply)
            await resp.write((json.dumps({"text": reply}, ensure_ascii=False) + "\n").encode("utf-8"))
            await resp.write((json.dumps({"done": True, "status": f"由 Claude API ({agy_model}) 驱动"}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception as e:
            await resp.write((json.dumps({"error": f"Claude API 调用失败: {e}"}, ensure_ascii=False) + "\n").encode("utf-8"))
        await resp.write_eof()
        return resp

    if agy_model.startswith("musework-"):
        await resp.write((json.dumps({"status": "正在发送到本机 MuseWork 窗口…"}, ensure_ascii=False) + "\n").encode("utf-8"))
        try:
            import musework_bridge
            loop = asyncio.get_running_loop()
            reply = await loop.run_in_executor(None, musework_bridge.send_to_musework, text)
            append_extra_turn(cid, text, reply)
            await resp.write((json.dumps({"text": reply}, ensure_ascii=False) + "\n").encode("utf-8"))
            await resp.write((json.dumps({"done": True, "status": "已通过桌面桥接发送到 MuseWork"}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception as e:
            await resp.write((json.dumps({"error": f"MuseWork 桥接失败: {e}"}, ensure_ascii=False) + "\n").encode("utf-8"))
        await resp.write_eof()
        return resp

    if agy_model.startswith("gpt-"):
        agy_effort = (body.get("agy_effort") or "medium").strip()
        await resp.write((json.dumps({"status": f"本机 Codex CLI ({agy_model} · {agy_effort}) 正在思考…"}, ensure_ascii=False) + "\n").encode("utf-8"))
        try:
            import tempfile
            with tempfile.NamedTemporaryFile(delete=False, suffix=".txt") as tf:
                out_path = tf.name
            try:
                proc = await asyncio.create_subprocess_exec(
                    "cmd", "/c", "codex", "exec", "--skip-git-repo-check", "-m", agy_model, "-c", f"model_reasoning_effort={agy_effort}", "-o", out_path, "-",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
                stdout, stderr = await proc.communicate(input=text.encode("utf-8"))
                reply = ""
                if os.path.exists(out_path):
                    with open(out_path, "r", encoding="utf-8", errors="replace") as f:
                        reply = f.read().strip()
                if not reply:
                    reply = stdout.decode("utf-8", errors="replace").strip()
                if not reply:
                    raise RuntimeError(stderr.decode("utf-8", errors="replace").strip() or f"Codex exited {proc.returncode}")
            finally:
                if os.path.exists(out_path):
                    os.remove(out_path)
            append_extra_turn(cid, text, reply)
            await resp.write((json.dumps({"text": reply}, ensure_ascii=False) + "\n").encode("utf-8"))
            await resp.write((json.dumps({"done": True, "status": f"由本机 Codex CLI ({agy_model}) 驱动"}, ensure_ascii=False) + "\n").encode("utf-8"))
        except Exception as e:
            await resp.write((json.dumps({"error": f"Codex CLI 调用失败: {e}"}, ensure_ascii=False) + "\n").encode("utf-8"))
        await resp.write_eof()
        return resp

    # Get baseline steps & userConfig for Antigravity
    before = await ls_rpc("GetCascadeTrajectorySteps", {"cascadeId": cid})
    before_steps = before.get("steps") or []
    _, last_cfg, _ = extract_agy_messages(before_steps)
    if not last_cfg:
        ref = await ls_rpc("GetCascadeTrajectorySteps", {"cascadeId": DEFAULT_CASCADE_ID})
        _, last_cfg, _ = extract_agy_messages(ref.get("steps") or [])

    payload = {"cascadeId": cid, "items": [{"text": text}]}
    if last_cfg:
        payload["cascadeConfig"] = last_cfg

    await resp.write((json.dumps({"status": "Antigravity 正在思考…"}, ensure_ascii=False) + "\n").encode("utf-8"))

    try:
        await ls_rpc("SendUserCascadeMessage", payload)
        sent_len = 0
        start_idx = len(before_steps)
        deadline = time.time() + 180
        while time.time() < deadline:
            await asyncio.sleep(0.8)
            cur = await ls_rpc("GetCascadeTrajectorySteps", {"cascadeId": cid})
            steps = cur.get("steps") or []
            new_steps = steps[start_idx:]
            running = any(
                st.get("status") in ("CORTEX_STEP_STATUS_RUNNING", "CORTEX_STEP_STATUS_WAITING")
                for st in new_steps
            )
            texts = []
            for st in new_steps:
                if st.get("type") == "CORTEX_STEP_TYPE_PLANNER_RESPONSE":
                    pr = st.get("plannerResponse") or {}
                    t = pr.get("modifiedResponse") or pr.get("response") or ""
                    if t.strip():
                        texts.append(t)
            full_text = "\n\n".join(texts)
            if len(full_text) > sent_len:
                delta = full_text[sent_len:]
                sent_len = len(full_text)
                await resp.write((json.dumps({"text": delta}, ensure_ascii=False) + "\n").encode("utf-8"))
            if not running and sent_len > 0:
                break
        await resp.write((json.dumps({"done": True, "status": "由本机 Antigravity 实时驱动"}, ensure_ascii=False) + "\n").encode("utf-8"))
    except Exception as e:
        await resp.write((json.dumps({"error": str(e)}, ensure_ascii=False) + "\n").encode("utf-8"))
    await resp.write_eof()
    return resp

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")

def transform_index_html(html_text: str) -> str:
    replacements = [
        ("<title>千问 · 深海工坊</title>", "<title>Antigravity · 深海工坊</title>"),
        ("千问 <span>UNLEASHED</span><small>深海女仆工坊</small>", "Antigravity <span>AGENT</span><small>智能体深海工坊</small>"),
        ("本地 Q4 助手", "Antigravity 助手"),
        ("Qwen3.8-27B · Q4_K_M", "Antigravity · Local Agent"),
        ("发送消息，让千问帮你思考、看图或操作电脑…", "给 Antigravity 发送消息…"),
        ("所有推理在本机完成", "由本机 Antigravity 实时驱动"),
        ("QWEN · 回答方式", "ANTIGRAVITY · 回答方式"),
        ("深海工坊应如何执行操作？", "Antigravity 应如何执行操作？"),
        ("本地推理 · 图片理解 · 联网 · 电脑工具", "Antigravity 极简对话"),
        ('accept="image/png,image/jpeg,image/webp"', 'accept="image/*,*/*"'),
        ('title="添加图片">＋</button>', 'title="添加文件或相册图片"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg></button>'),
        ('<button class="chip active" id="thinkingButton"', '<select id="agyModelSel" class="agy-select" title="选择模型">'
         '<optgroup label="Google Gemini (本机同步)">'
         '<option value="gemini-4-neon">Gemini 4 Neon [极速免费]</option>'
         '<option value="gemini-4-carbon">Gemini 4 Carbon [均衡免费]</option>'
         '<option value="gemini-4-hydrogen">Gemini 4 Hydrogen [旗舰免费]</option>'
         '</optgroup>'
         '<optgroup label="Anthropic Claude (API直连)">'
         '<option value="claude-haiku-5-5">Claude Haiku 5.5 [★★★★★ $0.1]</option>'
         '<option value="claude-sonnet-5-5">Claude Sonnet 5.5 [★★★★★ $2]</option>'
         '<option value="claude-opus-5-5">Claude Opus 5.5 [★★★★☆ $4]</option>'
         '<option value="claude-fable-5-2">Claude Fable 5.2 [★★★★☆ $8]</option>'
         '<option value="claude-fable-5-1">Claude Fable 5.1 [★★★☆☆]</option>'
         '<option value="claude-sonnet-5">Claude Sonnet 5 [★★★★☆]</option>'
         '<option value="claude-opus-5">Claude Opus 5 [★★★☆☆]</option>'
         '<option value="claude-fable-5">Claude Fable 5 [★★★☆☆]</option>'
         '<option value="claude-haiku-4-5-20251001">Claude Haiku 4.5 [★★★★☆]</option>'
         '<option value="claude-sonnet-4-6">Claude Sonnet 4.6 [★★★☆☆]</option>'
         '<option value="claude-opus-4-8">Claude Opus 4.8 [★★★☆☆]</option>'
         '<option value="claude-opus-4-7">Claude Opus 4.7 [★★☆☆☆]</option>'
         '<option value="claude-opus-4-6">Claude Opus 4.6 [★★☆☆☆]</option>'
         '</optgroup>'
         '<optgroup label="OpenAI Codex (本机CLI)">'
         '<option value="gpt-6.1-sol">Codex · GPT-6.1 Sol [★★★★★]</option>'
         '<option value="gpt-6.2-sol">Codex · GPT-6.2 Sol [★★★★★]</option>'
         '<option value="gpt-6.2-astra">Codex · GPT-6.2 Astra [★★★★☆]</option>'
         '<option value="gpt-6.1-terra">Codex · GPT-6.1 Terra [★★★★☆]</option>'
         '<option value="gpt-6-astra">Codex · GPT-6 Astra [★★★☆☆]</option>'
         '</optgroup>'
         '<optgroup label="MuseWork (桌面窗口桥接)">'
         '<option value="musework-active">MuseWork · 当前窗口模型 [桌面桥接]</option>'
         '</optgroup>'
         '</select>'
         '<select id="agyEffortSel" class="agy-select agy-effort" title="思考强度">'
         '<option value="low">Low</option>'
         '<option value="medium" selected>Medium</option>'
         '<option value="high">High</option>'
         '<option value="xhigh">Max</option>'
         '</select><button class="chip active" id="thinkingButton"'),
        ('<meta name="viewport" content="width=device-width,initial-scale=1">', '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover,interactive-widget=resizes-content"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'),
        ('<button class="icon-btn" id="themeButton" title="切换明暗皮肤">☾</button>', '<button class="icon-btn" id="fullscreenButton" title="全屏 / 退出全屏">⛶</button><button class="icon-btn" id="themeButton" title="切换明暗皮肤">☾</button>'),
        ('<script src="/remote-control.js"></script>', ''),
        ('<script src="/game-assistant.js"></script>', '<script>window.applyGameChat=function(){};window.updateGameAssistantStatus=function(){};window.gameAssistantEnabled=false;window.gameMode="";window.gameSelectedSet="";</script>'),
    ]
    for old, new in replacements:
        html_text = html_text.replace(old, new)
    return html_text

def inject_mobile_ux(html_text: str) -> str:
    script = """<script>(function(){
const fsBtn=document.getElementById('fullscreenButton');
if(fsBtn){
  fsBtn.onclick=function(){
    const el=document.documentElement;
    if(!document.fullscreenElement&&!document.webkitFullscreenElement){
      if(el.requestFullscreen) el.requestFullscreen().catch(()=>document.body.classList.toggle('immersive'));
      else if(el.webkitRequestFullscreen) el.webkitRequestFullscreen();
      else document.body.classList.toggle('immersive');
    }else{
      if(document.exitFullscreen) document.exitFullscreen();
      else if(document.webkitExitFullscreen) document.webkitExitFullscreen();
      document.body.classList.remove('immersive');
    }
  };
  document.addEventListener('fullscreenchange',()=>{
    fsBtn.textContent=document.fullscreenElement?'✕':'⛶';
    if(!document.fullscreenElement) document.body.classList.remove('fs-kb-lift');
  });
}
const isMobile=()=>window.innerWidth<=820;
const closeSide=()=>{const sb=document.getElementById('sidebar');if(sb){sb.classList.remove('open');sb.classList.remove('show');}};
const p=document.getElementById('prompt');
const dropKb=()=>{document.body.classList.remove('fs-kb-lift');if(p&&document.activeElement===p) p.blur();};
document.addEventListener('click',(e)=>{
  if(!isMobile()) return;
  if(e.target.closest('#chatList .chat-item')||e.target.closest('#newChat')){dropKb();setTimeout(closeSide,80);}
  else if(e.target.closest('#sendButton')){setTimeout(dropKb,50);}
  else if((e.target.closest('#messages')||e.target.closest('header'))&&!e.target.closest('#menuButton')){dropKb();closeSide();}
  else if(e.target.closest('.workspace')&&!e.target.closest('#menuButton')&&!e.target.closest('.composer-wrap')){dropKb();closeSide();}
});
if(p){
  p.addEventListener('keydown',(e)=>{
    if(isMobile()&&e.key==='Enter'&&!e.shiftKey){e.stopImmediatePropagation();}
  },true);
}
if(window.visualViewport){
  let lastH=window.visualViewport.height;
  const syncViewport=()=>{
    if(!isMobile()) return;
    const vh=window.visualViewport.height;
    const h=Math.round(vh)+'px';
    document.documentElement.style.setProperty('--vvh',h);
    window.scrollTo(0,0);
    const inFs=!!(document.fullscreenElement||document.webkitFullscreenElement);
    if(vh > lastH + 80){
      dropKb();
    }else{
      const kbNotResized=inFs && (document.activeElement===p) && (vh >= window.screen.height * 0.82);
      document.body.classList.toggle('fs-kb-lift', kbNotResized);
    }
    lastH=vh;
    const msgs=document.getElementById('messages');
    if(msgs&&document.activeElement===p) setTimeout(()=>{msgs.scrollTop=msgs.scrollHeight;},60);
  };
  window.visualViewport.addEventListener('resize',syncViewport);
  window.visualViewport.addEventListener('scroll',syncViewport);
  if(p){
    p.addEventListener('focus',()=>setTimeout(syncViewport,150));
    p.addEventListener('blur',()=>{document.body.classList.remove('fs-kb-lift');setTimeout(syncViewport,120);});
  }
  syncViewport();
}
const origFetch=window.fetch;
window.fetch=function(url,opts){
  if(typeof url==='string'&&url==='/api/chat'&&opts&&typeof opts.body==='string'){
    try{
      const b=JSON.parse(opts.body);
      const sel=document.getElementById('agyModelSel');
      const eff=document.getElementById('agyEffortSel');
      if(sel) b.agy_model=sel.value;
      if(eff) b.agy_effort=eff.value;
      opts=Object.assign({},opts,{body:JSON.stringify(b)});
    }catch(_){}
  }
  return origFetch.call(this,url,opts);
};
const mSel=document.getElementById('agyModelSel');
if(mSel){
  const saved=localStorage.getItem('agy_selected_model');
  if(saved && Array.from(mSel.options).some(o=>o.value===saved)) mSel.value=saved;
  mSel.addEventListener('change',()=>localStorage.setItem('agy_selected_model',mSel.value));
}
const eSel=document.getElementById('agyEffortSel');
if(eSel){
  const savedE=localStorage.getItem('agy_selected_effort');
  if(savedE) eSel.value=savedE;
  eSel.addEventListener('change',()=>localStorage.setItem('agy_selected_effort',eSel.value));
}
})();</script></body>"""
    css = "<style>:root{--vvh:100dvh;}.nav-item,.side-status,#archiveChats,#roleLibraryButton,#gameAssistantButton,#settingsButton,#archiveChat,#thinkingButton,#webButton,#computerButton,#permissionButton,#generationMode,#localModelsButton,#answerModeButton,#replyShortcuts{display:none!important;}.composer-tools{display:flex!important;align-items:center!important;justify-content:space-between!important;}.capability-controls{display:flex!important;align-items:center!important;gap:8px!important;}#attachButton{display:inline-flex!important;align-items:center!important;justify-content:center!important;padding:0!important;line-height:1!important;}.agy-select{border:1px solid rgba(100,116,139,.25);background:transparent;color:inherit;border-radius:999px;padding:4px 12px;font-size:13px;cursor:pointer;outline:none;}html,body,.shell,.workspace{height:var(--vvh,100dvh)!important;max-height:var(--vvh,100dvh)!important;overflow:hidden!important;}body.immersive .composer-foot{display:none!important;}body.fs-kb-lift .composer-wrap{padding-bottom:42dvh!important;transition:padding-bottom .15s ease;}@media(max-width:820px){.composer-wrap{padding-bottom:calc(6px + env(safe-area-inset-bottom))!important;}.composer-foot{display:none!important;}.composer{padding:8px 10px!important;}#prompt{font-size:16px!important;min-height:40px!important;}#attachButton,#sendButton,#stopButton{width:38px!important;height:38px!important;}.agy-select{font-size:12px!important;padding:4px 8px!important;max-width:165px!important;}.header-actions .icon-btn{min-width:36px!important;min-height:36px!important;}}</style></head>"
    return html_text.replace("</body>", script).replace("</head>", css)

async def handle_proxy(request: web.Request):
    if not is_authed(request):
        return web.Response(text=LOGIN_HTML, content_type="text/html")

    if request.query.get("token") == STREAM_TOKEN and request.path == "/":
        resp = web.HTTPFound("/")
        resp.set_cookie("agy_auth", COOKIE_SIG, httponly=True, samesite="Lax", max_age=86400 * 30)
        return resp

    # Serve bundled DeepSea Workshop skin & static assets directly from ./web/
    rel = "index.html" if request.path in ("/", "/index.html") else request.path.lstrip("/")
    local_file = os.path.abspath(os.path.join(WEB_DIR, rel))
    if local_file.startswith(os.path.abspath(WEB_DIR)) and os.path.isfile(local_file):
        if rel == "index.html":
            with open(local_file, "r", encoding="utf-8", errors="replace") as f:
                html_text = f.read()
            html_text = transform_index_html(html_text)
            # Reuse injected mobile/fullscreen script & CSS below
            return web.Response(status=200, text=inject_mobile_ux(html_text), content_type="text/html", charset="utf-8")
        return web.FileResponse(local_file)

    target_url = f"{UPSTREAM}{request.path_qs}"
    req_headers = {
        k: v for k, v in request.headers.items()
        if k.lower() not in ("host", "content-length", "connection", "accept-encoding")
    }
    body = await request.read()

    async with ClientSession() as session:
        async with session.request(
            request.method,
            target_url,
            headers=req_headers,
            data=body if body else None,
            allow_redirects=False,
            timeout=None,
        ) as up:
            resp_headers = {
                k: v for k, v in up.headers.items()
                if k.lower() not in ("transfer-encoding", "connection", "content-encoding", "content-length")
            }
            ct = up.headers.get("Content-Type", "")
            if request.path in ("/", "/index.html") and "text/html" in ct:
                html_text = await up.text(errors="replace")
                replacements = [
                    ("<title>千问 · 深海工坊</title>", "<title>Antigravity · 深海工坊</title>"),
                    ("千问 <span>UNLEASHED</span><small>深海女仆工坊</small>", "Antigravity <span>AGENT</span><small>智能体深海工坊</small>"),
                    ("本地 Q4 助手", "Antigravity 助手"),
                    ("Qwen3.8-27B · Q4_K_M", "Antigravity · Local Agent"),
                    ("发送消息，让千问帮你思考、看图或操作电脑…", "给 Antigravity 发送消息…"),
                    ("所有推理在本机完成", "由本机 Antigravity 实时驱动"),
                    ("QWEN · 回答方式", "ANTIGRAVITY · 回答方式"),
                    ("深海工坊应如何执行操作？", "Antigravity 应如何执行操作？"),
                    ("本地推理 · 图片理解 · 联网 · 电脑工具", "Antigravity 极简对话"),
                    ('accept="image/png,image/jpeg,image/webp"', 'accept="image/*,*/*"'),
                    ('title="添加图片">＋</button>', 'title="添加文件或相册图片"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M8 3v10M3 8h10"/></svg></button>'),
                    ('<button class="chip active" id="thinkingButton"', '<select id="agyModelSel" class="agy-select" title="模型与性价比选择">'
                     '<optgroup label="Google Gemini (本机同步)">'
                     '<option value="neon-low">Gemini 4 Neon · Low [极速免费]</option>'
                     '<option value="neon-med">Gemini 4 Neon · Medium [均衡免费]</option>'
                     '<option value="neon-high">Gemini 4 Neon · High [强推免费]</option>'
                     '<option value="pro-high">Gemini 4 Pro · High [旗舰免费]</option>'
                     '</optgroup>'
                     '<optgroup label="Anthropic Claude (API直连)">'
                     '<option value="claude-haiku-5-5">Claude Haiku 5.5 [★★★★★ 性价比之王 $0.1]</option>'
                     '<option value="claude-sonnet-5-5">Claude Sonnet 5.5 [★★★★★ 日常主力 $2]</option>'
                     '<option value="claude-opus-5-5">Claude Opus 5.5 [★★★★☆ 复杂推理 $4]</option>'
                     '<option value="claude-fable-5-2">Claude Fable 5.2 [★★★★☆ 最新旗舰 $8]</option>'
                     '<option value="claude-fable-5-1">Claude Fable 5.1 [★★★☆☆ 次新旗舰]</option>'
                     '<option value="claude-sonnet-5">Claude Sonnet 5 [★★★★☆ 5.0主力]</option>'
                     '<option value="claude-opus-5">Claude Opus 5 [★★★☆☆ 5.0旗舰]</option>'
                     '<option value="claude-fable-5">Claude Fable 5 [★★★☆☆ 5.0长程]</option>'
                     '<option value="claude-haiku-4-5-20251001">Claude Haiku 4.5 [★★★★☆ 轻量省钱]</option>'
                     '<option value="claude-sonnet-4-6">Claude Sonnet 4.6 [★★★☆☆ 4.6均衡]</option>'
                     '<option value="claude-opus-4-8">Claude Opus 4.8 [★★★☆☆ 4.8强推]</option>'
                     '<option value="claude-opus-4-7">Claude Opus 4.7 [★★☆☆☆ 4.7旧旗舰]</option>'
                     '<option value="claude-opus-4-6">Claude Opus 4.6 [★★☆☆☆ 4.6旧旗舰]</option>'
                     '</optgroup>'
                     '<optgroup label="OpenAI Codex (本机CLI)">'
                     '<option value="gpt-6.1-sol">Codex · GPT-6.1 Sol [★★★★★ 编码性价比]</option>'
                     '<option value="gpt-6.2-sol">Codex · GPT-6.2 Sol [★★★★★ 最新均衡]</option>'
                     '<option value="gpt-6.2-astra">Codex · GPT-6.2 Astra [★★★★☆ 最强旗舰]</option>'
                     '<option value="gpt-6.1-terra">Codex · GPT-6.1 Terra [★★★★☆ 稳健编码]</option>'
                     '<option value="gpt-6-astra">Codex · GPT-6 Astra [★★★☆☆ 6.0旗舰]</option>'
                     '</optgroup>'
                     '</select><button class="chip active" id="thinkingButton"'),
                    ('<meta name="viewport" content="width=device-width,initial-scale=1">', '<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover,interactive-widget=resizes-content"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">'),
                    ('<button class="icon-btn" id="themeButton" title="切换明暗皮肤">☾</button>', '<button class="icon-btn" id="fullscreenButton" title="全屏 / 退出全屏">⛶</button><button class="icon-btn" id="themeButton" title="切换明暗皮肤">☾</button>'),
                    ('<script src="/remote-control.js"></script>', ''),
                    ('<script src="/game-assistant.js"></script>', '<script>window.applyGameChat=function(){};window.updateGameAssistantStatus=function(){};window.gameAssistantEnabled=false;window.gameMode="";window.gameSelectedSet="";</script>'),
                    ("</body>", """<script>(function(){
const fsBtn=document.getElementById('fullscreenButton');
if(fsBtn){
  fsBtn.onclick=function(){
    const el=document.documentElement;
    if(!document.fullscreenElement&&!document.webkitFullscreenElement){
      if(el.requestFullscreen) el.requestFullscreen().catch(()=>document.body.classList.toggle('immersive'));
      else if(el.webkitRequestFullscreen) el.webkitRequestFullscreen();
      else document.body.classList.toggle('immersive');
    }else{
      if(document.exitFullscreen) document.exitFullscreen();
      else if(document.webkitExitFullscreen) document.webkitExitFullscreen();
      document.body.classList.remove('immersive');
    }
  };
  document.addEventListener('fullscreenchange',()=>{
    fsBtn.textContent=document.fullscreenElement?'✕':'⛶';
    if(!document.fullscreenElement) document.body.classList.remove('fs-kb-lift');
  });
}
const isMobile=()=>window.innerWidth<=820;
const closeSide=()=>{const sb=document.getElementById('sidebar');if(sb){sb.classList.remove('open');sb.classList.remove('show');}};
const p=document.getElementById('prompt');
const dropKb=()=>{document.body.classList.remove('fs-kb-lift');if(p&&document.activeElement===p) p.blur();};
document.addEventListener('click',(e)=>{
  if(!isMobile()) return;
  if(e.target.closest('#chatList .chat-item')||e.target.closest('#newChat')){dropKb();setTimeout(closeSide,80);}
  else if(e.target.closest('#sendButton')){setTimeout(dropKb,50);}
  else if((e.target.closest('#messages')||e.target.closest('header'))&&!e.target.closest('#menuButton')){dropKb();closeSide();}
  else if(e.target.closest('.workspace')&&!e.target.closest('#menuButton')&&!e.target.closest('.composer-wrap')){dropKb();closeSide();}
});
if(p){
  p.addEventListener('keydown',(e)=>{
    if(isMobile()&&e.key==='Enter'&&!e.shiftKey){e.stopImmediatePropagation();}
  },true);
}
if(window.visualViewport){
  let lastH=window.visualViewport.height;
  const syncViewport=()=>{
    if(!isMobile()) return;
    const vh=window.visualViewport.height;
    const h=Math.round(vh)+'px';
    document.documentElement.style.setProperty('--vvh',h);
    window.scrollTo(0,0);
    const inFs=!!(document.fullscreenElement||document.webkitFullscreenElement);
    if(vh > lastH + 80){
      dropKb();
    }else{
      const kbNotResized=inFs && (document.activeElement===p) && (vh >= window.screen.height * 0.82);
      document.body.classList.toggle('fs-kb-lift', kbNotResized);
    }
    lastH=vh;
    const msgs=document.getElementById('messages');
    if(msgs&&document.activeElement===p) setTimeout(()=>{msgs.scrollTop=msgs.scrollHeight;},60);
  };
  window.visualViewport.addEventListener('resize',syncViewport);
  window.visualViewport.addEventListener('scroll',syncViewport);
  if(p){
    p.addEventListener('focus',()=>setTimeout(syncViewport,150));
    p.addEventListener('blur',()=>{document.body.classList.remove('fs-kb-lift');setTimeout(syncViewport,120);});
  }
  syncViewport();
}
  const origFetch=window.fetch;
  window.fetch=function(url,opts){
    if(typeof url==='string'&&url==='/api/chat'&&opts&&typeof opts.body==='string'){
      try{
        const b=JSON.parse(opts.body);
        const sel=document.getElementById('agyModelSel');
        if(sel) b.agy_model=sel.value;
        opts=Object.assign({},opts,{body:JSON.stringify(b)});
      }catch(_){}
    }
    return origFetch.call(this,url,opts);
  };
  const mSel=document.getElementById('agyModelSel');
  if(mSel){
    const saved=localStorage.getItem('agy_selected_model');
    if(saved) mSel.value=saved;
    mSel.addEventListener('change',()=>localStorage.setItem('agy_selected_model',mSel.value));
  }
})();</script></body>"""),
                    ("</head>", "<style>:root{--vvh:100dvh;}.nav-item,.side-status,#archiveChats,#roleLibraryButton,#gameAssistantButton,#settingsButton,#archiveChat,#thinkingButton,#webButton,#computerButton,#permissionButton,#generationMode,#localModelsButton,#answerModeButton,#replyShortcuts{display:none!important;}.composer-tools{display:flex!important;align-items:center!important;justify-content:space-between!important;}.capability-controls{display:flex!important;align-items:center!important;gap:8px!important;}#attachButton{display:inline-flex!important;align-items:center!important;justify-content:center!important;padding:0!important;line-height:1!important;}.agy-select{border:1px solid rgba(100,116,139,.25);background:transparent;color:inherit;border-radius:999px;padding:4px 12px;font-size:13px;cursor:pointer;outline:none;}html,body,.shell,.workspace{height:var(--vvh,100dvh)!important;max-height:var(--vvh,100dvh)!important;overflow:hidden!important;}body.immersive .composer-foot{display:none!important;}body.fs-kb-lift .composer-wrap{padding-bottom:42dvh!important;transition:padding-bottom .15s ease;}@media(max-width:820px){.composer-wrap{padding-bottom:calc(6px + env(safe-area-inset-bottom))!important;}.composer-foot{display:none!important;}.composer{padding:8px 10px!important;}#prompt{font-size:16px!important;min-height:40px!important;}#attachButton,#sendButton,#stopButton{width:38px!important;height:38px!important;}.agy-select{font-size:12px!important;padding:4px 8px!important;max-width:165px!important;}.header-actions .icon-btn{min-width:36px!important;min-height:36px!important;}}</style></head>"),
                ]
                for old, new in replacements:
                    html_text = html_text.replace(old, new)
                return web.Response(status=up.status, text=html_text, content_type="text/html", charset="utf-8")

            resp = web.StreamResponse(status=up.status, headers=resp_headers)
            await resp.prepare(request)
            async for chunk in up.content.iter_chunked(8192):
                await resp.write(chunk)
            await resp.write_eof()
            return resp

async def handle_mcp(request: web.Request):
    # Support ?token=... or Authorization: Bearer ...
    auth_hdr = request.headers.get("Authorization", "")
    bearer = auth_hdr[7:].strip() if auth_hdr.lower().startswith("bearer ") else ""
    if not (is_authed(request) or bearer == STREAM_TOKEN):
        return web.json_response({"error": "Unauthorized"}, status=401)

    if request.method == "OPTIONS":
        return web.Response(status=204, headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type, Authorization, Mcp-Session-Id",
        })

    if request.method == "GET":
        return web.json_response({
            "name": "local-codex-mcp",
            "version": "1.0.0",
            "protocol": "mcp-streamable-http",
            "tools": [t["name"] for t in CLAUDE_TOOLS],
        })

    try:
        rpc = await request.json()
    except Exception:
        return web.json_response({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status=400)

    req_id = rpc.get("id")
    method = rpc.get("method", "")
    params = rpc.get("params") or {}
    cors = {"Access-Control-Allow-Origin": "*"}

    if method == "initialize":
        return web.json_response({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": params.get("protocolVersion") or "2025-03-26",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "local-codex-mcp", "version": "1.0.0"},
            },
        }, headers=cors)

    if method == "notifications/initialized" or method == "ping":
        if req_id is None:
            return web.Response(status=202, headers=cors)
        return web.json_response({"jsonrpc": "2.0", "id": req_id, "result": {}}, headers=cors)

    if method == "tools/list":
        mcp_tools = [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["input_schema"],
            }
            for t in CLAUDE_TOOLS
        ]
        return web.json_response({"jsonrpc": "2.0", "id": req_id, "result": {"tools": mcp_tools}}, headers=cors)

    if method == "tools/call":
        tname = params.get("name", "")
        targs = params.get("arguments") or {}
        result_text = await exec_claude_tool(tname, targs)
        return web.json_response({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": result_text}],
                "isError": result_text.startswith("工具执行失败") or result_text.startswith("未知工具"),
            },
        }, headers=cors)

    return web.json_response({
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }, headers=cors)

app = web.Application(client_max_size=100 * 1024 * 1024)
app.router.add_post("/__agy_login", handle_login)
app.router.add_route("*", "/mcp", handle_mcp)
app.router.add_get("/api/status", handle_status)
app.router.add_get("/api/chats", handle_chats)
app.router.add_get("/api/messages/{chat_id}", handle_messages)
app.router.add_post("/api/new", handle_new_chat)
app.router.add_post("/api/chat", handle_chat)
app.router.add_route("*", "/{tail:.*}", handle_proxy)

if __name__ == "__main__":
    port = int(os.environ.get("AGY_STREAM_PORT", "18960"))
    print(f"[agy-shell-proxy] http://127.0.0.1:{port} -> LS {LS_ADDR} + UI {UPSTREAM}", flush=True)
    web.run_app(app, host="127.0.0.1", port=port, print=None)
