"""Tests verifying packaging, CI workflows, secret hygiene, and documentation link integrity."""

from __future__ import annotations

import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent

REQUIRED_CI_COMMANDS = (
    "uv run ruff check src tests",
    "uv run mypy src",
    "uv run pytest",
    "uv run polymd validate --strict examples/demo-course",
)


def _load_yaml(path: Path) -> dict[object, object]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"Expected mapping YAML root in {path}"
    return data


def _collect_workflow_run_commands(workflow: dict[object, object]) -> str:
    jobs = workflow.get("jobs")
    assert isinstance(jobs, dict)
    commands: list[str] = []
    for job in jobs.values():
        if not isinstance(job, dict):
            continue
        steps = job.get("steps")
        if not isinstance(steps, list):
            continue
        for step in steps:
            if isinstance(step, dict) and isinstance(step.get("run"), str):
                commands.append(step["run"])
    return "\n".join(commands)


def test_ci_workflows_are_valid_and_run_all_quality_gates() -> None:
    for rel_path in (".forgejo/workflows/ci.yml", ".github/workflows/ci.yml"):
        workflow_path = REPO_ROOT / rel_path
        assert workflow_path.is_file(), f"Missing CI workflow: {rel_path}"
        workflow = _load_yaml(workflow_path)

        # PyYAML parses bare `on:` as boolean True under YAML 1.1.
        triggers = workflow.get("on", workflow.get(True))
        assert isinstance(triggers, dict), f"Workflow {rel_path} must define triggers"
        assert "push" in triggers, f"Workflow {rel_path} must run on push"
        assert "pull_request" in triggers, f"Workflow {rel_path} must run on pull_request"

        combined_runs = _collect_workflow_run_commands(workflow)
        for cmd in REQUIRED_CI_COMMANDS:
            assert cmd in combined_runs, f"Workflow {rel_path} missing command: {cmd}"

        if rel_path == ".forgejo/workflows/ci.yml":
            workflow_text = workflow_path.read_text(encoding="utf-8")
            assert "actions/setup-python" not in workflow_text, (
                "Forgejo CI must not rely on actions/setup-python (distro manifests can lack 3.12)"
            )
            assert "uv python install 3.12" in combined_runs


def test_adr0006_mirror_and_release_workflows_remain_intact() -> None:
    mirror_path = REPO_ROOT / ".forgejo" / "workflows" / "mirror-github.yml"
    release_path = REPO_ROOT / ".github" / "workflows" / "release.yml"
    assert mirror_path.is_file()
    assert release_path.is_file()

    mirror = _load_yaml(mirror_path)
    release = _load_yaml(release_path)

    mirror_text = mirror_path.read_text(encoding="utf-8")
    assert "MIRROR_GITHUB_TOKEN" in mirror_text
    assert "refs/heads/main" in mirror_text
    assert "refs/tags/v*" in mirror_text
    assert mirror.get("concurrency") is not None

    release_triggers = release.get("on", release.get(True))
    assert isinstance(release_triggers, dict)
    assert "push" in release_triggers
    release_text = release_path.read_text(encoding="utf-8")
    assert "CHANGELOG.md" in release_text
    assert "GITHUB_TOKEN" in release_text


def test_dockerfile_entrypoint_compose_and_dockerignore_contracts() -> None:
    dockerfile_path = REPO_ROOT / "Dockerfile"
    entrypoint_path = REPO_ROOT / "entrypoint.sh"
    compose_path = REPO_ROOT / "docker-compose.yml"
    dockerignore_path = REPO_ROOT / ".dockerignore"

    for path in (dockerfile_path, entrypoint_path, compose_path, dockerignore_path):
        assert path.is_file(), f"Missing packaging file: {path.name}"

    dockerfile = dockerfile_path.read_text(encoding="utf-8")
    from_lines = [line for line in dockerfile.splitlines() if line.strip().startswith("FROM ")]
    assert len(from_lines) >= 2, "Dockerfile must be multi-stage"
    assert "uv" in dockerfile
    assert "git" in dockerfile
    assert "polymd" in dockerfile
    assert "EXPOSE 8000" in dockerfile
    assert "HEALTHCHECK" in dockerfile
    assert "/healthz" in dockerfile
    assert "/app/data_persist" in dockerfile
    assert "entrypoint.sh" in dockerfile
    assert "INSTALL_POSTGRES" in dockerfile
    assert "--no-editable" in dockerfile
    assert 'CMD ["polymd", "serve"]' in dockerfile
    assert 'CMD ["polymd", "serve", "--host"' not in dockerfile
    dockerfile_instructions = "\n".join(
        line for line in dockerfile.splitlines() if not line.strip().startswith("#")
    ).lower()
    for forbidden in ("nodejs", "npm", "npx", "chromium", "playwright", "@marp-team"):
        assert forbidden not in dockerfile_instructions, (
            f"Dockerfile must stay Python-only (found '{forbidden}')"
        )

    entrypoint_bytes = entrypoint_path.read_bytes()
    assert b"\r" not in entrypoint_bytes, "entrypoint.sh must use LF line endings only"
    entrypoint = entrypoint_bytes.decode("utf-8")
    assert entrypoint.startswith("#!/bin/sh")
    assert "/app/data_persist" in entrypoint
    assert "polymd" in entrypoint
    assert "exec" in entrypoint

    compose = _load_yaml(compose_path)
    services = compose.get("services")
    assert isinstance(services, dict)
    assert "polymd" in services
    polymd_svc = services["polymd"]
    assert isinstance(polymd_svc, dict)
    volumes = polymd_svc.get("volumes")
    assert isinstance(volumes, list)
    volumes_str = "\n".join(str(v) for v in volumes)
    assert "/app/data_persist" in volumes_str
    assert "/app/polymd.yaml:ro" in volumes_str
    ports = polymd_svc.get("ports")
    assert isinstance(ports, list)
    assert any("8000" in str(p) for p in ports)
    env_file = polymd_svc.get("env_file")
    assert env_file is not None
    assert "postgres" in services
    postgres_svc = services["postgres"]
    assert isinstance(postgres_svc, dict)
    assert "profiles" in postgres_svc, "Postgres service must be optional via profile"
    compose_text = compose_path.read_text(encoding="utf-8")
    assert "DATABASE_URL" in compose_text

    ignore_lines = {
        line.strip().rstrip("/")
        for line in dockerignore_path.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    }
    for required in (".git", ".venv", "__pycache__", "tests", "data_persist"):
        assert required in ignore_lines, f".dockerignore missing '{required}'"


def test_example_configs_have_required_vars_and_zero_secrets() -> None:
    env_example_path = REPO_ROOT / ".env.example"
    polymd_example_path = REPO_ROOT / "polymd.yaml.example"
    assert env_example_path.is_file(), "Missing .env.example"
    assert polymd_example_path.is_file(), "Missing polymd.yaml.example"

    env_text = env_example_path.read_text(encoding="utf-8")
    polymd_text = polymd_example_path.read_text(encoding="utf-8")

    forbidden_patterns = (
        "ghp_",
        "github_pat_",
        "glpat-",
        "sk-",
        "AKIA",
        "BEGIN OPENSSH PRIVATE KEY",
        "BEGIN RSA PRIVATE KEY",
        "BEGIN PRIVATE KEY",
    )
    for filename, content in (
        (".env.example", env_text),
        ("polymd.yaml.example", polymd_text),
    ):
        for pattern in forbidden_patterns:
            assert pattern not in content, f"Forbidden secret pattern '{pattern}' in {filename}"

    required_env_vars = (
        "POLYMD_CONFIG",
        "POLYMD_ADMIN_KEY",
        "AUTH_SECRET_KEY",
        "DATABASE_URL",
        "COOKIE_SECURE",
        "ENV",
        "HOST",
        "PORT",
    )
    for var in required_env_vars:
        assert var in env_text, f".env.example must document '{var}'"
    # Sample course env vars referenced by polymd.yaml.example should appear as placeholders.
    for sample_var in (
        "INTRO_PY_TEACHER_KEY",
        "INTRO_PY_WEBHOOK_SECRET",
        "PRIVATE_SEMINAR_GIT_TOKEN",
        "PRIVATE_SEMINAR_STUDENT_PASSWORD",
        "PRIVATE_SEMINAR_WEBHOOK_SECRET",
    ):
        assert sample_var in env_text, f".env.example should reference '{sample_var}'"
    # Ensure secret values in active (uncommented) assignments are empty or obvious placeholders.
    for line in env_text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        if any(tok in key for tok in ("KEY", "SECRET", "TOKEN", "PASSWORD")):
            lowered = value.strip().lower()
            assert lowered == "" or lowered.startswith(("replace-with-", "<")), (
                f"Active secret variable '{key}' in .env.example must use an empty or placeholder value"
            )


_FENCED_CODE_RE = re.compile(r"```.*?```|~~~.*?~~~", re.DOTALL)
_INLINE_CODE_RE = re.compile(r"`[^`\n]+`")
_MARKDOWN_LINK_RE = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def _strip_code(markdown: str) -> str:
    without_fences = _FENCED_CODE_RE.sub("", markdown)
    return _INLINE_CODE_RE.sub("", without_fences)


def _iter_doc_markdown_files() -> list[Path]:
    files = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / "ROADMAP.md",
        REPO_ROOT / "CHANGELOG.md",
    ]
    files.extend(sorted((REPO_ROOT / "docs").rglob("*.md")))
    return files


def test_documentation_has_no_broken_relative_links() -> None:
    broken: list[str] = []
    for md_path in _iter_doc_markdown_files():
        assert md_path.is_file(), f"Missing expected doc file: {md_path}"
        text = _strip_code(md_path.read_text(encoding="utf-8"))
        for match in _MARKDOWN_LINK_RE.finditer(text):
            raw_target = match.group(1).strip().split()[0]
            if not raw_target or raw_target.startswith("#"):
                continue
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", raw_target):
                continue
            target_no_anchor = raw_target.split("#", 1)[0].split("?", 1)[0]
            if not target_no_anchor:
                continue
            resolved = (md_path.parent / target_no_anchor).resolve()
            if not resolved.exists():
                rel_doc = md_path.relative_to(REPO_ROOT).as_posix()
                broken.append(f"{rel_doc} -> {raw_target}")

    assert not broken, "Broken relative Markdown links:\n" + "\n".join(broken)


def test_coolify_guide_readme_and_roadmap_requirements() -> None:
    coolify_path = REPO_ROOT / "docs" / "deployment" / "coolify.md"
    assert coolify_path.is_file(), "Missing docs/deployment/coolify.md"
    coolify = coolify_path.read_text(encoding="utf-8")
    for required in (
        "/app/data_persist",
        "POLYMD_ADMIN_KEY",
        "AUTH_SECRET_KEY",
        "DATABASE_URL",
        "COOKIE_SECURE",
        "X-Forwarded-Proto",
        "/api/webhooks/sync/",
        "X-Forgejo-Signature",
        "X-Hub-Signature-256",
        "postgresql+psycopg://",
        "INSTALL_POSTGRES",
        "/healthz",
    ):
        assert required in coolify, f"Coolify guide missing '{required}'"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "docker compose up" in readme.lower() or "docker build" in readme.lower()
    assert "polymd serve --course examples/demo-course" in readme
    assert "docs/deployment/coolify.md" in readme
    assert "CONTRIBUTING.md" in readme

    roadmap = (REPO_ROOT / "ROADMAP.md").read_text(encoding="utf-8")
    # ADR-0006: never reference internal Forgejo #N issue numbers in ROADMAP.md.
    assert re.search(r"#\d+", roadmap) is None, "ROADMAP.md must not reference internal #N issues"
    packaging_lines = [
        line for line in roadmap.splitlines() if "Packaging & Demo" in line
    ]
    assert len(packaging_lines) == 1
    assert "**Done**" in packaging_lines[0], "ROADMAP.md must mark Packaging & Demo as **Done**"


def _docker_daemon_available() -> bool:
    if shutil.which("docker") is None:
        return False
    proc = subprocess.run(
        ["docker", "info"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    return proc.returncode == 0


@pytest.mark.skipif(not _docker_daemon_available(), reason="Docker daemon is not available")
def test_docker_build_healthcheck_and_restart_persistence(tmp_path: Path) -> None:
    image_tag = "polymd:test-ticket-29"
    container_name = "polymd-test-ticket-29"
    volume_name = "polymd-test-ticket-29-data"
    config_file = tmp_path / "polymd.yaml"
    config_file.write_text(
        "platform:\n"
        '  title: "Docker Test"\n'
        '  data_dir: "/app/data_persist"\n'
        "  sync_on_startup: false\n"
        "courses: []\n",
        encoding="utf-8",
    )
    config_file.chmod(0o644)

    try:
        build = subprocess.run(
            ["docker", "build", "-t", image_tag, str(REPO_ROOT)],
            capture_output=True,
            text=True,
            timeout=600,
            check=False,
        )
        assert build.returncode == 0, build.stderr

        run = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                container_name,
                "-p",
                "127.0.0.1:18080:8000",
                "-e",
                "ENV=production",
                "-e",
                "POLYMD_ADMIN_KEY=test-admin-key-value",
                "-e",
                "AUTH_SECRET_KEY=0123456789abcdef0123456789abcdef0123456789abcdef",
                "-v",
                f"{volume_name}:/app/data_persist",
                "-v",
                f"{config_file}:/app/polymd.yaml:ro",
                image_tag,
            ],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert run.returncode == 0, run.stderr

        def wait_for_healthz() -> None:
            deadline = time.monotonic() + 30.0
            last_err: Exception | None = None
            while time.monotonic() < deadline:
                try:
                    with urllib.request.urlopen("http://127.0.0.1:18080/healthz", timeout=3) as resp:
                        if resp.status == 200:
                            return
                except (OSError, urllib.error.URLError) as exc:
                    last_err = exc
                    time.sleep(0.5)
            logs = subprocess.run(
                ["docker", "logs", container_name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            inspect = subprocess.run(
                ["docker", "inspect", "--format", "{{json .State}}", container_name],
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            raise AssertionError(
                f"/healthz did not return 200 OK: {last_err}\n"
                f"--- container state ---\n{inspect.stdout}{inspect.stderr}\n"
                f"--- container logs ---\n{logs.stdout}{logs.stderr}"
            )

        wait_for_healthz()

        uid_check = subprocess.run(
            ["docker", "exec", "-u", "polymd", container_name, "id", "-u"],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert uid_check.returncode == 0, uid_check.stderr
        assert uid_check.stdout.strip() == "10001"

        init_check = subprocess.run(
            [
                "docker",
                "exec",
                "-u",
                "polymd",
                container_name,
                "sh",
                "-c",
                "test -f /app/data_persist/polymd.db && printf 'persisted' > /app/data_persist/persist-check.txt",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert init_check.returncode == 0, init_check.stderr

        restart = subprocess.run(
            ["docker", "restart", container_name],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        assert restart.returncode == 0, restart.stderr
        wait_for_healthz()

        persist_check = subprocess.run(
            [
                "docker",
                "exec",
                "-u",
                "polymd",
                container_name,
                "sh",
                "-c",
                "test -f /app/data_persist/polymd.db && cat /app/data_persist/persist-check.txt",
            ],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        assert persist_check.returncode == 0, persist_check.stderr
        assert persist_check.stdout == "persisted"
    finally:
        subprocess.run(["docker", "rm", "-f", container_name], capture_output=True, check=False)
        subprocess.run(["docker", "volume", "rm", "-f", volume_name], capture_output=True, check=False)
        subprocess.run(["docker", "rmi", "-f", image_tag], capture_output=True, check=False)



