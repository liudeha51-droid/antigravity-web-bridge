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

async def handle_health(request: web.Request):
    return web.json_response({"status": "ok"})

async def handle_models(request: web.Request):
    return web.json_response({
        "object": "list",
        "data": [{"id": MODEL_ID, "object": "model", "created": int(time.time()), "owned_by": "antigravity"}],
    })

async def handle_chat(request: web.Request):
    body = await request.json()
    messages = body.get("messages") or []
    stream = bool(body.get("stream", False))
    model = body.get("model") or MODEL_ID
    prompt = build_prompt(messages)
    cid = f"chatcmpl-{uuid.uuid4().hex[:16]}"
    created = int(time.time())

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
            reply = await ask_antigravity(prompt)
        except Exception as e:
            reply = f"[Antigravity 调用失败] {e}"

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
        reply = await ask_antigravity(prompt)
    except Exception as e:
        reply = f"[Antigravity 调用失败] {e}"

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
