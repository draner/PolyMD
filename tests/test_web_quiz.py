"""End-to-end HTTP tests for interactive quiz UI and server-side grading APIs."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from polymd.config import (
    CourseAccessConfig,
    CourseEntry,
    LocalCourseSource,
    PlatformConfig,
    PolymdConfig,
    RuntimeSettings,
)
from polymd.web import create_app


class _ManualClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


def _build_config(
    tmp_path: Path,
    courses: list[CourseEntry],
    *,
    default_language: str = "en",
) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Portal",
            subtitle="Quiz Academy",
            default_language=default_language,  # type: ignore[arg-type]
            data_dir=str(tmp_path / "data"),
            sync_on_startup=False,
        ),
        courses=courses,
    )


def _dev_settings(tmp_path: Path) -> RuntimeSettings:
    return RuntimeSettings(
        env="development",
        cookie_secure=False,
        auth_secret_key="dev-secret-key-with-at-least-thirty-two-bytes!",
        polymd_admin_key="super-secret-admin",
        database_url=f"sqlite:///{(tmp_path / 'data' / 'quiz.db').resolve().as_posix()}",
    )


def _write_quiz_course(
    tmp_path: Path,
    slug: str,
    *,
    language: str = "en",
    first_session_open: bool = True,
    unlock_all: bool = False,
    formative_quiz_md: str | None = None,
    final_exam_md: str | None = None,
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "lesson.md").write_text(
        "---\ntitle: Intro\n---\n\n# Intro\n\nLesson body.\n",
        encoding="utf-8",
    )

    quiz_content = formative_quiz_md or (
        "---\n"
        'title: "Session 1 Check"\n'
        "single_attempt: false\n"
        "---\n\n"
        "## Core Concepts\n\n"
        "#### Question 1: HTTP Status\n"
        "**Which status code indicates a resource was not found?**\n"
        "- [ ] A) 200\n"
        "- [ ] B) 404\n"
        "- [ ] C) 500\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* HTTP 404 signals the target resource does not exist.\n\n"
        "#### Question 2: Idempotency\n"
        "**Which HTTP method is defined as safe and idempotent?**\n"
        "- [ ] A) POST\n"
        "- [ ] B) GET\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* GET retrieves data without side effects.\n"
    )
    (course_dir / "s1" / "quiz.md").write_text(quiz_content, encoding="utf-8")

    assessments_yaml = ""
    if final_exam_md is not None:
        (course_dir / "assessments").mkdir(parents=True, exist_ok=True)
        (course_dir / "assessments" / "final_exam.md").write_text(
            final_exam_md,
            encoding="utf-8",
        )
        assessments_yaml = (
            "assessments:\n"
            '  final_exam: "assessments/final_exam.md"\n'
        )

    manifest_yaml = (
        'schema_version: "1"\n'
        f'title: "Quiz Course {slug}"\n'
        f"language: {language}\n"
        "defaults:\n"
        f"  first_session_open: {'true' if first_session_open else 'false'}\n"
        f"  unlock_all: {'true' if unlock_all else 'false'}\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "Session One"\n'
        '    lesson: "s1/lesson.md"\n'
        '    quiz: "s1/quiz.md"\n'
        f"{assessments_yaml}"
    )
    (course_dir / "course.yaml").write_text(manifest_yaml, encoding="utf-8")
    return course_dir


def test_session_quiz_submit_grades_server_side_and_allows_repeat_attempts(
    tmp_path: Path,
) -> None:
    course_dir = _write_quiz_course(tmp_path, "web-101")
    course = CourseEntry(
        slug="web-101",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    app = create_app(_build_config(tmp_path, [course]), _dev_settings(tmp_path))

    with TestClient(app) as client:
        # Submit partial correct answers with spoofed client score fields.
        resp1 = client.post(
            "/api/c/web-101/quiz/submit",
            json={
                "session_id": "s1",
                "student_name": "  Alice   Martin ",
                "answers": {"1": "b", "2": "A"},
                "score": 999,
                "total": 100,
                "percentage": 100,
            },
            headers={"X-Forwarded-For": "198.51.100.5"},
        )
        assert resp1.status_code == 200
        body1 = resp1.json()
        assert body1["quiz_id"] == "s1"
        assert body1["student_name"] == "Alice Martin"
        assert body1["score"] == 1.0
        assert body1["total"] == 2.0
        assert body1["percentage"] == 50.0
        assert body1["raw_points"] == 1.0
        assert isinstance(body1["submission_id"], int)
        assert len(body1["results"]) == 2
        assert body1["results"][0] == {
            "number": 1,
            "title": "HTTP Status",
            "selected_answer": "B",
            "correct_answer": "B",
            "is_correct": True,
            "is_bonus": False,
            "explanation": "HTTP 404 signals the target resource does not exist.",
        }
        assert body1["results"][1]["is_correct"] is False
        assert body1["results"][1]["selected_answer"] == "A"
        assert body1["results"][1]["correct_answer"] == "B"

        # Formative quiz (single_attempt: false) permits repeat submission.
        resp2 = client.post(
            "/api/c/web-101/quiz/submit",
            json={
                "session_id": "s1",
                "student_name": "Alice Martin",
                "answers": {"1": "B", "2": "B"},
            },
        )
        assert resp2.status_code == 200
        body2 = resp2.json()
        assert body2["submission_id"] != body1["submission_id"]
        assert body2["score"] == 2.0
        assert body2["percentage"] == 100.0

        # Both submissions are persisted and scoped to course_slug.
        state = app.state.polymd
        stored = state.quiz_repo.list_submissions("web-101", quiz_id="s1")
        assert len(stored) == 2
        assert stored[0].course_slug == "web-101"
        assert state.quiz_repo.list_submissions("other-course") == []


def test_final_exam_bonus_cap_single_attempt_and_cross_course_isolation(
    tmp_path: Path,
) -> None:
    capped_exam = (
        "---\n"
        'title: "Final Exam"\n'
        "single_attempt: true\n"
        "max_score: 2\n"
        "bonus_from: 3\n"
        "---\n\n"
        "#### Question 1: One\n"
        "**1 + 1?**\n"
        "- [ ] A) 2\n"
        "- [ ] B) 3\n\n"
        "> **Answer: A**\n\n"
        "#### Question 2: Two\n"
        "**2 + 2?**\n"
        "- [ ] A) 3\n"
        "- [ ] B) 4\n\n"
        "> **Answer: B**\n\n"
        "#### Question 3: Bonus\n"
        "**Bonus question?**\n"
        "- [ ] A) Yes\n"
        "- [ ] B) No\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* Bonus point offsets a missed core question.\n"
    )
    uncapped_exam = (
        "---\n"
        'title: "Examen Final"\n'
        "single_attempt: true\n"
        "max_score: null\n"
        "bonus_from: 2\n"
        "---\n\n"
        "#### Question 1: Base\n"
        "**Question de base ?**\n"
        "- [x] A) Oui\n"
        "- [ ] B) Non\n\n"
        "#### Question 2: Bonus\n"
        "**Question bonus ?**\n"
        "- [ ] A) Non\n"
        "- [x] B) Oui\n"
    )

    dir_a = _write_quiz_course(
        tmp_path,
        "course-a",
        language="en",
        first_session_open=False,
        final_exam_md=capped_exam,
    )
    dir_b = _write_quiz_course(
        tmp_path,
        "course-b",
        language="fr",
        first_session_open=True,
        final_exam_md=uncapped_exam,
    )
    course_a = CourseEntry(
        slug="course-a",
        source=LocalCourseSource(path=str(dir_a), resolved_path=dir_a),
        listed=True,
    )
    course_b = CourseEntry(
        slug="course-b",
        source=LocalCourseSource(path=str(dir_b), resolved_path=dir_b),
        listed=True,
    )
    app = create_app(_build_config(tmp_path, [course_a, course_b]), _dev_settings(tmp_path))

    with TestClient(app) as client:
        # Final exam is NOT locked by drip_states even when first_session_open=False.
        resp_a = client.post(
            "/api/c/course-a/quiz/final/submit",
            json={
                "student_name": "Élodie Martin",
                "answers": {"1": "A", "2": "B", "3": "A"},
            },
        )
        assert resp_a.status_code == 200
        data_a = resp_a.json()
        assert data_a["quiz_id"] == "final_exam"
        assert data_a["raw_points"] == 3.0
        assert data_a["score"] == 2.0  # capped at max_score=2
        assert data_a["total"] == 2.0
        assert data_a["percentage"] == 100.0
        assert data_a["results"][2]["is_bonus"] is True
        assert "Bonus point" in data_a["results"][2]["explanation"]

        # Equivalent Normalized Student Key triggers 409 Conflict (EN message).
        for variant in ("Martin elodie", "ELODIE MARTIN", "elodie   martin", "martin Élodie"):
            dup = client.post(
                "/api/c/course-a/quiz/final/submit",
                json={"student_name": variant, "answers": {"1": "A", "2": "B"}},
            )
            assert dup.status_code == 409
            assert "already been recorded" in dup.json()["detail"]

        # Single hyphenated token is rejected by full-name validator (at least 2 words).
        bad_single_token = client.post(
            "/api/c/course-a/quiz/final/submit",
            json={"student_name": "ELODIE-MARTIN", "answers": {"1": "A", "2": "B"}},
        )
        assert bad_single_token.status_code == 400

        # Same student in course-b is NOT blocked (course_slug isolation).
        # Uncapped bonus: 2 raw points over 1 regular question -> 200%.
        resp_b = client.post(
            "/api/c/course-b/quiz/final/submit",
            json={"student_name": "Élodie Martin", "answers": {"1": "A", "2": "B"}},
        )
        assert resp_b.status_code == 200
        data_b = resp_b.json()
        assert data_b["score"] == 2.0
        assert data_b["total"] == 1.0
        assert data_b["percentage"] == 200.0

        # Duplicate on French course returns localized FR 409 error.
        dup_b = client.post(
            "/api/c/course-b/quiz/final/submit",
            json={"student_name": "Martin Elodie", "answers": {"1": "A"}},
        )
        assert dup_b.status_code == 409
        assert "déjà été enregistrée" in dup_b.json()["detail"]


def test_quiz_api_enforces_auth_drip_validation_rate_limit_and_404s(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STU_QZ", "stu-qz")
    monkeypatch.setenv("DEMO_QZ", "demo-qz")
    monkeypatch.setenv("TCH_QZ", "tch-qz")

    course_dir = _write_quiz_course(
        tmp_path,
        "locked-fr",
        language="fr",
        first_session_open=False,
    )
    course = CourseEntry(
        slug="locked-fr",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
        access=CourseAccessConfig(
            mode="password",
            student_password_env="STU_QZ",
            demo_password_env="DEMO_QZ",
            teacher_password_env="TCH_QZ",
        ),
    )
    clock = _ManualClock()
    app = create_app(_build_config(tmp_path, [course]), _dev_settings(tmp_path), now_fn=clock)

    with TestClient(app) as client:
        # Unknown course -> 404.
        assert (
            client.post(
                "/api/c/missing/quiz/submit",
                json={"session_id": "s1", "student_name": "Alice Martin", "answers": {}},
            ).status_code
            == 404
        )

        # Unauthenticated password-mode course -> 401 JSON (not 303 redirect).
        unauth_session = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
        )
        assert unauth_session.status_code == 401
        assert "detail" in unauth_session.json()

        unauth_final = client.post(
            "/api/c/locked-fr/quiz/final/submit",
            json={"student_name": "Alice Martin", "answers": {"1": "B"}},
        )
        assert unauth_final.status_code == 401

        # Student cookie (Path=/) reaches /api/c/... and hits Drip Content 403 lock.
        assert (
            client.post(
                "/c/locked-fr/login",
                data={"password": "stu-qz"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        locked_resp = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
        )
        assert locked_resp.status_code == 403

        # Unconfigured final_exam -> 404.
        assert (
            client.post(
                "/api/c/locked-fr/quiz/final/submit",
                json={"student_name": "Alice Martin", "answers": {"1": "B"}},
            ).status_code
            == 404
        )

        # Unknown session -> 404.
        assert (
            client.post(
                "/api/c/locked-fr/quiz/submit",
                json={"session_id": "s99", "student_name": "Alice Martin", "answers": {}},
            ).status_code
            == 404
        )

        # Demo role bypasses Drip Content lock on quiz submit API.
        assert (
            client.post(
                "/c/locked-fr/login",
                data={"password": "demo-qz"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        invalid_name = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice123", "answers": {"1": "B"}},
            headers={"X-Forwarded-For": "203.0.113.55"},
        )
        assert invalid_name.status_code == 400
        assert "nom complet valide" in invalid_name.json()["detail"]

        # Malformed body missing required student_name -> 422.
        assert (
            client.post(
                "/api/c/locked-fr/quiz/submit",
                json={"session_id": "s1"},
                headers={"X-Forwarded-For": "203.0.113.55"},
            ).status_code
            == 422
        )

        # Valid demo submission succeeds (counts as request #2 in quiz rate limiter).
        demo_ok = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
            headers={"X-Forwarded-For": "203.0.113.55"},
        )
        assert demo_ok.status_code == 200

        # Exhaust remaining 18 requests in 20/60s window; 21st returns 429 + Retry-After.
        for _ in range(18):
            r = client.post(
                "/api/c/locked-fr/quiz/submit",
                json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
                headers={"X-Forwarded-For": "203.0.113.55"},
            )
            assert r.status_code == 200

        limited = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
            headers={"X-Forwarded-For": "203.0.113.55"},
        )
        assert limited.status_code == 429
        assert int(limited.headers["retry-after"]) > 0
        assert "Trop de soumissions" in limited.json()["detail"]

        # After window passes, teacher can submit again.
        clock.advance(61.0)
        assert (
            client.post(
                "/c/locked-fr/login",
                data={"password": "tch-qz"},
                follow_redirects=False,
            ).status_code
            == 303
        )
        recovered = client.post(
            "/api/c/locked-fr/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "B"}},
            headers={"X-Forwarded-For": "203.0.113.55"},
        )
        assert recovered.status_code == 200


def test_session_quiz_api_rejects_missing_and_traversal_quiz_path(tmp_path: Path) -> None:
    course_dir = tmp_path / "escape_quiz"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "secret_quiz.md"
    outside.write_text(
        "#### Question 1: Leak\n**Secret?**\n- [x] A) Yes\n- [ ] B) No\n",
        encoding="utf-8",
    )
    # Create a symlink inside the course pointing outside to test resolve_safe_path confinement.
    link_path = course_dir / "s1" / "quiz.md"
    try:
        link_path.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this Windows host")

    (course_dir / "course.yaml").write_text(
        'schema_version: "1"\n'
        'title: "Escape Quiz"\n'
        "language: en\n"
        "sessions:\n"
        '  - id: "s1"\n'
        '    title: "S1"\n'
        '    quiz: "s1/quiz.md"\n',
        encoding="utf-8",
    )
    course = CourseEntry(
        slug="escape-quiz",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    app = create_app(_build_config(tmp_path, [course]), _dev_settings(tmp_path))

    with TestClient(app) as client:
        resp = client.post(
            "/api/c/escape-quiz/quiz/submit",
            json={"session_id": "s1", "student_name": "Alice Martin", "answers": {"1": "A"}},
        )
        assert resp.status_code == 403
        assert "Secret?" not in resp.text


def test_session_quiz_tab_renders_accessible_form_without_leaking_answers(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("STU_UI", "stu-ui")
    monkeypatch.setenv("DEMO_UI", "demo-ui")

    secret_quiz = (
        "---\n"
        'title: "Check FR"\n'
        "single_attempt: true\n"
        "bonus_from: 2\n"
        "---\n\n"
        "## Bases\n\n"
        "#### Question 1: Protocole\n"
        "**Quel protocole est sans état ?**\n"
        "- [ ] A) FTP\n"
        "- [x] B) HTTP\n\n"
        "> **Réponse exacte : B**\n"
        "> *Explication pédagogique :* SECRET-EXPL-MARKER-777 explique HTTP.\n\n"
        "## Approfondissement\n\n"
        "#### Question 2: Bonus\n"
        "**Une question bonus ?**\n"
        "- [x] A) Oui\n"
        "- [ ] B) Non\n\n"
        "> *Explanation:* BONUS-EXPL-MARKER-888.\n"
    )
    course_dir = _write_quiz_course(
        tmp_path,
        "ui-fr",
        language="fr",
        first_session_open=False,
        formative_quiz_md=secret_quiz,
    )
    course = CourseEntry(
        slug="ui-fr",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
        access=CourseAccessConfig(
            mode="password",
            student_password_env="STU_UI",
            demo_password_env="DEMO_UI",
        ),
    )
    app = create_app(_build_config(tmp_path, [course]), _dev_settings(tmp_path))

    with TestClient(app) as client:
        # Student sees locked panel (no question prompts leaked).
        client.post("/c/ui-fr/login", data={"password": "stu-ui"}, follow_redirects=False)
        locked_html = client.get("/c/ui-fr/session/s1?tab=quiz").text
        assert "Quel protocole est sans état ?" not in locked_html
        assert "SECRET-EXPL-MARKER-777" not in locked_html

        # Demo bypasses Drip Content and renders the interactive FR quiz form.
        client.post("/c/ui-fr/login", data={"password": "demo-ui"}, follow_redirects=False)
        resp = client.get("/c/ui-fr/session/s1?tab=quiz")
        assert resp.status_code == 200
        html = resp.text

        # Form wired to session quiz API with FR labels & WCAG attributes.
        assert 'data-quiz-form' in html
        assert 'action="/api/c/ui-fr/quiz/submit"' in html
        assert 'data-quiz-session-id="s1"' in html
        assert 'aria-live="polite"' in html
        assert "<fieldset" in html
        assert "<legend" in html
        assert 'type="radio"' in html
        assert "aria-describedby=" in html
        assert "Nom complet" in html
        assert "Valider les réponses" in html
        assert "Tentative unique" in html
        assert "Bases" in html
        assert "Approfondissement" in html
        assert "Bonus" in html
        assert "Quel protocole est sans état ?" in html

        # CRITICAL: Zero answer or explanation leakage before submission!
        form_start = html.index("<form")
        form_end = html.index("</form>", form_start) + len("</form>")
        form_html = html[form_start:form_end]
        assert "SECRET-EXPL-MARKER-777" not in html
        assert "BONUS-EXPL-MARKER-888" not in html
        assert "correct_answer" not in html
        assert "marked_correct" not in html
        assert "data-correct" not in html
        assert re.search(r"\bchecked\b", form_html, re.IGNORECASE) is None
        assert "Réponse exacte" not in html

        # Zero external CDN URLs.
        for cdn in (
            "cdn.tailwindcss.com",
            "cdn.jsdelivr.net",
            "unpkg.com",
            "fonts.googleapis.com",
            "cdnjs.cloudflare.com",
        ):
            assert cdn not in html


def test_quiz_form_renders_ux_overhaul_hooks_and_gates_confirmation_modal_by_single_attempt(
    tmp_path: Path,
) -> None:
    single_exam = (
        "---\n"
        'title: "Final Single"\n'
        "single_attempt: true\n"
        "---\n\n"
        "#### Question 1: Alpha\n"
        "**Pick A?**\n"
        "- [ ] A) One\n"
        "- [ ] B) Two\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* FINAL-SECRET-999.\n"
    )
    course_dir = _write_quiz_course(
        tmp_path,
        "ux-quiz",
        language="en",
        first_session_open=True,
        final_exam_md=single_exam,
    )
    course = CourseEntry(
        slug="ux-quiz",
        source=LocalCourseSource(path=str(course_dir), resolved_path=course_dir),
        listed=True,
    )
    app = create_app(_build_config(tmp_path, [course]), _dev_settings(tmp_path))

    with TestClient(app) as client:
        # Multi-attempt session quiz: sticky progress, draft/name hooks, error summary,
        # inline review slots, quiz-engine.js loaded, NO single-attempt confirmation modal.
        session_resp = client.get("/c/ux-quiz/session/s1?tab=quiz")
        assert session_resp.status_code == 200
        s_html = session_resp.text
        assert 'src="/static/js/quiz-engine.js"' in s_html
        assert 'data-course-slug="ux-quiz"' in s_html
        assert 'data-quiz-id="s1"' in s_html
        assert 'data-single-attempt="false"' in s_html
        assert "data-quiz-progress" in s_html
        assert 'role="progressbar"' in s_html
        assert "data-quiz-progress-text" in s_html
        assert "data-quiz-error-summary" in s_html
        assert 'role="alert"' in s_html
        assert 'tabindex="-1"' in s_html
        assert "data-quiz-name-error" in s_html
        assert "data-quiz-draft-notice" in s_html
        assert 'data-quiz-question="1"' in s_html
        assert 'data-quiz-inline-review="1"' in s_html
        assert "data-quiz-confirm-modal" not in s_html
        assert "onpaste" not in s_html.lower()
        assert "HTTP 404 signals" not in s_html
        assert "correct_answer" not in s_html

        # Single-attempt final exam: renders accessible confirmation modal markup.
        assess_resp = client.get("/c/ux-quiz/assessments")
        assert assess_resp.status_code == 200
        a_html = assess_resp.text
        assert 'src="/static/js/quiz-engine.js"' in a_html
        assert 'data-course-slug="ux-quiz"' in a_html
        assert 'data-quiz-id="final_exam"' in a_html
        assert 'data-single-attempt="true"' in a_html
        assert "data-quiz-session-id" not in a_html
        assert "data-quiz-confirm-modal" in a_html
        assert 'role="dialog"' in a_html
        assert 'aria-modal="true"' in a_html
        assert "data-quiz-modal-cancel" in a_html
        assert "data-quiz-modal-confirm" in a_html
        assert "data-quiz-modal-summary" in a_html
        assert "data-quiz-modal-unanswered" in a_html
        assert "FINAL-SECRET-999" not in a_html
        assert "correct_answer" not in a_html

        # Verify quiz-engine.js asset serves cleanly.
        js_resp = client.get("/static/js/quiz-engine.js")
        assert js_resp.status_code == 200
        assert "PolyMDQuizEngine" in js_resp.text
