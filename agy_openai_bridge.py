import asyncio
import json
import os
import time
import uuid
from aiohttp import web, ClientSession

LS_ADDR = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "localhost:5387")
LS_TOKEN = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "")
MODEL_ID = "qwen3.8-deepsea-media-q4"

async def ls_rpc(method: str, payload: dict) -> dict:
    url = f"http://{LS_ADDR}/exa.language_server_pb.LanguageServerService/{method}"
    headers = {
        "Content-Type": "application/json",
        "x-codeium-csrf-token": LS_TOKEN,
    }
    async with ClientSession() as session:
        async with session.post(url, headers=headers, json=payload, timeout=120) as resp:
            text = await resp.text()
            if resp.status >= 400:
                raise RuntimeError(f"RPC {method} HTTP {resp.status}: {text[:300]}")
            return json.loads(text) if text.strip() else {}

def build_prompt(messages: list) -> str:
    parts = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if isinstance(content, list):
            content = "\n".join(
                c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text"
            )
        if not str(content).strip():
            continue
        if role == "system":
            parts.append(f"[System]\n{content}")
        elif role == "assistant":
            parts.append(f"[Assistant]\n{content}")
        else:
            parts.append(f"[User]\n{content}")
    return "\n\n".join(parts)

async def ask_antigravity(prompt: str) -> str:
    # Run via local agy CLI in print mode (uses existing local Antigravity login, zero extra auth)
    proc = await asyncio.create_subprocess_exec(
        "agy", "-p", "--output-format", "text", prompt,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    out = stdout.decode("utf-8", errors="replace").strip()
    if out:
        return out
    err = stderr.decode("utf-8", errors="replace").strip()
    raise RuntimeError(err or f"agy exited with {proc.returncode}")

CLAUDE_MODELS = [
    "claude-haiku-5-5",
    "claude-sonnet-5-5",
    "claude-opus-5-5",
    "claude-fable-5-2",
]
CLAUDE_KEY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".claude_api_key")
CLAUDE_PROXY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".claude_proxy")

def get_claude_key() -> str:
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

async def ask_claude_api(model: str, messages: list) -> str:
    api_key = get_claude_key()
    if not api_key:
        raise RuntimeError("未配置 .claude_api_key 或 ANTHROPIC_API_KEY")
    proxy = get_claude_proxy()
    sys_parts = []
    chat_msgs = []
    for m in messages:
        role = m.get("role", "user")
        content = m.get("content", "")
        if isinstance(content, list):
            content = "\n".join(c.get("text", "") for c in content if isinstance(c, dict) and c.get("type") == "text")
        content = str(content).strip()
        if not content:
            continue
        if role == "system":
            sys_parts.append(content)
        else:
            chat_msgs.append({"role": "assistant" if role == "assistant" else "user", "content": content})
    if not chat_msgs:
        chat_msgs = [{"role": "user", "content": "Hello"}]
    payload = {"model": model, "max_tokens": 4096, "messages": chat_msgs}
    if sys_parts:
        payload["system"] = "\n\n".join(sys_parts)
    headers = {
        "x-api-key": api_key,
        "anthropic-version": "2023-06-01",
        "content-type": "application/json",
        "user-agent": "anthropic-python/0.49.0",
    }
    async with ClientSession(trust_env=False) as session:
        async with session.post("https://api.anthropic.com/v1/messages", headers=headers, json=payload, proxy=proxy, timeout=120) as resp:
            raw = await resp.text()
            if resp.status >= 400:
                raise RuntimeError(f"Anthropic HTTP {resp.status}: {raw[:300]}")
            data = json.loads(raw)
            return "\n".join(b.get("text", "") for b in (data.get("content") or []) if b.get("type") == "text").strip()

async def handle_health(request: web.Request):
    return web.json_response({"status": "ok"})

async def handle_models(request: web.Request):
    now = int(time.time())
    items = [{"id": MODEL_ID, "object": "model", "created": now, "owned_by": "antigravity"}]
    for cm in CLAUDE_MODELS:
        items.append({"id": cm, "object": "model", "created": now, "owned_by": "anthropic"})
    return web.json_response({"object": "list", "data": items})

async def handle_chat(request: web.Request):
    body = await request.json()
    messages = body.get("messages") or []
    stream = bool(body.get("stream", False))
    model = body.get("model") or MODEL_ID
    prompt = build_prompt(messages)
    cid = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    created = int(time.time())

    async def get_reply():
        if model.startswith("claude-"):
            return await ask_claude_api(model, messages)
        return await ask_antigravity(prompt)

    if stream:
        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream; charset=utf-8",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
        await resp.prepare(request)
        try:
            reply = await get_reply()
        except Exception as e:
            reply = f"[调用失败] {e}"

        chunk = {
            "id": cid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {"role": "assistant", "content": reply}, "finish_reason": None}],
        }
        await resp.write(f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8"))
        done = {
            "id": cid,
            "object": "chat.completion.chunk",
            "created": created,
            "model": model,
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
        }
        await resp.write(f"data: {json.dumps(done, ensure_ascii=False)}\n\n".encode("utf-8"))
        await resp.write(b"data: [DONE]\n\n")
        await resp.write_eof()
        return resp

    try:
        reply = await get_reply()
    except Exception as e:
        reply = f"[调用失败] {e}"

    return web.json_response({
        "id": cid,
        "object": "chat.completion",
        "created": created,
        "model": model,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": reply},
            "finish_reason": "stop",
        }],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    })

app = web.Application(client_max_size=50 * 1024 * 1024)
app.router.add_get("/health", handle_health)
app.router.add_get("/v1/models", handle_models)
app.router.add_post("/v1/chat/completions", handle_chat)

if __name__ == "__main__":
    port = int(os.environ.get("AGY_BRIDGE_PORT", "17882"))
    print(f"[agy-openai-bridge] Listening on http://127.0.0.1:{port}", flush=True)
    web.run_app(app, host="127.0.0.1", port=port, print=None)
