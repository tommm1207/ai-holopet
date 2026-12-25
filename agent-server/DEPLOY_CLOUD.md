# Triển khai AI HoloCore lên Cloud (không cần bật laptop làm server)

## Kiến trúc 2 chế độ
1. **Chế độ Local Runner (dùng quota gói Google AI Pro / Claude Pro qua `agy` & `claude` CLI):**
   - Chạy `open_web_studio.bat` trên PC Windows đang đăng nhập `agy` / `claude`.
   - `agy_runner` gọi `agy -p ... --sandbox --disable-slash-commands --model <gemini-4-hydrogen-low|gemini-4-neon-low|gemini-4-carbon-low|claude-sonnet-5-5-low>` bằng chính phiên Google AI Pro của bạn.
   - `claude_runner` gọi `claude -p ... --output-format stream-json --model <claude-sonnet-4-6|claude-opus-4-6>`.
   - Hỗ trợ đổi model trực tiếp qua field `model` trong `POST /api/agent/chat`.
2. **Chế độ Cloud 24/7 (Fly.io / Railway / Render / Cloud Run + Cloudflare Relay):**
   - ESP32 kết nối trực tiếp HTTPS (`port 443`) lên Cloud URL, không cần bật laptop.
   - Nếu vẫn muốn **dùng gói `agy` (Google AI Pro) / `claude` từ xa**, dựng một Docker container hoặc VPS nhẹ (ví dụ Fly.io Volume / Railway Volume / Oracle Free VM) đã login `agy` hoặc `claude`, hoặc cấu hình fallback sang `GEMINI_API_KEY` / `GROQ_API_KEY` / Cloudflare Workers AI.

## Bước 1 — Deploy Backend lên Cloud bằng `Dockerfile`
```bash
cd agent-server
docker build -t holocore-agent .
```
Biến môi trường tối thiểu trên Cloud:
- `AGENT_API_TOKEN`: chuỗi ngẫu nhiên bảo vệ toàn bộ `/api/*`, `/event`, `/ws`. Để trống hoặc để nguyên giá trị mẫu
  `replace-with-strong-random-token` = chưa có token: server chỉ trả lời chính máy đó (loopback).
- `ALLOWED_ORIGINS` (tuỳ chọn): nếu một trang web ở địa chỉ khác (ví dụ `https://pet.example.com`) gọi API này từ
  trình duyệt thì liệt kê origin của trang đó, cách nhau bằng dấu phẩy. Web Studio đi kèm server, ESP32 và `curl` không cần.
- `AI_PROVIDER_ORDER`: `gemini,groq,cloudflare` (hoặc thêm `agy_runner` nếu container có mount phiên `agy` / `claude`).
- `GEMINI_API_KEY` hoặc `GROQ_API_KEY`: khi chạy container không có phiên CLI tương tác.
- `PC_AUTOMATION_ENABLED=false` (khi chạy trên Cloud container không có desktop Windows).

Image này có sẵn `ffmpeg` (đổi giọng Edge-TTS sang WAV 16 kHz cho ESP32) nhưng **không** cài Node.js hay CLI `agy` / `claude`;
`.dockerignore` loại `.env`, `data/`, `models/` khỏi image nên secret và bộ nhớ SQLite không bị đóng gói theo.

## Bước 2 — Deploy Cloudflare Relay (`remote_relay/worker.js`)
> Worker **fail-closed**: bắt buộc đặt secret trước khi dùng, nếu thiếu sẽ trả HTTP `503`.
```bash
cd agent-server/remote_relay
npx wrangler secret put HOLOPET_RELAY_SECRET
npx wrangler deploy
```

## Bước 3 — Trỏ ESP32-S3 sang Cloud hoặc LAN
Trong `firmware/src/main.cpp`:
- Chạy Cloud HTTPS: đặt `AGENT_HOST = "your-app.fly.dev"`, `AGENT_PORT = 443`, `AGENT_API_TOKEN = "..."` (`aiClient.begin(...)` + `aiClient.setApiToken(...)` tự động bật TLS `beginSSL` khi `AGENT_PORT == 443`).
- Chạy LAN HTTP: đặt `AGENT_HOST = "192.168.1.x"`, `AGENT_PORT = 8765`, `AGENT_API_TOKEN = "..."`.
