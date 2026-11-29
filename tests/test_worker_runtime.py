from __future__ import annotations

import pytest

from ownera.worker_runtime import (
    DockerWorkerRuntime,
    RuntimeLimits,
    WorkerExecutionRequest,
    WorkerRuntimeError,
    WorkerRuntimeUnavailable,
)

IMAGE = "python:3.12-slim@sha256:" + ("a" * 64)


def test_runtime_requires_digest_pinned_image():
    import pytest
    with pytest.raises(ValueError, match="pinned by sha256"):
        DockerWorkerRuntime("python:latest")


def test_runtime_rejects_invalid_digest():
    import pytest
    with pytest.raises(ValueError, match="valid lowercase sha256"):
        DockerWorkerRuntime("python:3.12@sha256:bad")


def test_runtime_limits_validate_relationships():
    import pytest
    with pytest.raises(ValueError, match="tmpfs limit"):
        RuntimeLimits(memory_bytes=1024, tmp_bytes=2048)


def test_request_rejects_path_traversal():
    import pytest
    with pytest.raises(WorkerRuntimeError, match="safe relative"):
        WorkerExecutionRequest(
            task_id="task-1", command=("python", "-V"),
            input_files={"../secret": b"no"},
        )


def test_request_rejects_absolute_artifact_path():
    import pytest
    with pytest.raises(WorkerRuntimeError, match="safe relative"):
        WorkerExecutionRequest(
            task_id="task-1", command=("python", "-V"),
            artifact_paths=("/etc/passwd",),
        )


def test_runtime_fails_when_docker_is_missing(monkeypatch):
    import pytest
    monkeypatch.setattr("ownera.worker_runtime.shutil.which", lambda _: None)
    runtime = DockerWorkerRuntime(IMAGE)
    with pytest.raises(WorkerRuntimeUnavailable, match="not found"):
        runtime.execute(WorkerExecutionRequest("task-1", ("python", "-V")))


def test_container_has_no_network_or_host_writable_mount(monkeypatch):
    runtime = DockerWorkerRuntime(IMAGE)
    monkeypatch.setattr(runtime, "_resolve_docker", lambda: "/usr/bin/docker")
    captured = {}

    def run(args, name, command, timeout):
        captured["args"] = args
        captured["timeout"] = timeout
        return "SUCCEEDED", 0, b"ok", b""

    monkeypatch.setattr(runtime, "_run_container", run)
    monkeypatch.setattr(runtime, "_collect_artifacts", lambda *args: {})
    monkeypatch.setattr(runtime, "_cleanup_container", lambda *args: None)
    result = runtime.execute(
        WorkerExecutionRequest(
            "task-1", ("python", "-I", "-c", "print('ok')"),
            input_files={"src/main.py": b"print('hello')"},
            execution_plan_digest="a" * 64,
        )
    )
    args = captured["args"]
    assert "--pull=never" in args
    assert args[args.index("--network") + 1] == "none"
    assert "--read-only" in args
    assert args[args.index("--cap-drop") + 1] == "ALL"
    assert args[args.index("--security-opt") + 1] == "no-new-privileges"
    assert "--memory" in args and "--cpus" in args and "--pids-limit" in args
    assert "--tmpfs" in args
    assert "uid=65532,gid=65532" in " ".join(args)
    assert "dst=/inputs,readonly" in args[args.index("--mount") + 1]
    assert "/var/run/docker.sock" not in " ".join(args)
    assert result.status == "SUCCEEDED"
    assert result.stdout == "ok"
    assert result.execution_plan_digest == "a" * 64
    assert captured["timeout"] == runtime.limits.wall_seconds


def test_input_limit_is_enforced_before_container_start(monkeypatch):
    import pytest
    runtime = DockerWorkerRuntime(IMAGE, limits=RuntimeLimits(max_input_bytes=3))
    monkeypatch.setattr(runtime, "_resolve_docker", lambda: "/usr/bin/docker")
    with pytest.raises(WorkerRuntimeError, match="inputs exceed"):
        runtime.execute(
            WorkerExecutionRequest("task-1", ("python", "-V"), {"input": b"four"})
        )


def test_artifact_copy_is_bounded_and_returned(monkeypatch):
    runtime = DockerWorkerRuntime(IMAGE)
    monkeypatch.setattr(runtime, "_resolve_docker", lambda: "/usr/bin/docker")
    monkeypatch.setattr(
        runtime, "_run_container", lambda *args: ("SUCCEEDED", 0, b"", b"")
    )
    monkeypatch.setattr(runtime, "_cleanup_container", lambda *args: None)
    monkeypatch.setattr(
        runtime, "_collect_artifacts", lambda *args: {"report/result.txt": b"verified"}
    )
    result = runtime.execute(
        WorkerExecutionRequest(
            "task-2", ("python", "-V"), artifact_paths=("report/result.txt",)
        )
    )
    assert result.artifacts == {"report/result.txt": b"verified"}


def test_nonzero_container_exit_is_reported_as_failure(monkeypatch):
    runtime = DockerWorkerRuntime(IMAGE)
    monkeypatch.setattr(runtime, "_resolve_docker", lambda: "/usr/bin/docker")
    monkeypatch.setattr(
        runtime, "_run_container", lambda *args: ("FAILED", 17, b"", b"error")
    )
    monkeypatch.setattr(runtime, "_cleanup_container", lambda *args: None)
    result = runtime.execute(WorkerExecutionRequest("task-3", ("python", "-V")))
    assert result.status == "FAILED"
    assert result.exit_code == 17
    assert result.stderr == "error"


def test_stage_inputs_writes_read_only_files(tmp_path):
    runtime = DockerWorkerRuntime(IMAGE)
    runtime._stage_inputs(tmp_path, {"nested/input.txt": b"safe"})
    staged = tmp_path / "nested" / "input.txt"
    assert staged.read_bytes() == b"safe"
    assert staged.stat().st_mode & 0o777 == 0o444
    assert tmp_path.stat().st_mode & 0o777 == 0o755


def test_cleanup_runs_when_artifact_collection_fails(monkeypatch):
    import pytest
    runtime = DockerWorkerRuntime(IMAGE)
    monkeypatch.setattr(runtime, "_resolve_docker", lambda: "/usr/bin/docker")
    monkeypatch.setattr(
        runtime, "_run_container", lambda *args: ("SUCCEEDED", 0, b"", b"")
    )
    cleaned = []
    monkeypatch.setattr(
        runtime, "_collect_artifacts",
        lambda *args: (_ for _ in ()).throw(WorkerRuntimeError("bad artifact")),
    )
    monkeypatch.setattr(runtime, "_cleanup_container", lambda *args: cleaned.append(True))
    with pytest.raises(WorkerRuntimeError, match="bad artifact"):
        runtime.execute(
            WorkerExecutionRequest(
                "task-4", ("python", "-V"), artifact_paths=("result.txt",)
            )
        )
    assert cleaned == [True]


def test_artifact_collection_rejects_symlinked_parent_directory(monkeypatch):
    from types import SimpleNamespace

    runtime = DockerWorkerRuntime(IMAGE)

    def fake_run(args, **kwargs):
        if args[3] == "sh" and args[5].startswith("test -L") and args[-1] == "/workspace/linked":
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

    monkeypatch.setattr("ownera.worker_runtime.subprocess.run", fake_run)
    with pytest.raises(WorkerRuntimeError, match="symbolic link"):
        runtime._collect_artifacts("/usr/bin/docker", "container-id", ("linked/secret.txt",))


def test_artifact_collection_rejects_symlinked_final_file(monkeypatch):
    from types import SimpleNamespace

    runtime = DockerWorkerRuntime(IMAGE)

    def fake_run(args, **kwargs):
        if args[3] == "sh" and args[5].startswith("test -L") and args[-1] == "/workspace/leak.txt":
            return SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")

    monkeypatch.setattr("ownera.worker_runtime.subprocess.run", fake_run)
    with pytest.raises(WorkerRuntimeError, match="symbolic link"):
        runtime._collect_artifacts("/usr/bin/docker", "container-id", ("leak.txt",))


def test_artifact_collection_reads_only_requested_regular_files(monkeypatch):
    from types import SimpleNamespace

    runtime = DockerWorkerRuntime(IMAGE)
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[3] == "sh":
            script, path = args[5], args[-1]
            if script.startswith("test -L"):
                return SimpleNamespace(returncode=1, stdout=b"", stderr=b"")
            if script.startswith("test -d"):
                return SimpleNamespace(returncode=0 if path == "/workspace/report" else 1, stdout=b"", stderr=b"")
            if script.startswith("test -f"):
                return SimpleNamespace(returncode=0 if path == "/workspace/report/result.txt" else 1, stdout=b"", stderr=b"")
            if script.startswith("wc -c"):
                return SimpleNamespace(returncode=0, stdout=b"8\n", stderr=b"")
        if args[3] == "cat":
            return SimpleNamespace(returncode=0, stdout=b"verified", stderr=b"")
        return SimpleNamespace(returncode=1, stdout=b"", stderr=b"unexpected command")

    monkeypatch.setattr("ownera.worker_runtime.subprocess.run", fake_run)
    result = runtime._collect_artifacts(
        "/usr/bin/docker", "container-id", ("report/result.txt",)
    )
    assert result == {"report/result.txt": b"verified"}
    assert any(call[3] == "cat" for call in calls)



def test_request_rejects_malformed_execution_plan_digest():
    with pytest.raises(ValueError, match="lowercase SHA-256"):
        WorkerExecutionRequest(
            "task-bound",
            ("python", "-V"),
            execution_plan_digest="not-a-digest",
        )



def test_run_container_uses_docker_exec_exit_status_not_workspace_marker(monkeypatch):
    from subprocess import CompletedProcess

    runtime = DockerWorkerRuntime(IMAGE)
    calls = []

    def fake_run(args, **kwargs):
        calls.append((args, kwargs))
        if args[1] == "run":
            return CompletedProcess(args, 0, stdout=b"container-id", stderr=b"")
        return CompletedProcess(args, 17, stdout=b"worker output", stderr=b"real failure")

    monkeypatch.setattr("ownera.worker_runtime.subprocess.run", fake_run)
    status, exit_code, stdout, stderr = runtime._run_container(
        ["/usr/bin/docker", "run", "-d", "--name", "ownera-worker-test", IMAGE],
        "ownera-worker-test",
        ("sh", "-c", "touch /workspace/.ownera_exit; exit 17"),
        30,
    )

    assert status == "FAILED"
    assert exit_code == 17
    assert stdout == b"worker output"
    assert stderr == b"real failure"
    assert calls[0][1]["timeout"] == 30
    assert calls[1][0][1:3] == ["exec", "--user"]
    assert calls[1][1]["timeout"] == 30

def test_run_container_timeout_stops_container_even_if_workspace_marker_exists(monkeypatch):
    from subprocess import CompletedProcess, TimeoutExpired

    runtime = DockerWorkerRuntime(IMAGE)
    calls = []

    def fake_run(args, **kwargs):
        calls.append(args)
        if args[1] == "run":
            return CompletedProcess(args, 0, stdout=b"container-id", stderr=b"")
        if args[1] == "exec":
            raise TimeoutExpired(args, kwargs["timeout"], output=b"partial", stderr=b"")
        return CompletedProcess(args, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr("ownera.worker_runtime.subprocess.run", fake_run)
    status, exit_code, stdout, stderr = runtime._run_container(
        ["/usr/bin/docker", "run", "-d", "--name", "ownera-worker-test", IMAGE],
        "ownera-worker-test",
        ("sh", "-c", "touch /workspace/.ownera_exit; sleep 60"),
        1,
    )

    assert status == "TIMED_OUT"
    assert exit_code is None
    assert stdout == b"partial"
    assert b"wall-time limit" in stderr
    assert calls[-1][1] == "kill"

