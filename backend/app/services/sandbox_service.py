"""Restricted Python sandbox service with isolation, timeouts, and zero secret exposure."""

import asyncio
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import tempfile
from time import perf_counter

from app.core.logging import get_logger

logger = get_logger("agenthub.sandbox")

MAX_OUTPUT_CHARS = 8192

_SANDBOX_WRAPPER = """
import os
import socket

# Block outbound network sockets inside sandbox
def _blocked_network(*args, **kwargs):
    raise PermissionError("Network access is disabled inside AgentHub sandbox.")

socket.socket = _blocked_network
socket.create_connection = _blocked_network

# Block dangerous OS process spawning
for _attr in ("system", "popen", "spawnl", "spawnv", "execv", "execl", "fork"):
    if hasattr(os, _attr):
        setattr(os, _attr, _blocked_network)

# Apply POSIX memory limit if available
try:
    import resource as _res
    _limit = 128 * 1024 * 1024
    _res.setrlimit(_res.RLIMIT_AS, (_limit, _limit))
except Exception:
    pass

_code = open("user_code.py", "r", encoding="utf-8").read()
exec(compile(_code, "user_code.py", "exec"), {"__name__": "__main__"})
"""


@dataclass(slots=True)
class SandboxResult:
    """Result of an isolated Python sandbox execution."""

    executed: bool
    passed: bool
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: float
    timed_out: bool = False


def _run_subprocess_sync(code: str, timeout: float) -> SandboxResult:
    """Execute Python code in a clean temporary directory with stripped env vars."""
    started = perf_counter()
    with tempfile.TemporaryDirectory(prefix="agenthub_sbx_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        (tmp_path / "user_code.py").write_text(code, encoding="utf-8")
        runner_path = tmp_path / "runner.py"
        runner_path.write_text(_SANDBOX_WRAPPER, encoding="utf-8")

        safe_env = {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "TEMP": tmp_dir,
            "TMP": tmp_dir,
        }
        if sys.platform == "win32":
            import os

            for win_var in ("SYSTEMROOT", "WINDIR"):
                if win_var in os.environ:
                    safe_env[win_var] = os.environ[win_var]

        try:
            proc = subprocess.run(
                [sys.executable, "-I", str(runner_path)],
                cwd=tmp_dir,
                env=safe_env,
                capture_output=True,
                timeout=timeout,
                check=False,
            )
            duration_ms = round((perf_counter() - started) * 1000, 2)
            stdout_str = proc.stdout.decode("utf-8", errors="replace")[:MAX_OUTPUT_CHARS]
            stderr_str = proc.stderr.decode("utf-8", errors="replace")[:MAX_OUTPUT_CHARS]
            return SandboxResult(
                executed=True,
                passed=proc.returncode == 0,
                exit_code=proc.returncode,
                stdout=stdout_str,
                stderr=stderr_str,
                duration_ms=duration_ms,
                timed_out=False,
            )
        except subprocess.TimeoutExpired:
            duration_ms = round((perf_counter() - started) * 1000, 2)
            logger.warning("Sandbox execution timed out after %.1fs", timeout)
            return SandboxResult(
                executed=True,
                passed=False,
                exit_code=None,
                stdout="",
                stderr=f"Sandbox execution timed out after {timeout}s.",
                duration_ms=duration_ms,
                timed_out=True,
            )


async def execute_python_sandbox(
    code: str,
    *,
    timeout_seconds: float = 5.0,
) -> SandboxResult:
    """Run Python code in an isolated temp directory without blocking the event loop."""
    timeout = min(max(timeout_seconds, 0.5), 10.0)
    return await asyncio.to_thread(_run_subprocess_sync, code, timeout)
