FROM python:3.11-slim

WORKDIR /app

# System packages: CA certificates + curl for the HTTPS provider APIs, and ffmpeg, which turns MP3 speech
# from Edge-TTS (or any other non-WAV audio) into the 16 kHz WAV the ESP32 plays.
# Node.js and the agy / claude runner CLIs are NOT installed in this image: in a container use the
# API-key providers (AI_PROVIDER_ORDER=gemini,groq,cloudflare).
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates curl ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
RUN pip install --no-cache-dir .

COPY . .

ENV HOST=0.0.0.0
ENV PORT=8765
ENV PC_AUTOMATION_ENABLED=false
ENV HOLOPET_DB_PATH=/data/holocore.db

VOLUME ["/data"]
EXPOSE 8765

CMD ["sh", "-c", "uvicorn app:app --host ${HOST:-0.0.0.0} --port ${PORT:-8765}"]
