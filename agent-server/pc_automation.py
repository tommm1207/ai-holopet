"""Safe Windows PC Automation, Wake-on-LAN, Claude Remote Control & Antigravity Bridge."""

from __future__ import annotations

import fnmatch
import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

from config import PROJECT_WORKSPACE_DIR, AgentSettings
from memory_store import MemoryStore

ALLOWED_HID_CMDS = {"wake", "lock", "sleep", "play_pause", "vol_up", "vol_down", "mute"}

DEFAULT_APP_CANDIDATES: dict[str, list[str]] = {
    "antigravity": [
        r"%LOCALAPPDATA%\Programs\antigravity\Antigravity.exe",
        "antigravity",
    ],
    "antigravity_ide": [
        r"%LOCALAPPDATA%\Programs\Antigravity IDE\Antigravity IDE.exe",
        r"%LOCALAPPDATA%\Programs\antigravity\Antigravity.exe",
    ],
    "terminal": ["wt.exe", "powershell.exe"],
    "explorer": ["explorer.exe"],
    "browser": ["msedge.exe", "chrome.exe"],
    "kicad": [r"%LOCALAPPDATA%\Programs\KiCad\10.0\bin\kicad.exe"],
    "zalo": [r"%LOCALAPPDATA%\Programs\Zalo\Zalo.exe"],
    "obs": [r"%LOCALAPPDATA%\Programs\obs-studio\bin\64bit\obs64.exe"],
}


# Workspace files the Antigravity bridge must never read (their content would be sent to an LLM provider).
SECRET_DIR_NAMES = frozenset({".git", "data", "models", ".venv", ".ssh", ".aws", ".gnupg"})
SECRET_FILE_PATTERNS = (
    ".env", ".env.*", "*.env", "secrets.h", "secrets.*", "*.db", "*.db-*", "*.sqlite", "*.sqlite3",
    "*.pem", "*.key", "*.p12", "*.pfx", "id_rsa*", "id_ed25519*",
)


def is_secret_workspace_path(relative_path: Path) -> bool:
    """True when a workspace-relative path points at credentials, keys, databases or VCS/model internals."""
    parts = [p.lower() for p in relative_path.parts]
    if not parts:
        return True
    if any(part in SECRET_DIR_NAMES for part in parts[:-1]) or parts[-1] in SECRET_DIR_NAMES:
        return True
    return any(fnmatch.fnmatchcase(parts[-1], pattern) for pattern in SECRET_FILE_PATTERNS)


def _resolve_candidate(raw_path: str) -> str | None:
    expanded = os.path.expandvars(raw_path)
    if os.path.sep in expanded or "/" in expanded or ":" in expanded:
        return expanded if Path(expanded).exists() else None
    found = shutil.which(expanded)
    return found


class PCAutomation:
    """Allowlisted, audited PC and Dev IDE control layer."""

    def __init__(self, settings: AgentSettings, memory: MemoryStore) -> None:
        self.settings = settings
        self.memory = memory
        self._claude_proc: subprocess.Popen[str] | None = None
        self._claude_project_dir: str = str(settings.default_workspace_dir)
        self._claude_started_at: float = 0.0
        self._claude_last_output: str = ""

    def resolve_app_path(self, app_name: str) -> str | None:
        key = app_name.strip().lower().replace(" ", "_")
        override = self.settings.app_allowlist_overrides.get(key)
        if override:
            resolved = _resolve_candidate(override)
            if resolved:
                return resolved
        for candidate in DEFAULT_APP_CANDIDATES.get(key, []):
            resolved = _resolve_candidate(candidate)
            if resolved:
                return resolved
        return None

    def available_apps(self) -> dict[str, str | None]:
        keys = set(DEFAULT_APP_CANDIDATES.keys()) | set(self.settings.app_allowlist_overrides.keys())
        return {k: self.resolve_app_path(k) for k in sorted(keys)}

    def _effective_dry_run(self, dry_run: bool | None) -> bool:
        return self.settings.pc_automation_dry_run if dry_run is None else dry_run

    def launch_app(
        self,
        app_name: str,
        args: list[str] | None = None,
        actor: str = "agent",
        dry_run: bool | None = None,
    ) -> dict[str, Any]:
        if not self.settings.pc_automation_enabled:
            res = {"ok": False, "app": app_name, "error": "PC_AUTOMATION_ENABLED=false"}
            self.memory.log_audit(actor, "launch_app", {"app": app_name}, False, res["error"])
            return res

        key = app_name.strip().lower().replace(" ", "_")
        if key not in DEFAULT_APP_CANDIDATES and key not in self.settings.app_allowlist_overrides:
            res = {"ok": False, "app": key, "error": f"App '{app_name}' không nằm trong danh sách cho phép."}
            self.memory.log_audit(actor, "launch_app", {"app": key}, False, res["error"])
            return res

        exe = self.resolve_app_path(key)
        is_dry = self._effective_dry_run(dry_run)
        # Arguments reach a real executable (terminal, browser ...), so only exact strings that the owner
        # allow-listed for this app (APP_ARGS_ALLOWLIST_JSON) are passed on. Default: no arguments at all.
        requested_args = [str(a)[:200] for a in (args or [])[:8] if str(a).strip()]
        allowed_args = set(self.settings.app_args_allowlist.get(key, []))
        rejected_args = [a for a in requested_args if a not in allowed_args]
        if rejected_args:
            res = {"ok": False, "app": key, "error": f"Tham số không được phép cho '{key}': {rejected_args}"}
            self.memory.log_audit(actor, "launch_app", {"app": key, "args": requested_args, "rejected": rejected_args}, False, res["error"])
            return res
        safe_args = requested_args

        if not exe and not is_dry:
            res = {"ok": False, "app": key, "error": f"Không tìm thấy file chạy cho '{key}' trên máy."}
            self.memory.log_audit(actor, "launch_app", {"app": key, "args": safe_args}, False, res["error"])
            return res

        if is_dry:
            summary = f"[dry-run] Đã chuẩn bị mở {key} ({exe or key})"
            self.memory.log_audit(actor, "launch_app", {"app": key, "args": safe_args, "dry_run": True}, True, summary)
            return {"ok": True, "dry_run": True, "app": key, "executable": exe or key, "args": safe_args, "message": summary}

        try:
            creationflags = 0
            if os.name == "nt":
                creationflags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
            proc = subprocess.Popen(
                [exe, *safe_args],
                cwd=str(self.settings.default_workspace_dir) if self.settings.default_workspace_dir.exists() else None,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            summary = f"Đã mở {key} (PID {proc.pid})"
            self.memory.log_audit(actor, "launch_app", {"app": key, "args": safe_args, "pid": proc.pid}, True, summary)
            return {"ok": True, "dry_run": False, "app": key, "pid": proc.pid, "executable": exe, "args": safe_args, "message": summary}
        except Exception as exc:
            summary = f"Lỗi mở {key}: {exc}"
            self.memory.log_audit(actor, "launch_app", {"app": key, "args": safe_args}, False, summary)
            return {"ok": False, "app": key, "error": summary}

    def send_wol(self, mac_address: str | None = None, actor: str = "agent", dry_run: bool | None = None) -> dict[str, Any]:
        mac_raw = (mac_address or self.settings.pc_mac_address).strip()
        hex_only = "".join(ch for ch in mac_raw if ch in "0123456789abcdefABCDEF")
        if len(hex_only) != 12:
            return {"ok": False, "error": "PC_MAC_ADDRESS chưa hợp lệ (cần 12 ký tự hex)."}
        if self._effective_dry_run(dry_run):
            self.memory.log_audit(actor, "send_wol", {"mac": mac_raw, "dry_run": True}, True, f"[dry-run] WoL -> {mac_raw}")
            return {"ok": True, "dry_run": True, "mac": mac_raw, "message": f"Đã mô phỏng gửi Wake-on-LAN tới {mac_raw}"}

        mac_bytes = bytes.fromhex(hex_only)
        packet = b"\xff" * 6 + mac_bytes * 16
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.sendto(packet, ("255.255.255.255", 9))
        self.memory.log_audit(actor, "send_wol", {"mac": mac_raw}, True, f"Sent WoL magic packet to {mac_raw}")
        return {"ok": True, "dry_run": False, "mac": mac_raw, "message": f"Đã gửi Wake-on-LAN magic packet tới {mac_raw}"}

    def _find_claude_cli(self) -> str | None:
        for candidate in ("claude.cmd", "claude", r"%APPDATA%\npm\claude.cmd"):
            resolved = _resolve_candidate(candidate)
            if resolved:
                return resolved
        return None

    def _validate_workspace_dir(self, project_dir: str | None) -> Path:
        default_dir = self.settings.default_workspace_dir.resolve()
        if not project_dir:
            return default_dir
        target = Path(project_dir).resolve()
        allowed_roots = [default_dir, PROJECT_WORKSPACE_DIR.resolve()]
        for root in allowed_roots:
            if target == root or root in target.parents:
                return target
        raise ValueError(f"Thư mục '{project_dir}' nằm ngoài vùng workspace được phép ({default_dir}).")

    def _workspace_relative(self, path: Path) -> Path:
        """Path below the outermost allowed workspace root, so a `project_dir` that already points into
        "data/" or ".git/" does not hide that folder name from the secret-file check."""
        roots = [self.settings.default_workspace_dir.resolve(), PROJECT_WORKSPACE_DIR.resolve()]
        holders = [root for root in roots if root == path or root in path.parents]
        if not holders:
            return path
        return path.relative_to(min(holders, key=lambda root: len(root.parts)))

    def start_claude_remote(
        self,
        project_dir: str | None = None,
        actor: str = "agent",
        dry_run: bool | None = None,
    ) -> dict[str, Any]:
        if not self.settings.pc_automation_enabled:
            return {"ok": False, "error": "PC_AUTOMATION_ENABLED=false"}
        try:
            target_dir = self._validate_workspace_dir(project_dir)
        except ValueError as exc:
            self.memory.log_audit(actor, "claude_remote", {"action": "start"}, False, str(exc))
            return {"ok": False, "error": str(exc)}

        if self._claude_proc is not None and self._claude_proc.poll() is None:
            return {
                "ok": True,
                "running": True,
                "pid": self._claude_proc.pid,
                "project_dir": self._claude_project_dir,
                "output": self._claude_last_output,
                "message": f"Claude Remote Control đang chạy sẵn (PID {self._claude_proc.pid}).",
            }

        is_dry = self._effective_dry_run(dry_run)
        cli = self._find_claude_cli()
        if is_dry:
            summary = f"[dry-run] Đã kích hoạt `claude remote-control` tại {target_dir}"
            self.memory.log_audit(actor, "claude_remote", {"action": "start", "dir": str(target_dir), "dry_run": True}, True, summary)
            return {
                "ok": True,
                "dry_run": True,
                "running": False,
                "cli": cli or "claude",
                "project_dir": str(target_dir),
                "message": summary,
            }

        if not cli:
            msg = "Không tìm thấy `claude` CLI trong PATH. Cài Claude Code CLI hoặc đăng nhập trước khi bật remote-control."
            self.memory.log_audit(actor, "claude_remote", {"action": "start"}, False, msg)
            return {"ok": False, "error": msg}

        try:
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            cmd = [cli, "remote-control"]
            proc = subprocess.Popen(
                cmd,
                cwd=str(target_dir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                creationflags=creationflags,
                start_new_session=os.name != "nt",
            )
            self._claude_proc = proc
            self._claude_project_dir = str(target_dir)
            self._claude_started_at = time.time()
            # Give CLI brief moment to emit initial session URL / prompt if any
            time.sleep(0.4)
            snippet = ""
            if proc.poll() is not None and proc.stdout:
                snippet = proc.stdout.read()[:600].strip()
            self._claude_last_output = snippet or f"Đã bật claude remote-control (PID {proc.pid}) tại {target_dir}"
            self.memory.log_audit(actor, "claude_remote", {"action": "start", "pid": proc.pid}, True, self._claude_last_output)
            return {
                "ok": True,
                "running": proc.poll() is None,
                "pid": proc.pid,
                "project_dir": str(target_dir),
                "output": self._claude_last_output,
                "message": self._claude_last_output,
            }
        except Exception as exc:
            msg = f"Lỗi chạy claude remote-control: {exc}"
            self.memory.log_audit(actor, "claude_remote", {"action": "start"}, False, msg)
            return {"ok": False, "error": msg}

    @staticmethod
    def _kill_process_tree(proc: subprocess.Popen[Any], timeout_s: float = 5.0) -> bool:
        """Stop a child and all its descendants; True once the child itself has exited.

        `claude.cmd` is a cmd.exe wrapper around node.exe: terminating only the wrapper leaves the real
        remote-control session running, so on Windows the whole tree is ended with `taskkill /T /F`.
        """
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=timeout_s,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                    check=False,
                )
            else:
                # Only signal the group when the child leads its own session (see start_new_session above)
                if os.getpgid(proc.pid) == proc.pid:
                    os.killpg(proc.pid, signal.SIGTERM)
        except Exception:
            pass
        try:
            if proc.poll() is None:
                proc.terminate()
            proc.wait(timeout=timeout_s)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=timeout_s)
            except Exception:
                pass
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            try:
                if pipe is not None:
                    pipe.close()
            except Exception:
                pass
        return proc.poll() is not None

    def stop_claude_remote(self, actor: str = "agent", dry_run: bool | None = None) -> dict[str, Any]:
        if self._claude_proc is None or self._claude_proc.poll() is not None:
            self._claude_proc = None
            return {"ok": True, "running": False, "message": "Claude Remote Control hiện không chạy."}
        pid = self._claude_proc.pid
        if self._effective_dry_run(dry_run):
            summary = f"[dry-run] Đã mô phỏng dừng Claude Remote Control (PID {pid}); tiến trình vẫn chạy."
            self.memory.log_audit(actor, "claude_remote", {"action": "stop", "pid": pid, "dry_run": True}, True, summary)
            return {"ok": True, "dry_run": True, "running": True, "pid": pid, "message": summary}
        stopped = self._kill_process_tree(self._claude_proc)
        if not stopped:
            msg = f"Không dừng được Claude Remote Control (PID {pid})."
            self.memory.log_audit(actor, "claude_remote", {"action": "stop", "pid": pid}, False, msg)
            return {"ok": False, "running": True, "pid": pid, "error": msg}
        self._claude_proc = None
        self.memory.log_audit(actor, "claude_remote", {"action": "stop", "pid": pid, "tree": True}, True, f"Stopped PID {pid} and its child processes")
        return {"ok": True, "running": False, "message": f"Đã dừng Claude Remote Control (PID {pid})."}

    def get_claude_remote_status(self) -> dict[str, Any]:
        running = self._claude_proc is not None and self._claude_proc.poll() is None
        return {
            "running": running,
            "pid": self._claude_proc.pid if running and self._claude_proc else None,
            "project_dir": self._claude_project_dir,
            "started_at": self._claude_started_at if running else 0.0,
            "cli_found": bool(self._find_claude_cli()),
            "output": self._claude_last_output,
        }

    def get_pc_status(self) -> dict[str, Any]:
        """Return safe runtime diagnostics of Windows PC, dev apps, and remote tunnels."""
        running_procs: set[str] = set()
        if os.name == "nt":
            try:
                out = subprocess.check_output(
                    ["tasklist", "/FO", "CSV", "/NH"],
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=3.0,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                for line in out.splitlines():
                    first = line.split(",", 1)[0].strip('"').lower()
                    if first:
                        running_procs.add(first)
            except Exception:
                pass
        return {
            "hostname": socket.gethostname(),
            "platform": os.name,
            "dry_run": self.settings.pc_automation_dry_run,
            "workspace_dir": str(self.settings.default_workspace_dir),
            "apps_installed": {k: bool(v) for k, v in self.available_apps().items()},
            "processes_active": {
                "antigravity": "antigravity.exe" in running_procs,
                "antigravity_ide": "antigravity ide.exe" in running_procs,
                "tailscale": "tailscaled.exe" in running_procs or "tailscale-ipn.exe" in running_procs,
                "cloudflared": "cloudflared.exe" in running_procs,
                "claude_remote": self.get_claude_remote_status()["running"],
            },
            "remote_tools": {
                "tailscale_installed": bool(shutil.which("tailscale")),
                "cloudflared_installed": bool(shutil.which("cloudflared")),
                "claude_cli_installed": bool(self._find_claude_cli()),
            },
        }

    def read_workspace_brief(self, project_dir: str | None = None, focus_file: str | None = None) -> str:
        """Collect safe read-only context from workspace to help bridge user <-> Antigravity."""
        try:
            root = self._validate_workspace_dir(project_dir)
        except ValueError as exc:
            return str(exc)
        if not root.exists():
            return f"Workspace không tồn tại: {root}"

        entries = sorted(p.name + ("/" if p.is_dir() else "") for p in root.iterdir())[:25]
        lines = [f"Workspace: {root}", f"Cấu trúc gốc: {', '.join(entries)}"]

        readme = root / "README.md"
        if focus_file:
            candidate = (root / focus_file).resolve()
            if root in candidate.parents and candidate.is_file():
                if is_secret_workspace_path(self._workspace_relative(candidate)):
                    lines.append(f"Nội dung {focus_file}: [không đọc - file chứa bí mật/dữ liệu riêng tư]")
                else:
                    try:
                        with candidate.open("r", encoding="utf-8", errors="replace") as fh:
                            snippet = fh.read(2500)
                        lines.append(f"Nội dung {focus_file}:\n{snippet}")
                    except OSError:
                        pass
        elif readme.is_file():
            try:
                with readme.open("r", encoding="utf-8", errors="replace") as fh:
                    lines.append(f"README.md:\n{fh.read(1500)}")
            except OSError:
                pass
        return "\n".join(lines)[:4500]
