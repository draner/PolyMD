"""Multi-course Git synchronization service, local source validator, and secret redaction."""

from __future__ import annotations

import base64
import logging
import os
import shlex
import shutil
import stat
import subprocess
import threading
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol
from urllib.parse import urlsplit

from polymd.config import (
    ConfigError,
    CourseEntry,
    GitCourseSource,
    LocalCourseSource,
    PolymdConfig,
    resolve_env_secret,
    resolve_safe_path,
)
from polymd.db import SyncSourceType, SyncStateRepository, SyncStatus

logger = logging.getLogger(__name__)

_REDACTED = "[REDACTED]"


class SubprocessRunner(Protocol):
    """Injectable subprocess execution boundary for Git commands."""

    def __call__(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None = None,
        env: Mapping[str, str] | None = None,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]: ...


def default_subprocess_runner(
    args: Sequence[str],
    *,
    cwd: Path | None = None,
    env: Mapping[str, str] | None = None,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Execute a subprocess safely with ``shell=False`` and UTF-8 decoding."""
    return subprocess.run(
        list(args),
        cwd=cwd,
        env=dict(env) if env is not None else None,
        timeout=timeout,
        shell=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


@dataclass(frozen=True)
class SyncResult:
    """Immutable outcome of syncing a single Course Source."""

    course_slug: str
    source_type: SyncSourceType
    status: SyncStatus
    commit_sha: str | None = None
    last_error: str | None = None
    course_root: Path | None = None
    synced_at: datetime | None = None


def redact_secrets(text: str, secrets: Iterable[str]) -> str:
    """Replace every non-empty secret and its base64-encoded form with ``[REDACTED]``."""
    if not text:
        return text

    candidates: set[str] = set()
    for secret in secrets:
        if not secret or not secret.strip():
            continue
        candidates.add(secret)
        encoded = base64.b64encode(secret.encode("utf-8")).decode("ascii")
        if encoded:
            candidates.add(encoded)

    if not candidates:
        return text

    result = text
    for candidate in sorted(candidates, key=len, reverse=True):
        if candidate in result:
            result = result.replace(candidate, _REDACTED)
    return result


def _remove_tree(path: Path) -> None:
    """Remove a directory tree, clearing Windows read-only flags (e.g., Git pack files)."""
    if not path.exists():
        return

    def _on_exc(func: object, target: str, _exc: BaseException) -> None:
        os.chmod(target, stat.S_IWRITE)
        if callable(func):
            func(target)

    shutil.rmtree(path, onexc=_on_exc)


class CourseSyncService:
    """Synchronize Git and local Course Sources and persist Sync State."""

    def __init__(
        self,
        data_dir: str | Path,
        sync_repo: SyncStateRepository,
        *,
        timeout_seconds: int = 120,
        runner: SubprocessRunner | None = None,
        environ: Mapping[str, str] | None = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.courses_dir = self.data_dir / "courses"
        self._sync_repo = sync_repo
        self._timeout_seconds = timeout_seconds
        self._runner: SubprocessRunner = runner or default_subprocess_runner
        self._environ = environ
        self._locks_guard = threading.Lock()
        self._course_locks: dict[str, threading.Lock] = {}

    def _get_lock(self, course_slug: str) -> threading.Lock:
        with self._locks_guard:
            lock = self._course_locks.get(course_slug)
            if lock is None:
                lock = threading.Lock()
                self._course_locks[course_slug] = lock
            return lock

    def resolve_course_root(self, course: CourseEntry) -> Path:
        """Resolve the filesystem root directory containing ``course.yaml``."""
        if isinstance(course.source, LocalCourseSource):
            if course.source.resolved_path is not None:
                return course.source.resolved_path.resolve()
            return Path(course.source.path).resolve()
        return resolve_safe_path(self.courses_dir / course.slug, course.source.subdir)

    def _base_env(self) -> dict[str, str]:
        env = dict(os.environ if self._environ is None else self._environ)
        env["GIT_TERMINAL_PROMPT"] = "0"
        return env

    def _run_git(
        self,
        args: Sequence[str],
        *,
        cwd: Path | None,
        env: Mapping[str, str],
        secrets: Sequence[str],
    ) -> str:
        try:
            proc = self._runner(
                ["git", *args],
                cwd=cwd,
                env=env,
                timeout=self._timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            stderr = exc.stderr.decode("utf-8", errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
            stdout = exc.stdout.decode("utf-8", errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
            extra = (stderr or stdout).strip()
            msg = f"git command timed out after {self._timeout_seconds}s"
            if extra:
                msg = f"{msg}: {extra}"
            raise RuntimeError(redact_secrets(msg, secrets)) from None

        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or f"git exited with status {proc.returncode}").strip()
            raise RuntimeError(redact_secrets(detail, secrets))
        return (proc.stdout or "").strip()

    def sync_all(self, config: PolymdConfig) -> dict[str, SyncResult]:
        """Synchronize all Courses declared in ``config``, isolating per-Course failures."""
        results: dict[str, SyncResult] = {}
        for course in config.courses:
            try:
                results[course.slug] = self.sync_course(course)
            except Exception as exc:  # noqa: BLE001 — isolate failures across courses
                source_type: SyncSourceType = (
                    "local" if isinstance(course.source, LocalCourseSource) else "git"
                )
                error_msg = str(exc)
                logger.warning("Unexpected sync error for course '%s': %s", course.slug, error_msg)
                prior = self._sync_repo.get_state(course.slug)
                prior_sha = prior.commit_sha if prior is not None and source_type == "git" else None
                record = self._sync_repo.upsert_state(
                    course.slug,
                    source_type,
                    "error",
                    commit_sha=prior_sha,
                    last_error=error_msg,
                )
                results[course.slug] = SyncResult(
                    course_slug=course.slug,
                    source_type=source_type,
                    status="error",
                    commit_sha=record.commit_sha,
                    last_error=record.last_error,
                    course_root=None,
                    synced_at=record.last_synced_at,
                )
        return results

    def sync_course(self, course: CourseEntry) -> SyncResult:
        """Synchronize a single Course Source under its per-``course_slug`` lock."""
        lock = self._get_lock(course.slug)
        with lock:
            if isinstance(course.source, LocalCourseSource):
                return self._sync_local_course(course)
            return self._sync_git_course(course, course.source)

    def _sync_local_course(self, course: CourseEntry) -> SyncResult:
        root = self.resolve_course_root(course)
        if not root.is_dir():
            error = f"Local course directory not found: {root}"
            logger.warning("Sync failed for local course '%s': %s", course.slug, error)
            record = self._sync_repo.upsert_state(
                course.slug,
                "local",
                "error",
                commit_sha=None,
                last_error=error,
            )
            return SyncResult(
                course_slug=course.slug,
                source_type="local",
                status="error",
                commit_sha=None,
                last_error=error,
                course_root=None,
                synced_at=record.last_synced_at,
            )

        manifest_path = root / "course.yaml"
        if not manifest_path.is_file():
            error = f"Missing course.yaml in local course directory: {root}"
            logger.warning("Sync failed for local course '%s': %s", course.slug, error)
            record = self._sync_repo.upsert_state(
                course.slug,
                "local",
                "error",
                commit_sha=None,
                last_error=error,
            )
            return SyncResult(
                course_slug=course.slug,
                source_type="local",
                status="error",
                commit_sha=None,
                last_error=error,
                course_root=None,
                synced_at=record.last_synced_at,
            )

        record = self._sync_repo.upsert_state(
            course.slug,
            "local",
            "local",
            commit_sha=None,
            last_error=None,
        )
        return SyncResult(
            course_slug=course.slug,
            source_type="local",
            status="local",
            commit_sha=None,
            last_error=None,
            course_root=root,
            synced_at=record.last_synced_at,
        )

    def _prepare_git_auth(self, source: GitCourseSource) -> tuple[dict[str, str], list[str]]:
        env = self._base_env()
        secrets: list[str] = []

        if source.token_env is not None:
            token = resolve_env_secret(source.token_env, required=True, environ=self._environ)
            assert token is not None
            basic_pair = f"x-access-token:{token}"
            secrets.extend([token, basic_pair])
            parsed = urlsplit(source.url)
            if parsed.scheme in ("http", "https") and parsed.netloc:
                basic_b64 = base64.b64encode(basic_pair.encode("utf-8")).decode("ascii")
                env["GIT_CONFIG_COUNT"] = "1"
                env["GIT_CONFIG_KEY_0"] = f"http.{parsed.scheme}://{parsed.netloc}/.extraheader"
                env["GIT_CONFIG_VALUE_0"] = f"AUTHORIZATION: basic {basic_b64}"
            else:
                raise ValueError(
                    f"token_env '{source.token_env}' requires an http:// or https:// Git URL."
                )

        if source.ssh_key_env is not None:
            key_path_str = resolve_env_secret(
                source.ssh_key_env,
                required=True,
                environ=self._environ,
            )
            assert key_path_str is not None
            key_path = Path(key_path_str)
            if not key_path.is_file():
                raise FileNotFoundError(
                    f"SSH key file referenced by '{source.ssh_key_env}' does not exist."
                )
            quoted_key = shlex.quote(key_path.as_posix())
            env["GIT_SSH_COMMAND"] = (
                f"ssh -i {quoted_key} -o IdentitiesOnly=yes "
                "-o BatchMode=yes -o StrictHostKeyChecking=accept-new"
            )

        return env, secrets

    def _sync_git_course(self, course: CourseEntry, source: GitCourseSource) -> SyncResult:
        checkout_dir = self.courses_dir / course.slug
        had_checkout = (checkout_dir / ".git").exists()
        prior_state = self._sync_repo.get_state(course.slug)
        prior_commit_sha = prior_state.commit_sha if prior_state is not None else None
        env: dict[str, str] = self._base_env()
        secrets: list[str] = []

        try:
            env, secrets = self._prepare_git_auth(source)
            self.courses_dir.mkdir(parents=True, exist_ok=True)
            if had_checkout:
                self._run_git(
                    ["fetch", "--depth", "1", "origin", source.branch],
                    cwd=checkout_dir,
                    env=env,
                    secrets=secrets,
                )
                self._run_git(
                    ["reset", "--hard", "FETCH_HEAD"],
                    cwd=checkout_dir,
                    env=env,
                    secrets=secrets,
                )
                self._run_git(["clean", "-fd"], cwd=checkout_dir, env=env, secrets=secrets)
            else:
                self._run_git(
                    [
                        "clone",
                        "--depth",
                        "1",
                        "--single-branch",
                        "--branch",
                        source.branch,
                        source.url,
                        str(checkout_dir),
                    ],
                    cwd=self.courses_dir,
                    env=env,
                    secrets=secrets,
                )
            commit_sha = self._run_git(
                ["rev-parse", "HEAD"],
                cwd=checkout_dir,
                env=env,
                secrets=secrets,
            )
            course_root = self.resolve_course_root(course)
        except (ConfigError, OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            error_msg = redact_secrets(str(exc), secrets)
            if not had_checkout:
                _remove_tree(checkout_dir)
                persisted_sha = None
            else:
                persisted_sha = prior_commit_sha
            logger.warning("Sync failed for git course '%s': %s", course.slug, error_msg)
            record = self._sync_repo.upsert_state(
                course.slug,
                "git",
                "error",
                commit_sha=persisted_sha,
                last_error=error_msg,
            )
            return SyncResult(
                course_slug=course.slug,
                source_type="git",
                status="error",
                commit_sha=record.commit_sha,
                last_error=record.last_error,
                course_root=None,
                synced_at=record.last_synced_at,
            )

        record = self._sync_repo.upsert_state(
            course.slug,
            "git",
            "ok",
            commit_sha=commit_sha,
            last_error=None,
        )
        return SyncResult(
            course_slug=course.slug,
            source_type="git",
            status="ok",
            commit_sha=record.commit_sha,
            last_error=None,
            course_root=course_root,
            synced_at=record.last_synced_at,
        )
