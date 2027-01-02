"""Run one confirmed mobile task in an isolated Git worktree.

This is a local runner entry point, not a public API. The API layer must authenticate
the user, authorize the project and record the confirmation before calling it.
"""

import argparse
import json
import os
import re
import signal
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path


PROJECT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
MAX_TASK_BYTES = 32_000


def git(*args: str) -> str:
    result = subprocess.run(["git", *args], capture_output=True, text=True, check=True)
    return result.stdout.strip()


def read_project(registry: Path, project_id: str) -> Path:
    if not PROJECT_ID.fullmatch(project_id):
        raise ValueError("Invalid project ID")
    projects = json.loads(registry.read_text(encoding="utf-8"))
    repo = Path(projects[project_id]).resolve(strict=True)
    if Path(git("-C", str(repo), "rev-parse", "--show-toplevel")).resolve() != repo:
        raise ValueError("Registered path must be the Git repository root")
    if git("-C", str(repo), "status", "--porcelain"):
        raise ValueError("Registered repository must be clean before creating a task")
    return repo


def run_task(
    *, project_id: str, task: str, registry: Path, runtime: Path,
    codex_binary: str = "codex", timeout_seconds: int = 1800,
    container_image: str | None = None, container_runtime_dir: Path | None = None,
    task_id: str | None = None,
) -> dict:
    if not task.strip() or len(task.encode("utf-8")) > MAX_TASK_BYTES:
        raise ValueError("Task must contain 1 to 32000 UTF-8 bytes")
    if timeout_seconds < 1:
        raise ValueError("Timeout must be positive")
    repo = read_project(registry, project_id)
    binary = shutil.which(codex_binary)
    if not binary:
        raise FileNotFoundError(f"Codex CLI not found: {codex_binary}")

    task_id = task_id or uuid.uuid4().hex
    if not re.fullmatch(r"[0-9a-f]{32}", task_id):
        raise ValueError("Invalid task ID")
    branch = f"codex/task-{task_id}"
    container_name = f"voiceide-{task_id}" if container_image else None
    container_codex_home = container_binary_path = container_runtime_dir = None
    if container_image:
        if os.name == "nt" or not container_runtime_dir:
            raise ValueError("Container execution requires Linux and a runtime directory")
        container_codex_home = Path(os.environ["CODEX_HOME"]).resolve(strict=True)
        container_binary_path = Path(binary).resolve(strict=True)
        if not container_binary_path.is_relative_to(container_codex_home):
            raise ValueError("Container Codex binary must reside under CODEX_HOME")
        container_runtime_dir = container_runtime_dir.resolve(strict=True)
    runtime = runtime.resolve()
    worktree = runtime / "workspaces" / task_id
    artifact = runtime / "artifacts" / task_id
    worktree.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    artifact.mkdir(parents=True, exist_ok=False, mode=0o700)
    try:
        git("-C", str(repo), "worktree", "add", "--quiet", "-b", branch, str(worktree), "HEAD")
    except BaseException:
        artifact.rmdir()
        raise

    result = {
        "task_id": task_id,
        "project_id": project_id,
        "branch": branch,
        "worktree": str(worktree),
        "status": "running",
        "started_at": time.time(),
    }
    status_path = artifact / "status.json"
    events_path = artifact / "events.jsonl"

    def save_status() -> None:
        tmp = artifact / "status.tmp"
        tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(status_path)

    save_status()
    codex_args = ["exec", "-C", str(worktree), "--sandbox", "workspace-write",
                  "--ignore-user-config", "--json", "-"]
    command = [binary, *codex_args]
    child_env = os.environ.copy()
    if container_image:
        codex_home = container_codex_home
        binary_path = container_binary_path
        child_env["XDG_RUNTIME_DIR"] = str(container_runtime_dir)
        command = ["podman", "run", "--rm", "-i", "--name", container_name,
                   "--userns=keep-id",
                   "--user", f"{os.getuid()}:{os.getgid()}",
                   "--memory", "700m", "--cpus", "1", "--pids-limit", "128",
                   "-e", f"HOME={Path.home()}", "-e", f"CODEX_HOME={codex_home}",
                   "-e", "SSL_CERT_FILE=/etc/ssl/certs/ca-certificates.crt",
                   "-v", "/etc/ssl/certs:/etc/ssl/certs:ro",
                   "-v", f"{codex_home}:{codex_home}:rw",
                   "-v", f"{repo}:{repo}:ro",
                   "-v", f"{worktree}:{worktree}:rw",
                   "-w", str(worktree), container_image, str(binary_path), *codex_args]
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True, encoding="utf-8",
                                   errors="replace", bufsize=1, env=child_env,
                                   start_new_session=(os.name != "nt"))
    except OSError:
        result["status"] = "failed"
        result["finished_at"] = time.time()
        save_status()
        raise
    stderr_lines: list[str] = []

    def drain_stderr() -> None:
        assert process.stderr is not None
        for line in process.stderr:
            stderr_lines.append(line.rstrip())
            if len(stderr_lines) > 20:
                del stderr_lines[0]

    stderr_thread = threading.Thread(target=drain_stderr, daemon=True)
    stderr_thread.start()
    assert process.stdin is not None and process.stdout is not None
    timed_out = threading.Event()

    def stop_process() -> None:
        if process.poll() is None:
            if container_name:
                try:
                    subprocess.run(["podman", "stop", "--time", "5", container_name],
                                   env=child_env, capture_output=True, timeout=10, check=False)
                except (OSError, subprocess.SubprocessError):
                    pass
            if os.name == "nt":
                process.terminate()
            else:
                try:
                    os.killpg(process.pid, signal.SIGTERM)
                except OSError:
                    pass
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                if os.name == "nt":
                    process.kill()
                else:
                    try:
                        os.killpg(process.pid, signal.SIGKILL)
                    except OSError:
                        pass
                process.wait()

    def on_timeout() -> None:
        timed_out.set()
        stop_process()

    timer = threading.Timer(timeout_seconds, on_timeout)
    timer.start()
    try:
        try:
            process.stdin.write(task)
        except (OSError, ValueError):
            result["status"] = "failed"
            result["error"] = "Codex 进程未能接收任务"
            stop_process()
        finally:
            try:
                process.stdin.close()
            except (OSError, ValueError):
                pass
        with events_path.open("w", encoding="utf-8") as events:
            for line in process.stdout:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                events.write(json.dumps(event, ensure_ascii=False) + "\n")
                events.flush()
                if event.get("type") == "thread.started":
                    result["codex_thread_id"] = event.get("thread_id")
                    save_status()
                elif event.get("type") in ("turn.completed", "turn.failed"):
                    result["last_event"] = event["type"]
                    if event["type"] == "turn.failed":
                        result["error"] = event.get("error", {}).get("message", "Codex turn failed")
                elif (event.get("type") == "item.completed"
                      and event.get("item", {}).get("type") == "agent_message"):
                    result["final_message"] = event["item"].get("text", "")[:10000]
        returncode = process.wait()
    except KeyboardInterrupt:
        stop_process()
        result["status"] = "cancelled"
        raise
    finally:
        timer.cancel()
        stderr_thread.join(timeout=2)
        process.stdout.close()
        process.stderr.close()
        result["finished_at"] = time.time()
        result["exit_code"] = process.returncode
        if result["status"] == "running":
            result["status"] = "timed_out" if timed_out.is_set() else (
                "completed" if process.returncode == 0
                and result.get("last_event") == "turn.completed" else "failed")
        save_status()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="ID in the server-owned project registry")
    parser.add_argument("--task-file", required=True, type=Path, help="Confirmed transcription")
    parser.add_argument("--registry", required=True, type=Path)
    parser.add_argument("--runtime", required=True, type=Path)
    parser.add_argument("--codex-binary", default="codex")
    parser.add_argument("--container-image", help="Run Codex inside a rootless Podman container")
    parser.add_argument("--container-runtime-dir", type=Path, help="Voice IDE Podman runtime directory")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--task-id", help="ID generated by the API")
    parser.add_argument("--confirmed", action="store_true", help="Required after user confirms task")
    args = parser.parse_args()
    if not args.confirmed:
        parser.error("A user-confirmed task is required")
    try:
        result = run_task(project_id=args.project,
                          task=args.task_file.read_text(encoding="utf-8"),
                          registry=args.registry, runtime=args.runtime,
                          codex_binary=args.codex_binary, timeout_seconds=args.timeout,
                          container_image=args.container_image,
                          container_runtime_dir=args.container_runtime_dir,
                          task_id=args.task_id)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Runner error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
