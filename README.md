# Antigravity Web Bridge

一套将本机 **Antigravity + Claude API + Codex CLI** 统一桥接到 Web 端与手机浏览器的完整方案，通过 **Cloudflare Tunnel** 暴露到自定义公网子域名，免登录官方账号、自带口令门禁、全美防封出口校验与移动端全屏/软键盘深度适配。

## 整体架构

```mermaid
flowchart LR
  Phone["手机 / 电脑浏览器"] -->|"HTTPS + 访问口令"| CF["Cloudflare Tunnel"]
  CF --> Proxy["server.py (127.0.0.1:18960)"]
  Proxy -->|"静态外壳 UI"| Shell["前端外壳 (127.0.0.1:17883)"]
  Proxy -->|"Gemini 4 (本机同步)"| LS["Antigravity LanguageServer RPC"]
  Proxy -->|"Claude 5.x/4.x"| US["US-Only 代理校验 -> Anthropic API"]
  Proxy -->|"Codex GPT-6"| Codex["本机 codex exec CLI"]
  Bridge["agy_openai_bridge.py (127.0.0.1:17882)"] -->|"OpenAI /v1/chat/completions"| LS
```

## 核心功能

1. **三阵营 22 模型统一切换（带性价比标注）**：
   - **Google Gemini 4（本机同步）**：`Neon Low / Medium / High`、`Pro High` —— 直连本机 Antigravity LanguageServer RPC，历史会话与新建会话与电脑端实时同步。
   - **Anthropic Claude（API 直连）**：`Haiku 5.5`、`Sonnet 5.5`、`Opus 5.5`、`Fable 5.2` 等全部 13 个模型。
   - **OpenAI Codex（本机 CLI）**：`GPT-6.1 Sol`、`GPT-6.2 Sol`、`GPT-6.2 Astra`、`GPT-6.1 Terra`、`GPT-6 Astra` —— 通过 UTF-8 stdin + `-o` 静默输出。
2. **Claude 全美出口防封环境**：
   - 强制锁定代理出口（`CLAUDE_US_PROXY` / `.claude_proxy`），禁止直连。
   - 每次调用前自动校验出口国家（5 分钟缓存），非 `US` 自动熔断拦截。
   - 仅发送标准 `anthropic-python/0.49.0` 请求头，不透传客户端 IP 与 Cookie。
3. **移动端与全屏深度适配**：
   - 顶部一键全屏按钮（`⛶`）+ PWA 添加到主屏幕无地址栏全屏。
   - `interactive-widget=resizes-content` + `visualViewport` 动态高度 + 全屏模式下软键盘自动抬升与一键回退。
   - 侧边栏抽屉自动收起、软键盘防误触换行、底部安全区适配。
4. **OpenAI 兼容接口**：
   - `agy_openai_bridge.py` 在 `http://127.0.0.1:17882/v1` 提供标准 `/v1/models` 和 `/v1/chat/completions`（支持流式 SSE）。

## 完整部署流程

### 1. 安装依赖
```bash
pip install -r requirements.txt
```

### 2. 配置本地密钥（均已被 `.gitignore` 排除，不会提交到 Git）
```powershell
# 访问口令（或设置环境变量 AGY_STREAM_TOKEN）
Set-Content -Path .stream_token -Value "你的访问口令" -NoNewline

# Anthropic API Key（或设置环境变量 ANTHROPIC_API_KEY）
Set-Content -Path .claude_api_key -Value "sk-ant-..." -NoNewline

# 美国代理出口（或设置环境变量 CLAUDE_US_PROXY，默认 http://127.0.0.1:7897）
Set-Content -Path .claude_proxy -Value "http://127.0.0.1:7897" -NoNewline
```

### 3. 配置 Cloudflare Tunnel 固定子域名
```powershell
cloudflared tunnel create agy-stream
cloudflared tunnel route dns agy-stream agy.your-domain.com
Copy-Item tunnel-config.example.yml tunnel-config.yml
# 编辑 tunnel-config.yml 填入你的 Tunnel ID、credentials-file 与 hostname
```

### 4. 一键启动全部服务
```powershell
.\start-all.ps1
```

启动后访问：
- 本机：`http://127.0.0.1:18960/?token=你的访问口令`
- 公网：`https://agy.your-domain.com/?token=你的访问口令`

## 目录说明

| 文件 | 说明 |
| :--- | :--- |
| `server.py` | 主代理服务：口令门禁、Antigravity 会话同步、Claude US 防封直连、Codex CLI 路由、移动端 UI 注入 |
| `agy_openai_bridge.py` | OpenAI 兼容接口桥接（`127.0.0.1:17882/v1`） |
| `start-all.ps1` | Windows 一键后台启动脚本 |
| `tunnel-config.example.yml` | Cloudflare Tunnel 脱敏配置模板 |
| `requirements.txt` | Python 依赖清单 |
| `.gitignore` | 自动排除 `.stream_token`、`.claude_api_key`、`.claude_proxy`、`tunnel-config.yml` |
