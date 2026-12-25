# Hướng dẫn chạy giọng nữ Podcast miễn phí với VieNeu-TTS + Tomi Wake Word

## 1. Kiến trúc giọng nói không tốn tiền TTS & chống "lỗ token"
1. **Lớp lọc từ khóa đánh thức `Tomi` (`extract_wake_command`):**
   - ESP32-S3 thu âm khi chạm giữ `TOUCH_PAD` (> 0.55s, không cần wake word) hoặc nghe rảnh tay (`handsfree`, `require_wake=true`).
   - Backend chuyển âm thanh thành chữ qua **Groq Whisper** (free tier) hoặc **faster-whisper** local.
   - Khi `require_wake=true`, backend chỉ chuyển tiếp sang LLM nếu có gọi tên **Tomi** (`Ê Tomi`, `Hi Tomi`, `Hello Tomi`, `Ní hảo Tomi`, `你好 Tomi`, `Tomi ơi`, kể cả phiên âm gần như `Tommy`/`Tô Mi`).
   - Mọi cuộc nói chuyện xung quanh không gọi tên **Tomi** sẽ dừng ngay ở bước STT → **tốn 0 token LLM**.
2. **Tổng hợp giọng nữ Podcast với VieNeu-TTS (mã nguồn mở Apache-2.0):**
   - Backend gọi `POST $VIENEU_API_URL/v1/audio/speech`, tự động chuyển WAV (`24kHz`/`48kHz`) sang **mono 16kHz PCM16 WAV** và stream trực tiếp về loa MAX98357A trên ESP32-S3 qua `GET /api/voice/audio/{clip_id}`.
   - Nếu server VieNeu-TTS chưa bật, hệ thống tự fallback sang `edge-tts` (`vi-VN-HoaiMyNeural`) mà không bị lỗi.

---

## 2. Cách bật VieNeu-TTS miễn phí trên máy của bạn

### Cách A — Chạy bằng Docker (khuyên dùng, mở sẵn `/v1/audio/speech` trên port `8298`)
```bash
git clone https://github.com/pnnbao97/VieNeu-TTS.git
cd VieNeu-TTS
# Máy có GPU NVIDIA:
docker compose -f docker/docker-compose.yml --profile api-gpu up -d
# Hoặc máy chỉ có CPU:
docker compose -f docker/docker-compose.yml --profile api-cpu up -d
```
*(Nếu `docker-compose` map cổng khác `8298`, sửa `VIENEU_API_URL=http://127.0.0.1:<port>` trong `agent-server/.env`.)*

### Cách B — Cài trực tiếp bằng Python (`pip install vieneu`)
```bash
pip install vieneu
```
Khi chạy trực tiếp trên Python hoặc server OpenAI-compatible `apps/openai_speech.py`, bạn có thể đưa đoạn thu mẫu **3–8 giây giọng nữ podcast bạn thích** vào `VIENEU_REF_AUDIO` + câu thoại tương ứng vào `VIENEU_REF_TEXT` trong `.env` để Tomi nói đúng chất giọng đó (hỗ trợ cả `[cười]`, `[thở dài]`).

---

## 3. Lệnh kiểm tra nhanh trên ESP32-S3
- **Chạm nhanh cảm ứng (`TOUCH_PAD`)**: vỗ đầu & đổi chế độ màn hình (3D Jellyfish / AI HoloCore / Tomi Matrix).
- **Chạm giữ cảm ứng (`> 0.55s`)**: tiếng bíp → nói chuyện trực tiếp với Tomi (Push-to-Talk, không cần gọi tên).
- **Rảnh tay (Hands-free)**: chỉ cần nói *"Ê Tomi..."* / *"Ní hảo Tomi..."* khi nghe thấy tiếng nói trên ngưỡng, không gọi `"Tomi"` sẽ tự bỏ qua (0 token). Gõ `handsfree` qua Serial CLI để bật/tắt nhanh chế độ rảnh tay.

---

## 4. Chỉ nghe giọng đã đăng ký (Voice Enrollment / Speaker Verification — Neural CAM++ ONNX)
1. **Đăng ký giọng của bạn (khuyên thu 2–3 mẫu, mỗi mẫu 2–5 giây):**
   - Trong **Web Studio (Tab 1)**: bấm **`🎙️ Đăng ký giọng (3s)`** 2–3 lần (nên thu >= 1.5s giọng tự nhiên trong môi trường thực tế để ổn định khi có nhiễu nền), sau đó bấm **`🧪 Thử nhận diện`** (`POST /api/voice/verify`, chạy kiểm tra neural thuần với **0 token LLM**) để kiểm tra điểm số ngay trên trình duyệt.
   - Hoặc qua API: `POST /api/voice/enroll` (yêu cầu mẫu >= 0.8s và kiểm tra khớp với mẫu chủ hiện tại nếu đã có profile; muốn đổi sang người khác hãy gọi `DELETE /api/voice/profile` trước), `POST /api/voice/verify`, `GET /api/voice/profile`, `DELETE /api/voice/profile`.
2. **Bật khóa nhận diện người nói trong `agent-server/.env`:**
   - Đặt `SPEAKER_VERIFY_ENABLED=true` và `SPEAKER_VERIFY_THRESHOLD=0.55` (ngưỡng khuyến nghị cho model neural `sherpa_onnx_campplus` — nên hiệu chỉnh lại trên micro INMP441 thật của ESP32 trong phòng của bạn; `default_threshold_for_backend` mặc định `0.55` cho CAM++, `0.75` cho `resemblyzer`, `0.92` cho acoustic).
   - Khi `SPEAKER_VERIFY_ENABLED=true`, hệ thống **fail-closed hoàn toàn**: nếu thiếu model neural (`speaker_neural_model_unavailable`), chưa đăng ký mẫu (`voice_profile_not_enrolled`), thiếu audio (`speaker_audio_required`), hoặc điểm dưới ngưỡng (`speaker_mismatch`) thì đều bị chặn trước STT/LLM (**0 token**, không bao giờ hạ cấp sang MFCC để mở cổng, client cũng không thể vượt qua bằng `?verify_speaker=false`).
3. **Model Neural tích hợp & Script tải cho máy clone mới:**
   - `.venv` đã cài sẵn `sherpa-onnx` + `numpy` cùng model **3D-Speaker CAM++ 192 chiều** (`3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx`) tại `agent-server/models/` (`active_backend: "sherpa_onnx_campplus"`).
   - Trên máy clone mới (vì `agent-server/models/` nằm trong `.gitignore`), chạy một lệnh để tải và kiểm tra SHA256:
     ```bash
     cd agent-server
     uv run python scripts/download_speaker_model.py
     ```
   - Có thể đổi đường dẫn model bằng biến `SPEAKER_MODEL_PATH` trong `.env`.
