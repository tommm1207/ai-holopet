"""Voice Enrollment & Speaker Verification (sherpa-onnx CAM++ neural ONNX + Resemblyzer + acoustic fallback)."""

from __future__ import annotations

import io
import math
import os
import struct
import wave
from pathlib import Path
from typing import Any

from voice_pipeline import pcm16_to_wav, wav_to_pcm16_16k_wav

DEFAULT_SPEAKER_MODEL_PATH = (
    Path(__file__).resolve().parent
    / "models"
    / "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
)
NEURAL_SPEAKER_BACKENDS = frozenset({"sherpa_onnx_campplus", "resemblyzer"})
SPEAKER_MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
    "speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"
)
SPEAKER_MODEL_SHA256 = "53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b"
_EXTRACTOR_CACHE: dict[str, Any] = {}

_TARGET_RATE = 16000
_NUM_MEL_BINS = 16
_NUM_MFCC = 12

# Precompute log-spaced center frequencies (85 Hz .. 7200 Hz) & Goertzel/DFT bins for N=256 FFT-like sub-frames
_FRAME_LEN = 256
_HOP_LEN = 160
_CENTER_FREQS = [85.0 * ((7200.0 / 85.0) ** (i / (_NUM_MEL_BINS - 1))) for i in range(_NUM_MEL_BINS)]
_DFT_K = [max(1, min(_FRAME_LEN // 2 - 1, int(round(f * _FRAME_LEN / _TARGET_RATE)))) for f in _CENTER_FREQS]
_HANN = [0.5 - 0.5 * math.cos(2.0 * math.pi * n / (_FRAME_LEN - 1)) for n in range(_FRAME_LEN)]
_COS_BASIS = [
    [math.cos(2.0 * math.pi * k * n / _FRAME_LEN) * _HANN[n] for n in range(_FRAME_LEN)]
    for k in _DFT_K
]
_SIN_BASIS = [
    [math.sin(2.0 * math.pi * k * n / _FRAME_LEN) * _HANN[n] for n in range(_FRAME_LEN)]
    for k in _DFT_K
]
_DCT_BASIS = [
    [math.cos(math.pi * c * (m + 0.5) / _NUM_MEL_BINS) for m in range(_NUM_MEL_BINS)]
    for c in range(_NUM_MFCC)
]


def _decode_mono_16k(audio_bytes: bytes) -> list[float]:
    if not audio_bytes:
        return []
    wav_raw = audio_bytes if audio_bytes[:4] == b"RIFF" else pcm16_to_wav(audio_bytes, sample_rate=_TARGET_RATE)
    wav_16k = wav_to_pcm16_16k_wav(wav_raw, target_rate=_TARGET_RATE)
    with wave.open(io.BytesIO(wav_16k), "rb") as wf:
        raw = wf.readframes(wf.getnframes())
    n = len(raw) // 2
    if n == 0:
        return []
    ints = struct.unpack(f"<{n}h", raw[: n * 2])
    return [v / 32768.0 for v in ints]


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(v * v for v in vec))
    if norm <= 1e-9:
        return [0.0 for _ in vec]
    return [v / norm for v in vec]


def _estimate_f0_hz(frame: list[float]) -> float:
    """Fast autocorrelation pitch estimate in [75 Hz .. 380 Hz]."""
    min_lag = _TARGET_RATE // 380  # ~42 samples
    max_lag = _TARGET_RATE // 75   # ~213 samples
    if len(frame) <= max_lag + 4:
        return 0.0
    best_lag = 0
    best_corr = 0.0
    zero_lag = sum(x * x for x in frame)
    if zero_lag <= 1e-6:
        return 0.0
    for lag in range(min_lag, min(max_lag, len(frame) - 8)):
        c = 0.0
        for i in range(len(frame) - lag):
            c += frame[i] * frame[i + lag]
        if c > best_corr:
            best_corr = c
            best_lag = lag
    if best_lag > 0 and (best_corr / zero_lag) > 0.35:
        return _TARGET_RATE / float(best_lag)
    return 0.0


def _resolve_model_path(model_path: str = "") -> Path:
    raw = (model_path or os.environ.get("SPEAKER_MODEL_PATH", "")).strip()
    return Path(raw) if raw else DEFAULT_SPEAKER_MODEL_PATH


def active_speaker_backend(model_path: str = "") -> str:
    """Return active speaker embedding backend identifier in priority order."""
    mpath = _resolve_model_path(model_path)
    if mpath.is_file():
        try:
            import numpy  # type: ignore  # noqa: F401
            import sherpa_onnx  # type: ignore  # noqa: F401

            return "sherpa_onnx_campplus"
        except Exception:
            pass
    try:
        import numpy  # type: ignore  # noqa: F401
        from resemblyzer import VoiceEncoder  # type: ignore  # noqa: F401

        return "resemblyzer"
    except Exception:
        pass
    return "acoustic_mfcc_f0"


def is_neural_backend(backend: str) -> bool:
    """Return True when the active speaker backend uses a neural embedding model."""
    return backend in NEURAL_SPEAKER_BACKENDS


def default_threshold_for_backend(backend: str) -> float:
    if backend == "sherpa_onnx_campplus":
        return 0.55
    if backend == "resemblyzer":
        return 0.75
    return 0.92


def resolve_speaker_threshold(backend: str, configured: float | None = None) -> float:
    """Return an effective threshold bounded safely for the active backend."""
    recommended = default_threshold_for_backend(backend)
    if configured is None:
        return recommended
    val = max(0.05, min(0.99, float(configured)))
    if not is_neural_backend(backend):
        return max(val, recommended)
    return val


def audio_duration_s(audio_bytes: bytes) -> float:
    """Return duration in seconds after decoding to 16 kHz mono PCM16."""
    try:
        samples = _decode_mono_16k(audio_bytes)
    except Exception:
        return 0.0
    return len(samples) / float(_TARGET_RATE)


def _get_sherpa_extractor(model_file: Path) -> Any:
    key = str(model_file.resolve())
    cached = _EXTRACTOR_CACHE.get(key)
    if cached is not None:
        return cached
    import sherpa_onnx  # type: ignore

    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=key,
        num_threads=2,
        debug=False,
        provider="cpu",
    )
    if not cfg.validate():
        raise RuntimeError(f"Invalid speaker model config: {key}")
    ext = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
    _EXTRACTOR_CACHE[key] = ext
    return ext


def extract_voiceprint(
    audio_bytes: bytes,
    model_path: str = "",
    require_neural: bool = False,
) -> tuple[list[float], str]:
    """Extract normalized speaker embedding (`sherpa-onnx` CAM++ ONNX, else Resemblyzer, else acoustic)."""
    samples = _decode_mono_16k(audio_bytes)
    if len(samples) < 400:
        raise ValueError("Audio clip quá ngắn để tạo mẫu giọng nói (cần >= 0.1s)")

    peak = max(abs(x) for x in samples)
    if peak < 1e-4:
        raise ValueError("Audio chỉ toàn im lặng, không nhận diện được giọng nói")
    rms_all = math.sqrt(sum(x * x for x in samples) / float(len(samples)))
    if rms_all < 5e-4:
        raise ValueError("Audio quá nhỏ hoặc im lặng, không trích xuất được giọng nói")

    # 1. Neural speaker embedding via sherpa-onnx 3D-Speaker CAM++ ONNX
    mpath = _resolve_model_path(model_path)
    if mpath.is_file():
        try:
            import numpy as np  # type: ignore

            extractor = _get_sherpa_extractor(mpath)
            stream = extractor.create_stream()
            wav_np = np.asarray(samples, dtype=np.float32)
            stream.accept_waveform(sample_rate=_TARGET_RATE, waveform=wav_np)
            stream.input_finished()
            if extractor.is_ready(stream):
                emb = extractor.compute(stream)
                return _l2_normalize([float(x) for x in emb]), "sherpa_onnx_campplus"
        except Exception:
            pass

    # 2. Optional neural speaker encoder when user installs resemblyzer
    try:
        import numpy as np  # type: ignore
        from resemblyzer import VoiceEncoder  # type: ignore

        encoder = getattr(extract_voiceprint, "_resemblyzer_enc", None)
        if encoder is None:
            encoder = VoiceEncoder()
            setattr(extract_voiceprint, "_resemblyzer_enc", encoder)
        wav_np = np.array(samples, dtype=np.float32)
        emb = encoder.embed_utterance(wav_np).tolist()
        return _l2_normalize([float(x) for x in emb]), "resemblyzer"
    except Exception:
        pass

    if require_neural:
        raise RuntimeError(
            "Thiếu model nhận diện giọng nói neural (CAM++ ONNX). "
            "Hãy chạy `python scripts/download_speaker_model.py` hoặc kiểm tra SPEAKER_MODEL_PATH."
        )

    rms_thresh = max(0.008, peak * 0.12)
    mfcc_frames: list[list[float]] = []
    f0_vals: list[float] = []
    centroids: list[float] = []
    zcrs: list[float] = []

    # Cap analyzed active frames to ~120 (~2s of speech) so latency stays < 25ms in pure Python
    for start in range(0, len(samples) - _FRAME_LEN + 1, _HOP_LEN):
        frame = samples[start : start + _FRAME_LEN]
        rms = math.sqrt(sum(x * x for x in frame) / _FRAME_LEN)
        if rms < rms_thresh:
            continue

        # 16 log-spectral bands via precomputed cosine/sine basis
        log_bands: list[float] = []
        spec_num = 0.0
        spec_den = 1e-9
        for b_idx in range(_NUM_MEL_BINS):
            cb = _COS_BASIS[b_idx]
            sb = _SIN_BASIS[b_idx]
            re_sum = 0.0
            im_sum = 0.0
            for n in range(_FRAME_LEN):
                xn = frame[n]
                re_sum += xn * cb[n]
                im_sum += xn * sb[n]
            mag = math.sqrt(re_sum * re_sum + im_sum * im_sum) + 1e-6
            log_bands.append(math.log(mag))
            spec_num += mag * _CENTER_FREQS[b_idx]
            spec_den += mag

        # 12-dim DCT MFCC
        mfcc = [sum(log_bands[m] * _DCT_BASIS[c][m] for m in range(_NUM_MEL_BINS)) for c in range(_NUM_MFCC)]
        mfcc_frames.append(mfcc)
        centroids.append((spec_num / spec_den) / 4000.0)

        crossings = sum(1 for i in range(1, _FRAME_LEN) if (frame[i - 1] >= 0) != (frame[i] >= 0))
        zcrs.append(crossings / float(_FRAME_LEN))

        f0 = _estimate_f0_hz(frame)
        if f0 > 0.0:
            f0_vals.append(f0 / 350.0)

        if len(mfcc_frames) >= 120:
            break

    if not mfcc_frames:
        raise ValueError("Không thu được đoạn tiếng nói đủ lớn để trích xuất giọng")

    n_fr = float(len(mfcc_frames))
    means = [sum(fr[c] for fr in mfcc_frames) / n_fr for c in range(_NUM_MFCC)]
    stds = [math.sqrt(sum((fr[c] - means[c]) ** 2 for fr in mfcc_frames) / n_fr) for c in range(_NUM_MFCC)]

    # Emphasize pitch F0 & spectral timbre balance (skip MFCC c0 energy offset in sensitivity weighting)
    f0_mean = (sum(f0_vals) / len(f0_vals)) if f0_vals else 0.0
    f0_std = (
        math.sqrt(sum((v - f0_mean) ** 2 for v in f0_vals) / len(f0_vals)) if len(f0_vals) > 1 else 0.0
    )
    cent_mean = sum(centroids) / len(centroids)
    zcr_mean = sum(zcrs) / len(zcrs)

    raw_vec = (
        [means[0] * 0.15]
        + [m * 0.55 for m in means[1:]]
        + [s * 0.45 for s in stds[1:]]
        + [f0_mean * 3.5, f0_std * 1.5, cent_mean * 2.5, zcr_mean * 2.0]
    )
    return _l2_normalize(raw_vec), "acoustic_mfcc_f0"


def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Compute cosine similarity in [-1.0 .. 1.0]."""
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na <= 1e-9 or nb <= 1e-9:
        return 0.0
    return max(-1.0, min(1.0, dot / (na * nb)))


def merge_voiceprints(existing: list[float] | None, count: int, new_vec: list[float]) -> list[float]:
    """Incrementally average existing owner embedding with a new enrollment sample."""
    if not existing or count <= 0 or len(existing) != len(new_vec):
        return _l2_normalize(new_vec)
    merged = [(existing[i] * count + new_vec[i]) / float(count + 1) for i in range(len(new_vec))]
    return _l2_normalize(merged)
