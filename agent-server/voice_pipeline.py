"""Voice Pipeline: Tomi Wake-Phrase Gate, STT (Groq/Local), VieNeu-TTS + Edge-TTS, and 16kHz WAV Resampling."""

from __future__ import annotations

import asyncio
import io
import math
import re
import shutil
import struct
import subprocess
import threading
import time
import unicodedata
import wave
from typing import Any

import httpx

from config import AgentSettings
from llm_providers import ProviderRouter


def normalize_wake_text(text: str) -> str:
    """Normalize Chinese/Vietnamese/English text to plain ASCII tokens for wake matching."""
    prepared = (text or "").replace("你好", " ni hao ").replace("đ", "d").replace("Đ", "D")
    nfd = unicodedata.normalize("NFD", prepared.lower())
    stripped = "".join(ch for ch in nfd if unicodedata.category(ch) != "Mn")
    cleaned = re.sub(r"[^a-z0-9\s]+", " ", stripped)
    return re.sub(r"\s+", " ", cleaned).strip()


def _assistant_alias_tuples(assistant_name: str) -> list[tuple[str, ...]]:
    base = normalize_wake_text(assistant_name or "Tomi")
    aliases: list[tuple[str, ...]] = [
        ("tomi",),
        ("tommy",),
        ("tomy",),
        ("to", "mi"),
        ("tom", "mi"),
        ("tom", "my"),
        ("to", "my"),
    ]
    if base:
        parts = tuple(base.split())
        if parts and parts not in aliases:
            aliases.insert(0, parts)
    return aliases


def extract_wake_command(transcript: str, assistant_name: str = "Tomi") -> tuple[bool, str]:
    """Check whether transcript calls the assistant name (`Tomi`) and strip the wake prefix.

    Prevents casual background speech from hitting the LLM and wasting tokens.
    """
    orig = (transcript or "").strip()
    if not orig:
        return (False, "")

    prepared = re.sub(r"(你好)", r" \1 ", orig)
    spans = list(re.finditer(r"[^\s,.!?;:\"'()\[\]{}]+", prepared))
    if not spans:
        return (False, "")

    flat: list[tuple[int, int, str]] = []
    for m in spans:
        raw_tok = m.group(0)
        if raw_tok == "你好":
            flat.append((m.start(), m.end(), "ni"))
            flat.append((m.start(), m.end(), "hao"))
            continue
        norm_tok = normalize_wake_text(raw_tok)
        for sub in norm_tok.split():
            flat.append((m.start(), m.end(), sub))

    if not flat:
        return (False, "")

    words = [item[2] for item in flat]
    aliases = _assistant_alias_tuples(assistant_name)
    greetings = {"e", "eh", "hey", "hi", "hello", "helo", "alo", "chao", "ni", "hao", "xin", "oi", "nay"}
    honorifics = {"em", "be", "ban"}
    vocatives = {"oi", "a", "ne", "nha", "nhe", "hen", "o"}

    matched_end_idx: int | None = None
    max_scan = min(len(words), 6)
    for idx in range(max_scan):
        matched_alias: tuple[str, ...] | None = None
        for alias in aliases:
            alen = len(alias)
            if idx + alen <= len(words) and tuple(words[idx : idx + alen]) == alias:
                matched_alias = alias
                break
        if matched_alias is None:
            continue

        alias_end = idx + len(matched_alias)
        has_greeting = idx > 0 and all(w in (greetings | honorifics) for w in words[:idx])
        has_vocative = alias_end < len(words) and words[alias_end] in vocatives
        if idx == 0 or has_greeting or has_vocative:
            matched_end_idx = alias_end + (1 if has_vocative else 0)
            break

    if matched_end_idx is None:
        return (False, "")

    if matched_end_idx >= len(flat):
        return (True, f"Chào {assistant_name or 'Tomi'}!")

    cut_pos = flat[matched_end_idx][0]
    remainder = prepared[cut_pos:].strip(" \t\r\n,.!?;:-–—\"'")
    if not remainder:
        return (True, f"Chào {assistant_name or 'Tomi'}!")
    return (True, remainder)


def strip_markdown_for_speech(text: str) -> str:
    """Clean markdown formatting so TTS reads smoothly in conversational podcast style."""
    clean = re.sub(r"```.*?```", " ", text or "", flags=re.DOTALL)
    clean = re.sub(r"`([^`]*)`", r"\1", clean)
    clean = re.sub(r"[*_#~>|]+", " ", clean)
    return re.sub(r"\s+", " ", clean).strip()


def pcm16_to_wav(pcm_bytes: bytes, sample_rate: int = 16000, channels: int = 1) -> bytes:
    """Wrap raw 16-bit signed PCM into a standard WAV container."""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm_bytes)
    return buf.getvalue()


def wav_info(wav_bytes: bytes) -> dict[str, Any]:
    """Inspect duration and sample metadata of WAV bytes."""
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        frames = wf.getnframes()
        rate = wf.getframerate()
        return {
            "channels": wf.getnchannels(),
            "sample_width": wf.getsampwidth(),
            "sample_rate": rate,
            "frames": frames,
            "duration_sec": round(frames / float(rate or 16000), 3),
        }


def wav_to_pcm16_16k_wav(audio_bytes: bytes, target_rate: int = 16000) -> bytes:
    """Decode any PCM WAV (8/16/24/32-bit, mono/stereo, 16-48kHz) -> mono 16kHz PCM16 WAV."""
    with wave.open(io.BytesIO(audio_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        in_rate = wf.getframerate() or target_rate
        raw = wf.readframes(wf.getnframes())

    if sampwidth not in {1, 2, 3, 4} or channels < 1:
        return generate_chime_wav()

    if channels == 1 and sampwidth == 2 and in_rate == target_rate:
        return audio_bytes

    frame_bytes = channels * sampwidth
    total_frames = len(raw) // frame_bytes
    if total_frames == 0:
        return generate_chime_wav()

    mono: list[int] = [0] * total_frames
    if sampwidth == 2:
        fmt = f"<{total_frames * channels}h"
        vals = struct.unpack(fmt, raw[: total_frames * frame_bytes])
        if channels == 1:
            mono = list(vals)
        else:
            for i in range(total_frames):
                base = i * channels
                mono[i] = sum(vals[base : base + channels]) // channels
    else:
        for i in range(total_frames):
            acc = 0
            for ch in range(channels):
                off = (i * channels + ch) * sampwidth
                chunk = raw[off : off + sampwidth]
                if sampwidth == 1:
                    val = (chunk[0] - 128) << 8
                elif sampwidth == 3:
                    val = int.from_bytes(chunk, "little", signed=True) >> 8
                else:
                    val = struct.unpack("<i", chunk)[0] >> 16
                acc += val
            mono[i] = acc // channels

    if in_rate == target_rate:
        resampled = mono
    else:
        out_len = max(1, int(round(total_frames * target_rate / float(in_rate))))
        ratio = in_rate / float(target_rate)
        resampled = [0] * out_len
        last_idx = total_frames - 1
        for i in range(out_len):
            pos = i * ratio
            idx = int(pos)
            frac = pos - idx
            s0 = mono[min(idx, last_idx)]
            s1 = mono[min(idx + 1, last_idx)]
            resampled[i] = max(-32768, min(32767, int(s0 + (s1 - s0) * frac)))

    pcm_out = struct.pack(f"<{len(resampled)}h", *resampled)
    return pcm16_to_wav(pcm_out, sample_rate=target_rate, channels=1)


def audio_to_wav16k(audio_bytes: bytes, media_type: str = "audio/wav") -> bytes:
    """Normalize WAV or compressed audio bytes (via ffmpeg if installed) into 16kHz mono PCM16 WAV."""
    if not audio_bytes:
        return generate_chime_wav()
    if audio_bytes[:4] == b"RIFF" or media_type == "audio/wav":
        try:
            return wav_to_pcm16_16k_wav(audio_bytes, target_rate=16000)
        except Exception:
            return generate_chime_wav()

    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg:
        try:
            proc = subprocess.run(
                [ffmpeg, "-hide_banner", "-loglevel", "error", "-i", "pipe:0", "-f", "wav", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le", "pipe:1"],
                input=audio_bytes,
                capture_output=True,
                timeout=15,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout[:4] == b"RIFF":
                return proc.stdout
        except Exception:
            pass
    return generate_chime_wav()


def generate_chime_wav(freq_hz: float = 660.0, duration_ms: int = 140, sample_rate: int = 16000) -> bytes:
    """Generate a tiny fallback WAV chime when external TTS binaries are absent."""
    n = max(1, (sample_rate * duration_ms) // 1000)
    frames = bytearray()
    for i in range(n):
        env = min(1.0, i / 32.0, (n - i) / 32.0)
        sample = int(32767 * 0.2 * env * math.sin(2.0 * math.pi * freq_hz * i / sample_rate))
        frames.extend(struct.pack("<h", sample))
    return pcm16_to_wav(bytes(frames), sample_rate=sample_rate, channels=1)


class VoicePipeline:
    """Speech-to-Text, Tomi Wake-Phrase Gate, and VieNeu-TTS / Edge-TTS Coordinator."""

    def __init__(
        self,
        router: ProviderRouter,
        tts_voice: str = "vi-VN-HoaiMyNeural",
        settings: AgentSettings | None = None,
    ) -> None:
        self.router = router
        self.settings = settings
        self.tts_voice = (settings.tts_voice if settings else tts_voice) or "vi-VN-HoaiMyNeural"
        self.tts_provider = (settings.tts_provider if settings else "auto").strip().lower() or "auto"
        self.vieneu_api_url = (settings.vieneu_api_url if settings else "").strip().rstrip("/")
        self.vieneu_api_key = (settings.vieneu_api_key if settings else "").strip()
        self.vieneu_model = (settings.vieneu_model if settings else "vieneu-tts").strip() or "vieneu-tts"
        self.vieneu_voice = (settings.vieneu_voice if settings else "podcast_nu").strip() or "podcast_nu"
        self.vieneu_ref_audio = (settings.vieneu_ref_audio if settings else "").strip()
        self.vieneu_ref_text = (settings.vieneu_ref_text if settings else "").strip()
        self.vieneu_timeout_s = float(settings.vieneu_timeout_s) if settings else 20.0
        self._vieneu_sdk: Any = None
        # Local faster-whisper fallback: model size from LOCAL_WHISPER_MODEL, loaded once and reused
        self.local_whisper_model = (getattr(settings, "local_whisper_model", "") or "base").strip() or "base"
        self._whisper_model: Any = None
        self._whisper_lock = threading.Lock()

    def _get_local_whisper(self, whisper_module: Any) -> Any:
        """Load the local faster-whisper model on first use (worker thread) and keep it for later calls."""
        with self._whisper_lock:
            if self._whisper_model is None:
                self._whisper_model = whisper_module.WhisperModel(
                    self.local_whisper_model, device="cpu", compute_type="int8"
                )
            return self._whisper_model

    async def transcribe(
        self,
        audio_bytes: bytes,
        filename: str = "voice.wav",
        language: str = "vi",
        timeout_cap_s: float | None = None,
    ) -> tuple[str, str]:
        """Return (transcript, stt_provider)."""
        if not audio_bytes:
            return "", "empty"

        t0 = time.perf_counter()
        payload = audio_bytes if audio_bytes[:4] == b"RIFF" else pcm16_to_wav(audio_bytes)

        # 1. Groq Whisper Large v3 Turbo (free tier, multi-lingual Vietnamese + English + Ni Hao)
        if self.router.groq.configured:
            rem = 10.0 if timeout_cap_s is None else max(0.5, float(timeout_cap_s) - (time.perf_counter() - t0))
            try:
                text = await self.router.groq.transcribe_audio(
                    payload, filename=filename, language=language, timeout_s=min(10.0, rem)
                )
                if text:
                    return text, "groq_whisper"
            except Exception:
                pass

        # 2. Optional local faster-whisper
        try:
            import faster_whisper  # type: ignore  # noqa: F401

            def _run_local() -> str:
                model = self._get_local_whisper(faster_whisper)
                segments, _ = model.transcribe(io.BytesIO(payload), language=language)
                return " ".join(seg.text.strip() for seg in segments).strip()

            rem = None if timeout_cap_s is None else max(0.2, float(timeout_cap_s) - (time.perf_counter() - t0))
            coro = asyncio.to_thread(_run_local)
            text = await (asyncio.wait_for(coro, timeout=rem) if rem is not None else coro)
            if text:
                return text, "faster_whisper_local"
        except Exception:
            pass

        return "", "unavailable"

    async def _synthesize_vieneu_http(
        self, spoken_text: str, timeout_cap_s: float | None = None
    ) -> tuple[bytes, str] | None:
        if not self.vieneu_api_url:
            return None
        headers = {"Content-Type": "application/json"}
        if self.vieneu_api_key:
            headers["Authorization"] = f"Bearer {self.vieneu_api_key}"
        payload: dict[str, Any] = {
            "model": self.vieneu_model,
            "input": spoken_text,
            "voice": self.vieneu_voice,
            "response_format": "wav",
        }
        eff = (
            self.vieneu_timeout_s
            if timeout_cap_s is None
            else max(0.5, min(self.vieneu_timeout_s, float(timeout_cap_s)))
        )
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(eff, connect=min(1.5, eff))) as client:
                resp = await client.post(f"{self.vieneu_api_url}/v1/audio/speech", headers=headers, json=payload)
                resp.raise_for_status()
                data = resp.content
                if data:
                    mime = resp.headers.get("content-type", "audio/wav").split(";")[0].strip() or "audio/wav"
                    return data, mime
        except Exception:
            return None
        return None

    def _synthesize_vieneu_sdk_sync(self, spoken_text: str) -> bytes | None:
        try:
            from vieneu import Vieneu  # type: ignore
        except Exception:
            return None
        try:
            if self._vieneu_sdk is None:
                self._vieneu_sdk = Vieneu()
            kwargs: dict[str, Any] = {"text": spoken_text}
            if self.vieneu_ref_audio:
                kwargs["ref_audio"] = self.vieneu_ref_audio
                if self.vieneu_ref_text:
                    kwargs["ref_text"] = self.vieneu_ref_text
            audio = self._vieneu_sdk.infer(**kwargs)
            buf = io.BytesIO()
            self._vieneu_sdk.save(audio, buf)
            raw = buf.getvalue()
            return raw if raw else None
        except Exception:
            return None

    async def synthesize(
        self,
        text: str,
        target_format: str = "auto",
        timeout_cap_s: float | None = None,
    ) -> tuple[bytes, str, str]:
        """Return (audio_bytes, media_type, tts_provider)."""
        t0 = time.perf_counter()
        spoken = strip_markdown_for_speech(text)
        if not spoken:
            return generate_chime_wav(), "audio/wav", "fallback_chime"

        def _rem() -> float | None:
            if timeout_cap_s is None:
                return None
            return float(timeout_cap_s) - (time.perf_counter() - t0)

        # 1. VieNeu-TTS (OpenAI-compatible local server OR in-process SDK)
        if self.tts_provider in {"auto", "vieneu"}:
            rem = _rem()
            if rem is None or rem > 0.5:
                http_out = await self._synthesize_vieneu_http(spoken, timeout_cap_s=rem)
                if http_out is not None:
                    raw_bytes, mime = http_out
                    if target_format == "wav16k":
                        return await asyncio.to_thread(audio_to_wav16k, raw_bytes, mime), "audio/wav", "vieneu_http"
                    return raw_bytes, mime, "vieneu_http"

            rem = _rem()
            if rem is None or rem > 0.5:
                try:
                    sdk_coro = asyncio.to_thread(self._synthesize_vieneu_sdk_sync, spoken)
                    sdk_wav = await (asyncio.wait_for(sdk_coro, timeout=rem) if rem is not None else sdk_coro)
                except Exception:
                    sdk_wav = None
                if sdk_wav is not None:
                    if target_format == "wav16k":
                        return await asyncio.to_thread(audio_to_wav16k, sdk_wav, "audio/wav"), "audio/wav", "vieneu_sdk"
                    return sdk_wav, "audio/wav", "vieneu_sdk"

        # 2. Microsoft Edge-TTS fallback (always free)
        rem = _rem()
        if rem is None or rem > 0.5:
            try:
                import edge_tts  # type: ignore

                async def _edge_collect() -> bytes:
                    comm = edge_tts.Communicate(spoken, self.tts_voice)
                    out = bytearray()
                    async for chunk in comm.stream():
                        if chunk["type"] == "audio":
                            out.extend(chunk["data"])
                    return bytes(out)

                raw_mp3 = await (asyncio.wait_for(_edge_collect(), timeout=rem) if rem is not None else _edge_collect())
                if raw_mp3:
                    if target_format == "wav16k":
                        wav_out = await asyncio.to_thread(audio_to_wav16k, raw_mp3, "audio/mpeg")  # ffmpeg: off the event loop
                        prov = "edge_tts_wav16k" if len(wav_out) > 4800 else "fallback_chime"
                        return wav_out, "audio/wav", prov
                    return raw_mp3, "audio/mpeg", "edge_tts"
            except Exception:
                pass

        return generate_chime_wav(), "audio/wav", "fallback_chime"
