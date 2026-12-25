"""Configuration and environment loader for HoloPet V5 Agent Server."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

AGENT_SERVER_DIR = Path(__file__).resolve().parent
PROJECT_ROOT_DIR = AGENT_SERVER_DIR.parent
DEFAULT_ENV_PATH = AGENT_SERVER_DIR / ".env"
DEFAULT_DB_PATH = AGENT_SERVER_DIR / "data" / "holopet_memory.db"

# Tokens that only exist as documentation placeholders. They are treated as "no token configured"
# so that copying .env.example verbatim can never open the server to the LAN.
PLACEHOLDER_API_TOKENS = frozenset(
    {
        "replace-with-strong-random-token",
        "changeme",
        "change-me",
        "your-token-here",
    }
)


def normalize_api_token(raw: str | None) -> str:
    """Return the usable API token, or "" when it is blank or a known placeholder."""
    token = (raw or "").strip()
    if not token or token.lower() in PLACEHOLDER_API_TOKENS:
        return ""
    return token


def is_placeholder_api_token(raw: str | None) -> bool:
    token = (raw or "").strip()
    return bool(token) and token.lower() in PLACEHOLDER_API_TOKENS


def _default_workspace_dir() -> Path:
    """Project root on a dev PC; the server folder itself when it sits at a filesystem root (Docker /app)."""
    root = PROJECT_ROOT_DIR
    if root.parent == root:
        return AGENT_SERVER_DIR
    return root


# Folder this checkout lives in. Never a drive/filesystem root, so it is safe as an allowed workspace root.
PROJECT_WORKSPACE_DIR = _default_workspace_dir()


GEMINI_4_MODELS = (
    "gemini-4-hydrogen",
    "gemini-4-neon",
    "gemini-4-argon",
    "gemini-4-carbon",
    "gemini-3.8-flash",
)

GROQ_MODELS = (
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-20b",
    "openai/gpt-oss-120b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "minimaxai/minimax-m2.7",
)


def load_dotenv(env_path: Path = DEFAULT_ENV_PATH) -> None:
    """Load key=value pairs from .env without overriding explicit os.environ values."""
    if not env_path.exists():
        return
    try:
        lines = env_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    for raw_line in lines:
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and ((value[0] == value[-1] == '"') or (value[0] == value[-1] == "'")):
            value = value[1:-1]
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name, "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


AGY_MODELS: tuple[str, ...] = (
    "gemini-4-hydrogen-low",
    "gemini-4-hydrogen-medium",
    "gemini-4-hydrogen-high",
    "gemini-4-neon-low",
    "gemini-4-neon-medium",
    "gemini-4-neon-high",
    "gemini-4-carbon-low",
    "gemini-4-carbon-medium",
    "gemini-4-carbon-high",
    "gemini-pro-orchestrator-argon",
    "gemini-pro-orchestrator",
    "gemini-pro-orchestrator-neon",
    "claude-sonnet-5-5-low",
    "claude-opus-5-5-low",
)

CLAUDE_MODELS: tuple[str, ...] = (
    "claude-sonnet-4-6",
    "claude-opus-4-6",
    "claude-haiku-4-5-20251001",
    "claude-sonnet-4-5",
)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _env_csv(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def _env_json_dict(name: str) -> dict:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def normalize_origin(origin: str) -> str:
    """Canonical `scheme://host[:port]` (lower-case, no trailing slash) used for ALLOWED_ORIGINS matching."""
    return (origin or "").strip().rstrip("/").lower()


@dataclass
class AgentSettings:
    """Runtime settings for AI providers, SQLite memory, voice, and PC automation."""

    ai_provider_order: list[str] = field(
        default_factory=lambda: ["agy_runner", "claude_runner", "gemini", "groq", "cloudflare", "ollama"]
    )
    agy_cli_path: str = ""
    agy_model: str = "gemini-4-hydrogen-low"
    agy_timeout_s: float = 9.0

    claude_cli_path: str = ""
    claude_model: str = "claude-sonnet-4-6"
    claude_timeout_s: float = 14.0
    chat_budget_s: float = 25.0

    gemini_api_key: str = ""
    gemini_model: str = "gemini-4-hydrogen"
    gemini_thinking_level: str = "low"

    groq_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    groq_stt_model: str = "whisper-large-v3-turbo"

    cloudflare_account_id: str = ""
    cloudflare_api_token: str = ""
    cloudflare_model: str = "@cf/meta/llama-3.1-8b-instruct"

    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen2.5:3b"
    ollama_timeout_s: float = 45.0

    db_path: Path = DEFAULT_DB_PATH
    pc_automation_enabled: bool = True
    pc_automation_dry_run: bool = False
    default_workspace_dir: Path = field(default_factory=_default_workspace_dir)
    pc_mac_address: str = ""
    app_allowlist_overrides: dict[str, str] = field(default_factory=dict)
    # Per-app list of exact argument strings that /api/pc/launch may pass through (default: none).
    app_args_allowlist: dict[str, list[str]] = field(default_factory=dict)

    remote_relay_url: str = ""
    remote_relay_token: str = ""
    agent_api_token: str = ""
    # Extra browser origins (scheme://host[:port]) allowed to call the API cross-site. Same-origin always works.
    allowed_origins: list[str] = field(default_factory=list)
    voice_max_upload_bytes: int = 6 * 1024 * 1024
    local_whisper_model: str = "base"
    assistant_name: str = "Tomi"
    tts_provider: str = "auto"
    tts_voice: str = "vi-VN-HoaiMyNeural"
    vieneu_api_url: str = "http://127.0.0.1:8298"
    vieneu_api_key: str = ""
    vieneu_model: str = "vieneu-tts"
    vieneu_voice: str = "podcast_nu"
    vieneu_ref_audio: str = ""
    vieneu_ref_text: str = ""
    vieneu_timeout_s: float = 20.0
    speaker_verify_enabled: bool = False
    speaker_verify_threshold: float = 0.55
    speaker_model_path: str = ""

    @classmethod
    def from_env(cls, env_path: Path = DEFAULT_ENV_PATH) -> "AgentSettings":
        load_dotenv(env_path)
        default_order = "agy_runner,claude_runner,gemini,groq,cloudflare,ollama"
        order_raw = os.environ.get("AI_PROVIDER_ORDER", default_order)
        provider_order = [p.strip().lower() for p in order_raw.split(",") if p.strip()]
        if not provider_order:
            provider_order = ["agy_runner", "claude_runner", "gemini", "groq", "cloudflare", "ollama"]

        overrides: dict[str, str] = {}
        overrides_raw = os.environ.get("APP_ALLOWLIST_JSON", "").strip()
        if overrides_raw:
            try:
                parsed = json.loads(overrides_raw)
                if isinstance(parsed, dict):
                    overrides = {str(k).lower(): str(v) for k, v in parsed.items()}
            except json.JSONDecodeError:
                overrides = {}

        args_allowlist: dict[str, list[str]] = {}
        for app_key, allowed in _env_json_dict("APP_ARGS_ALLOWLIST_JSON").items():
            if isinstance(allowed, list):
                args_allowlist[str(app_key).strip().lower().replace(" ", "_")] = [str(a) for a in allowed]

        db_raw = os.environ.get("HOLOPET_DB_PATH", "").strip()
        ws_raw = os.environ.get("DEFAULT_WORKSPACE_DIR", "").strip()

        speaker_model_path = os.environ.get("SPEAKER_MODEL_PATH", "").strip()
        thresh_raw = os.environ.get("SPEAKER_VERIFY_THRESHOLD", "").strip()
        if thresh_raw:
            speaker_threshold = _env_float("SPEAKER_VERIFY_THRESHOLD", 0.55)
        else:
            from speaker_verify import active_speaker_backend, default_threshold_for_backend

            speaker_threshold = default_threshold_for_backend(active_speaker_backend(speaker_model_path))

        return cls(
            ai_provider_order=provider_order,
            agy_cli_path=os.environ.get("AGY_CLI_PATH", "").strip(),
            agy_model=os.environ.get("AGY_MODEL", "gemini-4-hydrogen-low").strip() or "gemini-4-hydrogen-low",
            agy_timeout_s=_env_float("AGY_TIMEOUT_S", 9.0),
            claude_cli_path=os.environ.get("CLAUDE_CLI_PATH", "").strip(),
            claude_model=os.environ.get("CLAUDE_MODEL", "claude-sonnet-4-6").strip() or "claude-sonnet-4-6",
            claude_timeout_s=_env_float("CLAUDE_TIMEOUT_S", 14.0),
            chat_budget_s=_env_float("CHAT_BUDGET_S", 25.0),
            gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
            gemini_model=os.environ.get("GEMINI_MODEL", "gemini-4-hydrogen").strip() or "gemini-4-hydrogen",
            gemini_thinking_level=os.environ.get("GEMINI_THINKING_LEVEL", "low").strip() or "low",
            groq_api_key=os.environ.get("GROQ_API_KEY", "").strip(),
            groq_model=os.environ.get("GROQ_MODEL", "qwen/qwen3.8-27b").strip() or "qwen/qwen3.8-27b",
            groq_stt_model=os.environ.get("GROQ_STT_MODEL", "whisper-large-v3-turbo").strip() or "whisper-large-v3-turbo",
            cloudflare_account_id=os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip(),
            cloudflare_api_token=os.environ.get("CLOUDFLARE_API_TOKEN", "").strip(),
            cloudflare_model=os.environ.get("CLOUDFLARE_MODEL", "@cf/meta/llama-3.1-8b-instruct").strip() or "@cf/meta/llama-3.1-8b-instruct",
            ollama_url=(os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434").strip() or "http://127.0.0.1:11434").rstrip("/"),
            ollama_model=os.environ.get("OLLAMA_MODEL", "qwen2.5:3b").strip() or "qwen2.5:3b",
            ollama_timeout_s=_env_float("OLLAMA_TIMEOUT_S", 45.0),
            db_path=Path(db_raw) if db_raw else DEFAULT_DB_PATH,
            pc_automation_enabled=_env_bool("PC_AUTOMATION_ENABLED", True),
            pc_automation_dry_run=_env_bool("PC_AUTOMATION_DRY_RUN", False),
            default_workspace_dir=Path(ws_raw) if ws_raw else _default_workspace_dir(),
            pc_mac_address=os.environ.get("PC_MAC_ADDRESS", "").strip(),
            app_allowlist_overrides=overrides,
            app_args_allowlist=args_allowlist,
            remote_relay_url=os.environ.get("REMOTE_RELAY_URL", "").strip().rstrip("/"),
            remote_relay_token=os.environ.get("REMOTE_RELAY_TOKEN", "").strip(),
            agent_api_token=os.environ.get("AGENT_API_TOKEN", "").strip(),
            allowed_origins=[normalize_origin(o) for o in _env_csv("ALLOWED_ORIGINS")],
            voice_max_upload_bytes=max(1024 * 1024, int(_env_float("VOICE_MAX_UPLOAD_MB", 6.0) * 1024 * 1024)),
            local_whisper_model=os.environ.get("LOCAL_WHISPER_MODEL", "base").strip() or "base",
            assistant_name=os.environ.get("ASSISTANT_NAME", "Tomi").strip() or "Tomi",
            tts_provider=os.environ.get("TTS_PROVIDER", "auto").strip().lower() or "auto",
            tts_voice=os.environ.get("TTS_VOICE", "vi-VN-HoaiMyNeural").strip() or "vi-VN-HoaiMyNeural",
            vieneu_api_url=os.environ.get("VIENEU_API_URL", "http://127.0.0.1:8298").strip().rstrip("/"),
            vieneu_api_key=os.environ.get("VIENEU_API_KEY", "").strip(),
            vieneu_model=os.environ.get("VIENEU_MODEL", "vieneu-tts").strip() or "vieneu-tts",
            vieneu_voice=os.environ.get("VIENEU_VOICE", "podcast_nu").strip() or "podcast_nu",
            vieneu_ref_audio=os.environ.get("VIENEU_REF_AUDIO", "").strip(),
            vieneu_ref_text=os.environ.get("VIENEU_REF_TEXT", "").strip(),
            vieneu_timeout_s=_env_float("VIENEU_TIMEOUT_S", 20.0),
            speaker_verify_enabled=_env_bool("SPEAKER_VERIFY_ENABLED", False),
            speaker_verify_threshold=speaker_threshold,
            speaker_model_path=speaker_model_path,
        )

    @property
    def effective_api_token(self) -> str:
        """API token actually enforced ("" = loopback-only mode). Placeholders never count as a token."""
        return normalize_api_token(self.agent_api_token)


def resolve_bind_host(settings: AgentSettings | None = None) -> str:
    """Listen on every interface only when a real API token protects the server; otherwise localhost only."""
    explicit = os.environ.get("HOST", "").strip()
    if explicit:
        return explicit
    cfg = settings or AgentSettings.from_env()
    return "0.0.0.0" if cfg.effective_api_token else "127.0.0.1"
