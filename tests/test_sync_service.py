"""Tests for CourseSyncService, secret redaction, local source loading, and Git resilience."""

from __future__ import annotations

import base64
import logging
import subprocess
import threading
import time
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path

import pytest

from polymd.config import (
    CourseEntry,
    GitCourseSource,
    LocalCourseSource,
    PathTraversalError,
    PolymdConfig,
)
from polymd.db import (
    SyncStateRepository,
    create_db_engine,
    create_session_factory,
    run_migrations,
)
from polymd.sync.service import CourseSyncService, redact_secrets


def _git(args: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=cwd,
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return proc.stdout.strip()


def _create_bare_repo(
    tmp_path: Path,
    name: str,
    *,
    branch: str = "main",
    files: dict[str, str] | None = None,
) -> tuple[Path, Path, str]:
    """Create a local bare repo and a seeding clone; return (bare_dir, seed_dir, head_sha)."""
    bare_dir = tmp_path / f"{name}.git"
    bare_dir.mkdir(parents=True, exist_ok=True)
    _git(["init", "--bare", f"--initial-branch={branch}"], cwd=bare_dir)

    seed_dir = tmp_path / f"{name}-seed"
    _git(["clone", bare_dir.as_uri(), str(seed_dir)], cwd=tmp_path)
    _git(["checkout", "-B", branch], cwd=seed_dir)
    _git(["config", "user.name", "PolyMD Test"], cwd=seed_dir)
    _git(["config", "user.email", "test@polymd.local"], cwd=seed_dir)

    initial_files = files or {"course.yaml": 'title: "Demo Course"\n', "README.md": "v1\n"}
    for rel, content in initial_files.items():
        target = seed_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    _git(["add", "."], cwd=seed_dir)
    _git(["commit", "-m", "Initial commit"], cwd=seed_dir)
    _git(["push", "-u", "origin", branch], cwd=seed_dir)
    head_sha = _git(["rev-parse", "HEAD"], cwd=seed_dir)
    return bare_dir, seed_dir, head_sha


@pytest.fixture
def sync_repo(tmp_path: Path) -> Iterator[SyncStateRepository]:
    db_path = tmp_path / "db" / "polymd.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    run_migrations(db_url)
    engine = create_db_engine(db_url)
    try:
        session_factory = create_session_factory(engine)
        yield SyncStateRepository(session_factory)
    finally:
        engine.dispose()


class TestRedactSecrets:
    def test_redacts_raw_and_base64_encoded_secrets(self) -> None:
        token = "glpat-super-secret-value-42"
        raw_b64 = base64.b64encode(token.encode("utf-8")).decode("ascii")
        basic_pair = f"x-access-token:{token}"
        basic_b64 = base64.b64encode(basic_pair.encode("utf-8")).decode("ascii")

        message = (
            f"fatal: auth failed for token={token}; "
            f"b64={raw_b64}; header=AUTHORIZATION: basic {basic_b64}"
        )
        sanitized = redact_secrets(message, [token, basic_pair, "", "   "])

        assert token not in sanitized
        assert raw_b64 not in sanitized
        assert basic_b64 not in sanitized
        assert sanitized.count("[REDACTED]") == 3


class TestCourseSyncServiceGit:
    def test_initial_shallow_clone_persists_ok_and_head_sha(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        bare_dir, _seed_dir, head_sha = _create_bare_repo(tmp_path, "intro-py", branch="main")
        data_dir = tmp_path / "data"
        course = CourseEntry(
            slug="intro-py",
            source=GitCourseSource(type="git", url=bare_dir.as_uri(), branch="main"),
        )
        service = CourseSyncService(data_dir, sync_repo)

        result = service.sync_course(course)

        checkout_dir = data_dir / "courses" / "intro-py"
        assert result.course_slug == "intro-py"
        assert result.source_type == "git"
        assert result.status == "ok"
        assert result.commit_sha == head_sha
        assert result.last_error is None
        assert result.course_root == checkout_dir.resolve()
        assert result.synced_at is not None
        assert (checkout_dir / "course.yaml").is_file()
        assert (checkout_dir / "README.md").read_text(encoding="utf-8") == "v1\n"

        persisted = sync_repo.get_state("intro-py")
        assert persisted is not None
        assert persisted.status == "ok"
        assert persisted.source_type == "git"
        assert persisted.commit_sha == head_sha
        assert persisted.last_error is None

    def test_subsequent_sync_fetches_resets_force_push_and_cleans_untracked_files(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        bare_dir, seed_dir, sha_v1 = _create_bare_repo(tmp_path, "adv-py", branch="main")
        data_dir = tmp_path / "data"
        course = CourseEntry(
            slug="adv-py",
            source=GitCourseSource(type="git", url=bare_dir.as_uri(), branch="main"),
        )
        service = CourseSyncService(data_dir, sync_repo)

        first = service.sync_course(course)
        assert first.commit_sha == sha_v1

        # Simulate local drift and untracked file inside checkout.
        checkout_dir = data_dir / "courses" / "adv-py"
        (checkout_dir / "README.md").write_text("local dirty\n", encoding="utf-8")
        untracked = checkout_dir / "stray.tmp"
        untracked.write_text("should be removed\n", encoding="utf-8")

        # Rewrite history on remote (force push) to ensure hard reset handles non-FF updates.
        (seed_dir / "README.md").write_text("v2-force-pushed\n", encoding="utf-8")
        (seed_dir / "extra.md").write_text("new file\n", encoding="utf-8")
        _git(["add", "."], cwd=seed_dir)
        _git(["commit", "--amend", "-m", "Rewritten commit"], cwd=seed_dir)
        _git(["push", "--force", "origin", "main"], cwd=seed_dir)
        sha_v2 = _git(["rev-parse", "HEAD"], cwd=seed_dir)
        assert sha_v2 != sha_v1

        second = service.sync_course(course)

        assert second.status == "ok"
        assert second.commit_sha == sha_v2
        assert (checkout_dir / "README.md").read_text(encoding="utf-8") == "v2-force-pushed\n"
        assert (checkout_dir / "extra.md").read_text(encoding="utf-8") == "new file\n"
        assert not untracked.exists()
        persisted = sync_repo.get_state("adv-py")
        assert persisted is not None
        assert persisted.commit_sha == sha_v2

    def test_subdir_resolves_inside_checkout_and_rejects_escape(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        bare_dir, _seed_dir, head_sha = _create_bare_repo(
            tmp_path,
            "mono-repo",
            files={
                "courses/ml/course.yaml": 'title: "ML"\n',
                "README.md": "monorepo\n",
            },
        )
        data_dir = tmp_path / "data"
        course = CourseEntry(
            slug="ml-course",
            source=GitCourseSource(
                type="git",
                url=bare_dir.as_uri(),
                branch="main",
                subdir="courses/ml",
            ),
        )
        service = CourseSyncService(data_dir, sync_repo)

        result = service.sync_course(course)
        expected_root = (data_dir / "courses" / "ml-course" / "courses" / "ml").resolve()
        assert result.status == "ok"
        assert result.commit_sha == head_sha
        assert result.course_root == expected_root
        assert service.resolve_course_root(course) == expected_root
        assert (expected_root / "course.yaml").is_file()

        escaped_source = GitCourseSource.model_construct(
            type="git",
            url=bare_dir.as_uri(),
            branch="main",
            subdir="../outside",
            token_env=None,
            ssh_key_env=None,
        )
        escaped_course = CourseEntry.model_construct(
            slug="ml-course",
            source=escaped_source,
            listed=True,
            access=course.access,
            webhook_secret_env=None,
        )
        with pytest.raises(PathTraversalError):
            service.resolve_course_root(escaped_course)

        failed = service.sync_course(escaped_course)
        assert failed.status == "error"
        assert failed.course_root is None
        assert failed.last_error is not None

    def test_token_env_uses_ephemeral_extraheader_and_redacts_everywhere(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        token = "glpat-ultra-secret-999"
        basic_pair = f"x-access-token:{token}"
        basic_b64 = base64.b64encode(basic_pair.encode("utf-8")).decode("ascii")
        raw_b64 = base64.b64encode(token.encode("utf-8")).decode("ascii")
        recorded_calls: list[tuple[list[str], Mapping[str, str] | None, float | None]] = []

        def fake_runner(
            args: Sequence[str],
            *,
            cwd: Path | None = None,
            env: Mapping[str, str] | None = None,
            timeout: float | None = None,
        ) -> subprocess.CompletedProcess[str]:
            recorded_calls.append((list(args), env, timeout))
            return subprocess.CompletedProcess(
                args=list(args),
                returncode=128,
                stdout="",
                stderr=(
                    f"fatal: Authentication failed with token={token} "
                    f"and header={basic_b64} and raw={raw_b64}"
                ),
            )

        data_dir = tmp_path / "data"
        course = CourseEntry(
            slug="private-https",
            source=GitCourseSource(
                type="git",
                url="https://git.example.org/org/private.git",
                branch="main",
                token_env="MY_GIT_TOKEN",
            ),
        )
        service = CourseSyncService(
            data_dir,
            sync_repo,
            timeout_seconds=45,
            runner=fake_runner,
            environ={"MY_GIT_TOKEN": token},
        )

        with caplog.at_level(logging.DEBUG, logger="polymd.sync.service"):
            result = service.sync_course(course)

        assert len(recorded_calls) == 1
        argv, env, timeout = recorded_calls[0]
        assert timeout == 45
        assert all(token not in arg for arg in argv)
        assert all(basic_b64 not in arg for arg in argv)
        assert env is not None
        assert env["GIT_TERMINAL_PROMPT"] == "0"
        assert env["GIT_CONFIG_COUNT"] == "1"
        assert env["GIT_CONFIG_KEY_0"] == "http.https://git.example.org/.extraheader"
        assert env["GIT_CONFIG_VALUE_0"] == f"AUTHORIZATION: basic {basic_b64}"

        assert result.status == "error"
        assert result.last_error is not None
        for leaked in (token, basic_b64, raw_b64):
            assert leaked not in result.last_error
            assert leaked not in caplog.text
        assert "[REDACTED]" in result.last_error

        persisted = sync_repo.get_state("private-https")
        assert persisted is not None and persisted.last_error is not None
        assert token not in persisted.last_error
        assert basic_b64 not in persisted.last_error
        assert raw_b64 not in persisted.last_error

    def test_token_env_missing_persists_error_naming_var_not_value(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        course = CourseEntry(
            slug="missing-token",
            source=GitCourseSource(
                type="git",
                url="https://git.example.org/org/private.git",
                token_env="MISSING_TOKEN_VAR",
            ),
        )
        service = CourseSyncService(tmp_path / "data", sync_repo, environ={})

        result = service.sync_course(course)
        assert result.status == "error"
        assert result.last_error is not None
        assert "MISSING_TOKEN_VAR" in result.last_error

    def test_ssh_key_env_sets_git_ssh_command_and_rejects_missing_key_file(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        key_file = tmp_path / "deploy key"
        key_file.write_text("FAKE-PRIVATE-KEY", encoding="utf-8")
        seen_envs: list[Mapping[str, str]] = []

        def fake_runner(
            args: Sequence[str],
            *,
            cwd: Path | None = None,
            env: Mapping[str, str] | None = None,
            timeout: float | None = None,
        ) -> subprocess.CompletedProcess[str]:
            if env is not None:
                seen_envs.append(env)
            if "rev-parse" in args:
                return subprocess.CompletedProcess(list(args), 0, stdout="deadbeef\n", stderr="")
            return subprocess.CompletedProcess(list(args), 0, stdout="", stderr="")

        course = CourseEntry(
            slug="private-ssh",
            source=GitCourseSource(
                type="git",
                url="git@git.example.org:org/private.git",
                ssh_key_env="MY_SSH_KEY",
            ),
        )
        service = CourseSyncService(
            tmp_path / "data",
            sync_repo,
            runner=fake_runner,
            environ={"MY_SSH_KEY": str(key_file)},
        )

        result = service.sync_course(course)
        assert result.status == "ok"
        assert result.commit_sha == "deadbeef"
        assert seen_envs
        ssh_cmd = seen_envs[0]["GIT_SSH_COMMAND"]
        assert "IdentitiesOnly=yes" in ssh_cmd
        assert "BatchMode=yes" in ssh_cmd
        assert "StrictHostKeyChecking=accept-new" in ssh_cmd
        assert key_file.as_posix() in ssh_cmd
        assert seen_envs[0]["GIT_TERMINAL_PROMPT"] == "0"

        missing_key_course = CourseEntry(
            slug="missing-ssh-key",
            source=GitCourseSource(
                type="git",
                url="git@git.example.org:org/private.git",
                ssh_key_env="MISSING_SSH_KEY",
            ),
        )
        bad_service = CourseSyncService(
            tmp_path / "data",
            sync_repo,
            runner=fake_runner,
            environ={"MISSING_SSH_KEY": str(tmp_path / "no-such-key")},
        )
        bad_result = bad_service.sync_course(missing_key_course)
        assert bad_result.status == "error"
        assert bad_result.last_error is not None
        assert "SSH key" in bad_result.last_error

    def test_failed_initial_clone_removes_partial_checkout(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        data_dir = tmp_path / "data"
        partial_dir = data_dir / "courses" / "broken-init"

        def failing_clone_runner(
            args: Sequence[str],
            *,
            cwd: Path | None = None,
            env: Mapping[str, str] | None = None,
            timeout: float | None = None,
        ) -> subprocess.CompletedProcess[str]:
            # Simulate Git creating a partial directory before failing.
            partial_dir.mkdir(parents=True, exist_ok=True)
            (partial_dir / "partial.pack").write_text("incomplete", encoding="utf-8")
            return subprocess.CompletedProcess(
                list(args),
                returncode=128,
                stdout="",
                stderr="fatal: repository not found",
            )

        course = CourseEntry(
            slug="broken-init",
            source=GitCourseSource(type="git", url="https://git.example.org/missing.git"),
        )
        service = CourseSyncService(data_dir, sync_repo, runner=failing_clone_runner)

        result = service.sync_course(course)
        assert result.status == "error"
        assert result.commit_sha is None
        assert result.course_root is None
        assert not partial_dir.exists()

    def test_failed_subsequent_pull_preserves_checkout_and_prior_sha_on_error_and_timeout(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        bare_dir, _seed_dir, sha_v1 = _create_bare_repo(tmp_path, "resilient-course")
        data_dir = tmp_path / "data"
        course = CourseEntry(
            slug="resilient-course",
            source=GitCourseSource(type="git", url=bare_dir.as_uri(), branch="main"),
        )
        service = CourseSyncService(data_dir, sync_repo)

        first = service.sync_course(course)
        assert first.status == "ok"
        assert first.commit_sha == sha_v1
        checkout_dir = data_dir / "courses" / "resilient-course"
        assert (checkout_dir / "README.md").read_text(encoding="utf-8") == "v1\n"

        # Break subsequent pull via timeout containing a secret value.
        secret = "tok-timeout-secret-77"

        def timeout_runner(
            args: Sequence[str],
            *,
            cwd: Path | None = None,
            env: Mapping[str, str] | None = None,
            timeout: float | None = None,
        ) -> subprocess.CompletedProcess[str]:
            raise subprocess.TimeoutExpired(
                cmd=list(args),
                timeout=timeout or 10,
                output="",
                stderr=f"hung authenticating {secret}",
            )

        timeout_course = CourseEntry(
            slug="resilient-course",
            source=GitCourseSource(
                type="git",
                url="https://git.example.org/org/repo.git",
                branch="main",
                token_env="TO_TOKEN",
            ),
        )
        timeout_service = CourseSyncService(
            data_dir,
            sync_repo,
            timeout_seconds=7,
            runner=timeout_runner,
            environ={"TO_TOKEN": secret},
        )
        res = timeout_service.sync_course(timeout_course)

        assert res.status == "error"
        assert res.commit_sha == sha_v1
        assert res.course_root is None
        assert res.last_error is not None
        assert "timed out" in res.last_error.lower()
        assert secret not in res.last_error
        # Last good checkout remains intact on disk.
        assert (checkout_dir / "README.md").read_text(encoding="utf-8") == "v1\n"
        persisted = sync_repo.get_state("resilient-course")
        assert persisted is not None
        assert persisted.status == "error"
        assert persisted.commit_sha == sha_v1

    def test_per_course_locks_serialize_same_slug_and_allow_distinct_slugs(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        state_lock = threading.Lock()
        active_by_slug: dict[str, int] = {}
        max_active_same_slug = 0
        distinct_overlap = threading.Event()
        both_in_flight = threading.Event()

        def tracking_runner(
            args: Sequence[str],
            *,
            cwd: Path | None = None,
            env: Mapping[str, str] | None = None,
            timeout: float | None = None,
        ) -> subprocess.CompletedProcess[str]:
            nonlocal max_active_same_slug
            if "clone" in args:
                slug = Path(args[-1]).name
                with state_lock:
                    active_by_slug[slug] = active_by_slug.get(slug, 0) + 1
                    max_active_same_slug = max(max_active_same_slug, active_by_slug[slug])
                    if active_by_slug.get("course-a", 0) >= 1 and active_by_slug.get(
                        "course-b", 0
                    ) >= 1:
                        both_in_flight.set()
                        distinct_overlap.set()
                if slug in ("course-a", "course-b"):
                    both_in_flight.wait(timeout=1.5)
                else:
                    time.sleep(0.1)
                with state_lock:
                    active_by_slug[slug] -= 1
                return subprocess.CompletedProcess(list(args), 0, stdout="", stderr="")
            return subprocess.CompletedProcess(list(args), 0, stdout="abc123\n", stderr="")

        service = CourseSyncService(tmp_path / "data", sync_repo, runner=tracking_runner)
        same_course = CourseEntry(
            slug="same-slug",
            source=GitCourseSource(type="git", url="https://git.example.org/same.git"),
        )
        t1 = threading.Thread(target=service.sync_course, args=(same_course,))
        t2 = threading.Thread(target=service.sync_course, args=(same_course,))
        t1.start()
        t2.start()
        t1.join(timeout=5)
        t2.join(timeout=5)
        assert max_active_same_slug == 1

        course_a = CourseEntry(
            slug="course-a",
            source=GitCourseSource(type="git", url="https://git.example.org/a.git"),
        )
        course_b = CourseEntry(
            slug="course-b",
            source=GitCourseSource(type="git", url="https://git.example.org/b.git"),
        )
        ta = threading.Thread(target=service.sync_course, args=(course_a,))
        tb = threading.Thread(target=service.sync_course, args=(course_b,))
        ta.start()
        tb.start()
        ta.join(timeout=5)
        tb.join(timeout=5)
        assert distinct_overlap.is_set()

    def test_sync_all_continues_past_individual_failures(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        bare_ok, _seed_dir, sha_ok = _create_bare_repo(tmp_path, "healthy-git")
        local_ok_dir = tmp_path / "local-ok"
        local_ok_dir.mkdir()
        (local_ok_dir / "course.yaml").write_text('title: "Local OK"\n', encoding="utf-8")

        config = PolymdConfig(
            courses=[
                CourseEntry(
                    slug="bad-local",
                    source=LocalCourseSource(type="local", path=str(tmp_path / "nope")),
                ),
                CourseEntry(
                    slug="healthy-git",
                    source=GitCourseSource(type="git", url=bare_ok.as_uri(), branch="main"),
                ),
                CourseEntry(
                    slug="healthy-local",
                    source=LocalCourseSource(
                        type="local",
                        path="local-ok",
                        resolved_path=local_ok_dir,
                    ),
                ),
            ]
        )
        service = CourseSyncService(tmp_path / "data", sync_repo)

        results = service.sync_all(config)

        assert set(results.keys()) == {"bad-local", "healthy-git", "healthy-local"}
        assert results["bad-local"].status == "error"
        assert results["healthy-git"].status == "ok"
        assert results["healthy-git"].commit_sha == sha_ok
        assert results["healthy-local"].status == "local"


class TestCourseSyncServiceLocal:
    def test_valid_local_source_persists_local_status(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        course_dir = tmp_path / "my-local-course"
        course_dir.mkdir()
        (course_dir / "course.yaml").write_text('title: "Local"\n', encoding="utf-8")

        course = CourseEntry(
            slug="local-demo",
            source=LocalCourseSource(
                type="local",
                path="../my-local-course",
                resolved_path=course_dir,
            ),
        )
        service = CourseSyncService(tmp_path / "data", sync_repo)

        result = service.sync_course(course)

        assert result.course_slug == "local-demo"
        assert result.source_type == "local"
        assert result.status == "local"
        assert result.commit_sha is None
        assert result.last_error is None
        assert result.course_root == course_dir.resolve()
        assert service.resolve_course_root(course) == course_dir.resolve()

        persisted = sync_repo.get_state("local-demo")
        assert persisted is not None
        assert persisted.source_type == "local"
        assert persisted.status == "local"

    def test_missing_local_directory_or_manifest_persists_error(
        self,
        tmp_path: Path,
        sync_repo: SyncStateRepository,
    ) -> None:
        missing_dir = tmp_path / "does-not-exist"
        empty_dir = tmp_path / "empty-course"
        empty_dir.mkdir()

        service = CourseSyncService(tmp_path / "data", sync_repo)

        missing_course = CourseEntry(
            slug="missing-dir",
            source=LocalCourseSource(type="local", path=str(missing_dir)),
        )
        res_missing = service.sync_course(missing_course)
        assert res_missing.source_type == "local"
        assert res_missing.status == "error"
        assert res_missing.course_root is None
        assert res_missing.last_error is not None
        assert "not found" in res_missing.last_error.lower()

        no_manifest_course = CourseEntry(
            slug="no-manifest",
            source=LocalCourseSource(type="local", path=str(empty_dir)),
        )
        res_no_manifest = service.sync_course(no_manifest_course)
        assert res_no_manifest.source_type == "local"
        assert res_no_manifest.status == "error"
        assert res_no_manifest.course_root is None
        assert res_no_manifest.last_error is not None
        assert "course.yaml" in res_no_manifest.last_error

        persisted_missing = sync_repo.get_state("missing-dir")
        persisted_no_manifest = sync_repo.get_state("no-manifest")
        assert persisted_missing is not None and persisted_missing.status == "error"
        assert persisted_no_manifest is not None and persisted_no_manifest.status == "error"
