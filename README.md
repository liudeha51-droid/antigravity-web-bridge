# Antigravity Web Bridge

将本机运行的 **Antigravity** 无缝桥接到 Web 端与手机浏览器（支持 Cloudflare Tunnel 公网访问），无需在手机端登录官方账号，仅使用自定义访问口令即可同步查看历史会话、新建会话并实时对话。

## 核心特性

- **原生会话同步**：直接对接本机 Antigravity LanguageServer RPC（`GetAllCascadeTrajectories` / `GetCascadeTrajectorySteps` / `StartCascade` / `SendUserCascadeMessage`），电脑端与手机端实时同步。
- **OpenAI 兼容桥接**：内置 `agy_openai_bridge.py`，可将本机 Antigravity 暴露为标准 `/v1/chat/completions` 接口（支持流式 SSE 与非流式）。
- **口令门禁保护**：通过 `.stream_token` 或环境变量 `AGY_STREAM_TOKEN` 控制访问，支持 URL `?token=...` 首次免密写入 30 天 Cookie。
- **移动端深度适配**：
  - 顶部一键全屏按钮 + PWA 全屏元标签
  - `visualViewport` + `interactive-widget=resizes-content` + 全屏软键盘自动抬升与回退
  - 侧边栏抽屉自动收起、软键盘防误触换行、底部安全区适配

## 快速启动

```bash
pip install -r requirements.txt

# 1. 设置访问口令（可选，不设则自动生成到 .stream_token）
export AGY_STREAM_TOKEN="your-secret-token"

# 2. 启动 Web 桥接代理（默认端口 18960）
python server.py

# 3. 可选：启动 OpenAI 兼容接口（默认端口 17882）
python agy_openai_bridge.py
```

## 通过 Cloudflare Tunnel 发布到公网

1. 复制 `tunnel-config.example.yml` 为 `tunnel-config.yml` 并填入你的 Tunnel ID 与域名。
2. 运行：
   ```bash
   cloudflared tunnel --config tunnel-config.yml run <your-tunnel-name>
   ```
