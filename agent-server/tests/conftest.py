"""Pytest session bootstrap: isolated SQLite DB, no credentials, no real providers, no network.

Everything here runs before the test modules import `app`, so the suite behaves the same on every
machine whatever the developer has in the shell environment or in agent-server/.env.
"""

from __future__ import annotations

import atexit
import os
import shutil
import socket
import sys
import tempfile
from pathlib import Path

import pytest

SERVER_DIR = Path(__file__).resolve().parent.parent
if str(SERVER_DIR) not in sys.path:
    sys.path.insert(0, str(SERVER_DIR))

_PYTEST_TMP_DIR = tempfile.mkdtemp(prefix="holopet_pytest_")
atexit.register(shutil.rmtree, _PYTEST_TMP_DIR, ignore_errors=True)
os.environ["HOLOPET_DB_PATH"] = os.path.join(_PYTEST_TMP_DIR, "holopet_pytest.db")
os.environ["AI_PROVIDER_ORDER"] = "ollama"
os.environ["OLLAMA_URL"] = "http://127.0.0.1:1"
os.environ["PC_AUTOMATION_DRY_RUN"] = "true"
os.environ["SPEAKER_VERIFY_ENABLED"] = "false"
os.environ["VIENEU_API_URL"] = "http://127.0.0.1:1"

# Credentials, tokens and machine-specific settings never leak into a test run.
for _name in (
    "AGENT_API_TOKEN",
    "ALLOWED_ORIGINS",
    "GEMINI_API_KEY",
    "GROQ_API_KEY",
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_API_TOKEN",
    "VIENEU_API_KEY",
    "REMOTE_RELAY_URL",
    "REMOTE_RELAY_TOKEN",
    "AGY_CLI_PATH",
    "CLAUDE_CLI_PATH",
    "PC_MAC_ADDRESS",
    "APP_ALLOWLIST_JSON",
    "APP_ARGS_ALLOWLIST_JSON",
    "DEFAULT_WORKSPACE_DIR",
    "SPEAKER_MODEL_PATH",
    "HOST",
    "PORT",
):
    os.environ[_name] = ""

import config  # noqa: E402

# agent-server/.env belongs to the developer's real setup: tests never read it.
config.load_dotenv = lambda *_args, **_kwargs: None  # type: ignore[assignment]


# ---------------------------------------------------------------------------
# Network guard: only loopback is reachable unless HOLOPET_TEST_ALLOW_NETWORK=1
# ---------------------------------------------------------------------------
BLOCKED_NETWORK_CALLS: list[tuple[str, str]] = []
_LOCAL_NAMES = {"", "localhost", "testserver", "testclient", "0.0.0.0", "::", "::1"}
# Model servers a developer may really run on this PC (Ollama, VieNeu-TTS): tests never talk to them
# either, so a run gives the same result with or without them.
_BLOCKED_LOCAL_PORTS = frozenset({11434, 8298})


def _is_local(host: object) -> bool:
    if host is None:
        return True
    name = host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else str(host)
    name = name.strip().lower()
    return name in _LOCAL_NAMES or name.startswith("127.")


def _refuse(kind: str, target: object) -> OSError:
    BLOCKED_NETWORK_CALLS.append((kind, str(target)))
    return OSError(10013, f"tests: network is blocked ({kind} {target}); HOLOPET_TEST_ALLOW_NETWORK=1 allows it")


def _install_network_guard() -> None:
    import asyncio.base_events as base_events
    import importlib

    orig_getaddrinfo = socket.getaddrinfo
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex
    orig_sendto = socket.socket.sendto
    orig_create_connection = base_events.BaseEventLoop.create_connection

    def _remote(address: object) -> bool:
        if not (isinstance(address, tuple) and address):
            return False
        if not _is_local(address[0]):
            return True
        return len(address) > 1 and address[1] in _BLOCKED_LOCAL_PORTS

    def getaddrinfo(host, *args, **kwargs):  # type: ignore[no-untyped-def]
        if not _is_local(host):
            raise socket.gaierror(11001, str(_refuse("getaddrinfo", host)))
        return orig_getaddrinfo(host, *args, **kwargs)

    def connect(self, address, *args, **kwargs):  # type: ignore[no-untyped-def]
        if _remote(address):
            raise _refuse("connect", address)
        return orig_connect(self, address, *args, **kwargs)

    def connect_ex(self, address, *args, **kwargs):  # type: ignore[no-untyped-def]
        if _remote(address):
            _refuse("connect_ex", address)
            return 10013
        return orig_connect_ex(self, address, *args, **kwargs)

    def sendto(self, data, *args, **kwargs):  # type: ignore[no-untyped-def]
        address = args[-1] if args else kwargs.get("address")
        if _remote(address):
            raise _refuse("sendto", address)
        return orig_sendto(self, data, *args, **kwargs)

    async def create_connection(self, protocol_factory, host=None, port=None, **kwargs):  # type: ignore[no-untyped-def]
        if host is not None and _remote((host, port)):
            raise _refuse("create_connection", (host, port))
        return await orig_create_connection(self, protocol_factory, host, port, **kwargs)

    socket.getaddrinfo = getaddrinfo  # type: ignore[assignment]
    socket.socket.connect = connect  # type: ignore[method-assign]
    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]
    socket.socket.sendto = sendto  # type: ignore[method-assign]
    base_events.BaseEventLoop.create_connection = create_connection  # type: ignore[method-assign]

    for module_name, class_name in (
        ("asyncio.proactor_events", "BaseProactorEventLoop"),
        ("asyncio.selector_events", "BaseSelectorEventLoop"),
    ):
        try:
            loop_cls = getattr(importlib.import_module(module_name), class_name)
        except Exception:
            continue

        def _make(orig):  # type: ignore[no-untyped-def]
            async def sock_connect(self, sock, address):  # type: ignore[no-untyped-def]
                if _remote(address):
                    raise _refuse("sock_connect", address)
                return await orig(self, sock, address)

            return sock_connect

        loop_cls.sock_connect = _make(loop_cls.sock_connect)


if os.environ.get("HOLOPET_TEST_ALLOW_NETWORK", "").strip() != "1":
    _install_network_guard()


@pytest.fixture(scope="session", autouse=True)
def _testclient_counts_as_this_machine():
    """Starlette's TestClient sends `Host: testserver`; accept it in loopback-only (tokenless) mode."""
    import app as app_module

    app_module._LOOPBACK_HOST_NAMES.add("testserver")
    yield
    app_module._LOOPBACK_HOST_NAMES.discard("testserver")


def pytest_terminal_summary(terminalreporter) -> None:  # type: ignore[no-untyped-def]
    if BLOCKED_NETWORK_CALLS:
        targets = sorted({f"{kind} {target}" for kind, target in BLOCKED_NETWORK_CALLS})
        terminalreporter.write_line(
            f"[network guard] refused {len(BLOCKED_NETWORK_CALLS)} outbound attempt(s): {targets[:8]}"
        )
