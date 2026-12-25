# HoloPet Remote Wake-Up & PC Control Guide

Hướng dẫn kết nối an toàn để bạn có thể **đánh thức PC từ xa** và **ra lệnh cho Bloop mở Antigravity IDE / bật Claude Remote Control** khi ngồi ngoài.

## Kiến trúc 2 kênh bổ trợ
1. **Khi PC đang ngủ / tắt màn hình (Cloudflare Worker Relay + ESP32-S3):**
   - Điện thoại gửi `POST /command` tới Cloudflare Worker (`worker.js`).
   - Bo ESP32-S3 nối USB vào PC (luôn có nguồn USB Standby + Wi-Fi) tự poll `GET /esp32/poll` khi thấy PC offline → kích USB-HID Wake + Wake-on-LAN.
   - PC vừa sáng màn hình, `agent-server` tự chạy theo Task Scheduler → poll `GET /pc/poll` và chạy ngay tác vụ đi kèm (vd: mở `antigravity_ide` hoặc bật `claude remote-control`).

2. **Khi PC đã thức (Tailscale hoặc Cloudflare Tunnel `cloudflared`):**
   - Trên máy này đã có sẵn `Tailscale` và `cloudflared`.
   - Khuyến nghị: bật **Tailscale** trên PC + điện thoại → gọi thẳng `http://<tailscale-ip>:8765` (riêng tư 100%, không mở port router).
   - Luôn đặt `AGENT_API_TOKEN` trong `agent-server\.env` khi cho phép truy cập từ xa! Không có token thật
     (để trống hoặc để nguyên giá trị mẫu `replace-with-strong-random-token`) thì server chỉ nghe ở `127.0.0.1`
     và chỉ trả lời chính máy này, nên điện thoại/ESP32 sẽ không kết nối được.

## Triển khai Worker (chạy tay khi bạn sẵn sàng)
Chạy từ thư mục gốc của dự án:
```powershell
cd agent-server\remote_relay
npx wrangler kv namespace create RELAY_KV
npx wrangler secret put HOLOPET_RELAY_SECRET
npx wrangler deploy
```

## Tự khởi động `agent-server` cùng Windows
Chạy PowerShell với quyền user hiện tại, từ thư mục gốc của dự án:
```powershell
powershell -ExecutionPolicy Bypass -File .\agent-server\scripts\install_autostart.ps1
```
