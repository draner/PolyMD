"""End-to-end HTTP tests for v0.2.0 Course analytics, exports, and submission deletion APIs."""

from __future__ import annotations

import csv
import io
from datetime import UTC, datetime
from pathlib import Path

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


def _build_config(tmp_path: Path, courses: list[CourseEntry]) -> PolymdConfig:
    return PolymdConfig(
        platform=PlatformConfig(
            title="PolyMD Analytics Portal",
            subtitle="Assessment Operations",
            default_language="en",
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
        database_url=f"sqlite:///{(tmp_path / 'data' / 'analytics.db').resolve().as_posix()}",
    )


def _write_analytics_course(
    tmp_path: Path,
    slug: str,
    *,
    with_cohort_report: bool = True,
) -> Path:
    course_dir = tmp_path / f"course_{slug}"
    (course_dir / "s1").mkdir(parents=True, exist_ok=True)
    (course_dir / "s2").mkdir(parents=True, exist_ok=True)
    (course_dir / "s1" / "quiz.md").write_text(
        "---\n"
        'title: "HTTP Basics Quiz"\n'
        "single_attempt: false\n"
        "---\n\n"
        "#### Question 1: Status\n"
        "**OK status?**\n"
        "- [ ] A) 200\n"
        "- [ ] B) 404\n\n"
        "> **Answer: A**\n"
        "> *Explanation:* 200 OK.\n\n"
        "#### Question 2: Method\n"
        "**Safe method?**\n"
        "- [ ] A) DELETE\n"
        "- [ ] B) GET\n\n"
        "> **Answer: B**\n"
        "> *Explanation:* GET is safe.\n",
        encoding="utf-8",
    )
    (course_dir / "s2" / "quiz.md").write_text(
        "---\n"
        'title: "SQL Quiz"\n'
        "single_attempt: false\n"
        "---\n\n"
        "#### Question 1: Filter\n"
        "**Filter rows?**\n"
        "- [ ] A) WHERE\n"
        "- [ ] B) ORDER BY\n\n"
        "> **Answer: A**\n",
        encoding="utf-8",
    )
    manifest_lines = [
        'schema_version: "1"',
        f'title: "Course {slug}"',
        'language: "en"',
        "sessions:",
        "  - id: s1",
        '    title: "Session 1"',
        '    quiz: "s1/quiz.md"',
        "  - id: s2",
        '    title: "Session 2"',
        '    quiz: "s2/quiz.md"',
    ]
    if with_cohort_report:
        reports_dir = course_dir / "reports"
        reports_dir.mkdir(parents=True, exist_ok=True)
        (reports_dir / "README.md").write_text(
            "---\n"
            'cohort: "2026-A"\n'
            'date: "2026-12-30"\n'
            "max_score: 20\n"
            "criteria:\n"
            "  - key: tech\n"
            '    label: "Technical"\n'
            "    max_score: 20\n"
            "---\n\n"
            "# Cohort Summary\n",
            encoding="utf-8",
        )
        (reports_dir / "report_team_alpha.md").write_text(
            "---\n"
            "id: team-alpha\n"
            'name: "Team Alpha"\n'
            'subtitle: "API Gateway"\n'
            "members:\n"
            '  - "Martin Elodie"\n'
            "scores:\n"
            "  tech: 18\n"
            "bonus: 0\n"
            "---\n\n"
            "# Team Alpha Report\n",
            encoding="utf-8",
        )
        manifest_lines.extend(
            [
                "assessments:",
                "  reports:",
                '    dir: "reports"',
                '    title: "Project Reports"',
            ]
        )
    (course_dir / "course.yaml").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    return course_dir


def _setup_two_courses(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> tuple[PolymdConfig, RuntimeSettings]:
    monkeypatch.setenv("TEACHER_A_PW", "teach-a")
    monkeypatch.setenv("DEMO_A_PW", "demo-a")
    monkeypatch.setenv("STUDENT_A_PW", "stud-a")
    monkeypatch.setenv("TEACHER_B_PW", "teach-b")
    monkeypatch.setenv("STUDENT_B_PW", "stud-b")
    dir_a = _write_analytics_course(tmp_path, "alpha", with_cohort_report=True)
    dir_b = _write_analytics_course(tmp_path, "beta", with_cohort_report=False)
    config = _build_config(
        tmp_path,
        [
            CourseEntry(
                slug="alpha",
                source=LocalCourseSource(path=str(dir_a)),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="STUDENT_A_PW",
                    demo_password_env="DEMO_A_PW",
                    teacher_password_env="TEACHER_A_PW",
                ),
            ),
            CourseEntry(
                slug="beta",
                source=LocalCourseSource(path=str(dir_b)),
                access=CourseAccessConfig(
                    mode="password",
                    student_password_env="STUDENT_B_PW",
                    teacher_password_env="TEACHER_B_PW",
                ),
            ),
        ],
    )
    return config, _dev_settings(tmp_path)


def _seed_analytics_submissions(client: TestClient) -> dict[str, int]:
    """Seed multi-attempt, archived, and cross-course submissions."""
    repo = client.app.state.polymd.quiz_repo  # type: ignore[attr-defined]
    s_first = repo.create_submission(
        course_slug="alpha",
        student_name="Élodie Martin",
        quiz_id="s1",
        score=0.0,
        total=2.0,
        percentage=0.0,
        answers_json={"selected": {"1": "B"}, "correct": {"1": False, "2": False}},
        submitted_at=datetime(2026, 12, 1, 9, 0, tzinfo=UTC),
    )
    s_best = repo.create_submission(
        course_slug="alpha",
        student_name="Élodie Martin",
        quiz_id="s1",
        score=2.0,
        total=2.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A", "2": "B"}, "correct": {"1": True, "2": True}},
        submitted_at=datetime(2026, 12, 1, 10, 0, tzinfo=UTC),
    )
    s_latest = repo.create_submission(
        course_slug="alpha",
        student_name="Élodie Martin",
        quiz_id="s1",
        score=1.0,
        total=2.0,
        percentage=50.0,
        answers_json={"selected": {"1": "A", "2": "A"}, "correct": {"1": True, "2": False}},
        submitted_at=datetime(2026, 12, 1, 11, 0, tzinfo=UTC),
    )
    s_bob = repo.create_submission(
        course_slug="alpha",
        student_name="Bob Dupont",
        quiz_id="s2",
        score=1.0,
        total=1.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A"}, "correct": {"1": True}},
        submitted_at=datetime(2026, 12, 2, 12, 0, tzinfo=UTC),
    )
    s_archived = repo.create_submission(
        course_slug="alpha",
        student_name="Bob Dupont",
        quiz_id="old_quiz",
        score=1.0,
        total=2.0,
        percentage=50.0,
        answers_json={"selected": {"1": "A", "2": "A"}, "correct": {"1": True, "2": False}},
        submitted_at=datetime(2026, 11, 15, 8, 0, tzinfo=UTC),
    )
    s_beta = repo.create_submission(
        course_slug="beta",
        student_name="Alice Other",
        quiz_id="s1",
        score=2.0,
        total=2.0,
        percentage=100.0,
        answers_json={"selected": {"1": "A", "2": "B"}, "correct": {"1": True, "2": True}},
        submitted_at=datetime(2026, 12, 3, 9, 0, tzinfo=UTC),
    )
    return {
        "first": s_first.id,
        "best": s_best.id,
        "latest": s_latest.id,
        "bob": s_bob.id,
        "archived": s_archived.id,
        "beta": s_beta.id,
    }


def _login_course(client: TestClient, slug: str, password: str) -> None:
    resp = client.post(
        f"/c/{slug}/login",
        data={"password": password, "next": f"/c/{slug}"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def _login_super_admin(client: TestClient, admin_key: str = "super-secret-admin") -> None:
    resp = client.post(
        "/login",
        data={"password": admin_key, "next": "/admin"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_analytics_endpoint_auth_policies_filter_archived_and_cohort_report(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    config, settings = _setup_two_courses(tmp_path, monkeypatch)
    app = create_app(config=config, settings=settings)

    with TestClient(app) as client:
        _seed_analytics_submissions(client)

        # Unauthenticated -> 401
        assert client.get("/api/c/alpha/admin/analytics").status_code == 401

        # Student -> 403
        _login_course(client, "alpha", "stud-a")
        assert client.get("/api/c/alpha/admin/analytics").status_code == 403

        # Demo -> 403
        _login_course(client, "alpha", "demo-a")
        assert client.get("/api/c/alpha/admin/analytics").status_code == 403

        # Cross-course teacher -> 403
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        assert client.get("/api/c/alpha/admin/analytics").status_code == 403

        # Course teacher -> 200
        _login_course(client, "alpha", "teach-a")
        bad = client.get("/api/c/alpha/admin/analytics?aggregation=median")
        assert bad.status_code == 400

        best_resp = client.get("/api/c/alpha/admin/analytics?aggregation=best")
        assert best_resp.status_code == 200
        data = best_resp.json()

        assert data["course_slug"] == "alpha"
        assert data["aggregation"] == "best"
        assert data["quiz_id_filter"] is None
        assert data["summary"] == {
            "total_submissions": 5,
            "distinct_students": 2,
            "active_quiz_count": 2,
            "archived_quiz_count": 1,
        }

        quiz_map = {q["quiz_id"]: q for q in data["quizzes"]}
        assert set(quiz_map) == {"s1", "s2", "old_quiz"}
        assert quiz_map["s1"]["title"] == "HTTP Basics Quiz"
        assert quiz_map["s1"]["archived"] is False
        assert quiz_map["s1"]["attempt_count"] == 3
        assert quiz_map["s1"]["distinct_students"] == 1
        assert quiz_map["s1"]["avg_percentage"] == 100.0
        assert quiz_map["s1"]["distribution"] == {"0_49": 0, "50_74": 0, "75_89": 0, "90_100": 1}
        assert quiz_map["old_quiz"]["archived"] is True

        # Cohort Report attached via Normalized Student Key without merging into quiz averages
        rows_by_key = {r["student_key"]: r for r in data["gradebook"]["rows"]}
        elodie = rows_by_key["elodie martin"]
        assert elodie["completed"] == 1
        assert elodie["total_active"] == 2
        assert elodie["avg_attempted_pct"] == 100.0
        assert elodie["avg_all_pct"] == 50.0
        assert elodie["cohort_report_score"] == 18.0
        assert elodie["cohort_report_id"] == "team-alpha"

        bob = rows_by_key["bob dupont"]
        assert bob["completed"] == 1
        assert bob["avg_attempted_pct"] == 100.0
        assert bob["avg_all_pct"] == 50.0
        assert bob["cohort_report_score"] is None

        # Aggregation policy changes retained submission
        first_data = client.get("/api/c/alpha/admin/analytics?aggregation=first").json()
        first_s1 = next(q for q in first_data["quizzes"] if q["quiz_id"] == "s1")
        assert first_s1["avg_percentage"] == 0.0
        assert first_s1["per_question"][1]["unanswered"] == 1
        assert first_s1["per_question"][0]["options"] == {"B": 1}

        latest_data = client.get("/api/c/alpha/admin/analytics?aggregation=latest").json()
        latest_s1 = next(q for q in latest_data["quizzes"] if q["quiz_id"] == "s1")
        assert latest_s1["avg_percentage"] == 50.0

        # quiz_id filter scopes quizzes and submissions
        filtered = client.get("/api/c/alpha/admin/analytics?aggregation=best&quiz_id=s1").json()
        assert filtered["quiz_id_filter"] == "s1"
        assert [q["quiz_id"] for q in filtered["quizzes"]] == ["s1"]
        assert all(s["quiz_id"] == "s1" for s in filtered["submissions"])
        assert len(filtered["submissions"]) == 3

        # Super-admin also allowed
        client.cookies.clear()
        _login_super_admin(client)
        assert client.get("/api/c/alpha/admin/analytics").status_code == 200


def test_gradebook_csv_export_delimiters_bom_aggregation_and_cohort_column(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    config, settings = _setup_two_courses(tmp_path, monkeypatch)
    app = create_app(config=config, settings=settings)

    with TestClient(app) as client:
        _seed_analytics_submissions(client)

        # Auth checks
        assert client.get("/api/c/alpha/admin/export/gradebook.csv").status_code == 401
        _login_course(client, "alpha", "stud-a")
        assert client.get("/api/c/alpha/admin/export/gradebook.csv").status_code == 403
        _login_course(client, "alpha", "demo-a")
        assert client.get("/api/c/alpha/admin/export/gradebook.csv").status_code == 403
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        assert client.get("/api/c/alpha/admin/export/gradebook.csv").status_code == 403

        # Teacher allowed
        _login_course(client, "alpha", "teach-a")
        assert (
            client.get("/api/c/alpha/admin/export/gradebook.csv?aggregation=bad").status_code == 400
        )
        assert (
            client.get("/api/c/alpha/admin/export/gradebook.csv?delimiter=tab").status_code == 400
        )

        # Default comma, no BOM, aggregation=best
        resp = client.get("/api/c/alpha/admin/export/gradebook.csv")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/csv")
        assert "charset=utf-8" in resp.headers["content-type"].lower()
        assert "attachment" in resp.headers["content-disposition"]
        assert "alpha-gradebook.csv" in resp.headers["content-disposition"]
        assert not resp.content.startswith(b"\xef\xbb\xbf")

        rows = list(csv.DictReader(io.StringIO(resp.content.decode("utf-8"))))
        assert len(rows) == 2
        by_key = {r["student_key"]: r for r in rows}
        assert by_key["elodie martin"]["student_name"] == "Élodie Martin"
        assert by_key["elodie martin"]["s1_score"] == "2.0"
        assert by_key["elodie martin"]["s1_pct"] == "100.0"
        assert by_key["elodie martin"]["s2_score"] == ""
        assert by_key["elodie martin"]["old_quiz_score"] == ""
        assert by_key["elodie martin"]["completed"] == "1"
        assert by_key["elodie martin"]["total_active"] == "2"
        assert by_key["elodie martin"]["avg_attempted_pct"] == "100.0"
        assert by_key["elodie martin"]["avg_all_pct"] == "50.0"
        assert by_key["elodie martin"]["cohort_report_score"] == "18.0"

        assert by_key["bob dupont"]["old_quiz_score"] == "1.0"
        assert by_key["bob dupont"]["old_quiz_pct"] == "50.0"
        assert by_key["bob dupont"]["cohort_report_score"] == ""

        # Semicolon + UTF-8 BOM + aggregation=latest (Excel FR mode)
        fr_resp = client.get(
            "/api/c/alpha/admin/export/gradebook.csv?aggregation=latest&delimiter=semicolon&bom=true"
        )
        assert fr_resp.status_code == 200
        assert fr_resp.content.startswith(b"\xef\xbb\xbf")
        fr_text = fr_resp.content.decode("utf-8-sig")
        header_line = fr_text.splitlines()[0]
        assert ";" in header_line
        fr_rows = list(csv.DictReader(io.StringIO(fr_text), delimiter=";"))
        fr_by_key = {r["student_key"]: r for r in fr_rows}
        assert fr_by_key["elodie martin"]["s1_score"] == "1.0"
        assert fr_by_key["elodie martin"]["s1_pct"] == "50.0"
        assert fr_by_key["elodie martin"]["avg_attempted_pct"] == "50.0"
        assert fr_by_key["elodie martin"]["avg_all_pct"] == "25.0"

        # Course without cohort reports omits cohort_report_score column
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        beta_resp = client.get("/api/c/beta/admin/export/gradebook.csv")
        assert beta_resp.status_code == 200
        beta_header = beta_resp.content.decode("utf-8").splitlines()[0]
        assert "cohort_report_score" not in beta_header


def test_per_quiz_csv_export_columns_aggregation_bom_delimiter_and_formula_safety(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    config, settings = _setup_two_courses(tmp_path, monkeypatch)
    app = create_app(config=config, settings=settings)

    with TestClient(app) as client:
        _seed_analytics_submissions(client)
        repo = client.app.state.polymd.quiz_repo  # type: ignore[attr-defined]
        # Add a submission with Q10 + formula-like student_name to verify sort order & safety
        repo.create_submission(
            course_slug="alpha",
            student_name="=CMD|'/C calc'!A0",
            student_key="cmd formula",
            quiz_id="s1",
            score=1.0,
            total=3.0,
            percentage=33.33,
            answers_json={
                "selected": {"1": "A", "10": "C"},
                "correct": {"1": True, "2": False, "10": False},
            },
            submitted_at=datetime(2026, 12, 1, 12, 0, tzinfo=UTC),
        )

        # Auth checks
        assert client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1").status_code == 401
        _login_course(client, "alpha", "stud-a")
        assert client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1").status_code == 403
        _login_course(client, "alpha", "demo-a")
        assert client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1").status_code == 403
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        assert client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1").status_code == 403

        # Teacher validation checks
        _login_course(client, "alpha", "teach-a")
        assert client.get("/api/c/alpha/admin/export/quiz.csv").status_code == 400
        assert client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=").status_code == 400
        assert (
            client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1&aggregation=avg").status_code
            == 400
        )
        assert (
            client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1&delimiter=pipe").status_code
            == 400
        )

        # Without aggregation -> all submissions for s1 (3 Elodie + 1 formula student)
        resp = client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=s1")
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/csv")
        assert "alpha-quiz-s1.csv" in resp.headers["content-disposition"]
        assert not resp.content.startswith(b"\xef\xbb\xbf")

        reader = csv.DictReader(io.StringIO(resp.content.decode("utf-8")))
        fieldnames = reader.fieldnames or []
        assert "answers_json" not in fieldnames
        assert fieldnames[-6:] == [
            "Q1_answer",
            "Q1_correct",
            "Q2_answer",
            "Q2_correct",
            "Q10_answer",
            "Q10_correct",
        ]
        rows = list(reader)
        assert len(rows) == 4
        # Formula-injection neutralized on string cell
        formula_row = next(r for r in rows if r["student_key"] == "cmd formula")
        assert formula_row["student_name"] == "'=CMD|'/C calc'!A0"
        assert formula_row["Q1_answer"] == "A"
        assert formula_row["Q1_correct"] == "true"
        assert formula_row["Q2_answer"] == ""
        assert formula_row["Q2_correct"] == "false"
        assert formula_row["Q10_answer"] == "C"
        assert formula_row["Q10_correct"] == "false"

        # With aggregation=best + semicolon + bom=true -> one row per student
        agg_resp = client.get(
            "/api/c/alpha/admin/export/quiz.csv?quiz_id=s1&aggregation=best&delimiter=semicolon&bom=true"
        )
        assert agg_resp.status_code == 200
        assert agg_resp.content.startswith(b"\xef\xbb\xbf")
        agg_rows = list(
            csv.DictReader(io.StringIO(agg_resp.content.decode("utf-8-sig")), delimiter=";")
        )
        assert len(agg_rows) == 2
        by_key = {r["student_key"]: r for r in agg_rows}
        assert by_key["elodie martin"]["percentage"] == "100.0"
        assert by_key["elodie martin"]["Q1_answer"] == "A"
        assert by_key["elodie martin"]["Q2_answer"] == "B"

        # Unknown quiz_id returns header only (no 500)
        empty_resp = client.get("/api/c/alpha/admin/export/quiz.csv?quiz_id=nonexistent")
        assert empty_resp.status_code == 200
        assert list(csv.DictReader(io.StringIO(empty_resp.content.decode("utf-8")))) == []


def test_analytical_json_export_attachment_matches_live_analytics(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    config, settings = _setup_two_courses(tmp_path, monkeypatch)
    app = create_app(config=config, settings=settings)

    with TestClient(app) as client:
        _seed_analytics_submissions(client)

        assert client.get("/api/c/alpha/admin/export/analytics.json").status_code == 401
        _login_course(client, "alpha", "stud-a")
        assert client.get("/api/c/alpha/admin/export/analytics.json").status_code == 403
        _login_course(client, "alpha", "demo-a")
        assert client.get("/api/c/alpha/admin/export/analytics.json").status_code == 403
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        assert client.get("/api/c/alpha/admin/export/analytics.json").status_code == 403

        _login_course(client, "alpha", "teach-a")
        assert (
            client.get("/api/c/alpha/admin/export/analytics.json?aggregation=invalid").status_code
            == 400
        )

        live = client.get("/api/c/alpha/admin/analytics?aggregation=first&quiz_id=s1")
        exported = client.get("/api/c/alpha/admin/export/analytics.json?aggregation=first&quiz_id=s1")
        assert exported.status_code == 200
        assert exported.headers["content-type"].startswith("application/json")
        assert "attachment" in exported.headers["content-disposition"]
        assert "alpha-analytics.json" in exported.headers["content-disposition"]
        assert exported.json() == live.json()


def test_delete_single_submission_auth_cross_course_isolation_and_live_refresh(
    tmp_path: Path,
    monkeypatch,  # type: ignore[no-untyped-def]
) -> None:
    config, settings = _setup_two_courses(tmp_path, monkeypatch)
    app = create_app(config=config, settings=settings)

    with TestClient(app) as client:
        ids = _seed_analytics_submissions(client)

        # Auth checks
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}").status_code == 401
        _login_course(client, "alpha", "stud-a")
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}").status_code == 403
        _login_course(client, "alpha", "demo-a")
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}").status_code == 403
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}").status_code == 403

        # Teacher of alpha cannot delete missing ID or beta's submission -> 404
        _login_course(client, "alpha", "teach-a")
        assert client.delete("/api/c/alpha/admin/submissions/999999").status_code == 404
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['beta']}").status_code == 404

        # Delete best attempt for Elodie in alpha -> 200
        del_resp = client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}")
        assert del_resp.status_code == 200
        assert del_resp.json() == {
            "deleted": True,
            "submission_id": ids["best"],
            "course_slug": "alpha",
        }

        # Second delete of same ID -> 404
        assert client.delete(f"/api/c/alpha/admin/submissions/{ids['best']}").status_code == 404

        # Live analytics reflects deletion immediately (best now falls back to 50.0% latest)
        after = client.get("/api/c/alpha/admin/analytics?aggregation=best").json()
        assert after["summary"]["total_submissions"] == 4
        s1_after = next(q for q in after["quizzes"] if q["quiz_id"] == "s1")
        assert s1_after["attempt_count"] == 2
        assert s1_after["avg_percentage"] == 50.0

        # Beta submission remains intact
        client.cookies.clear()
        _login_course(client, "beta", "teach-b")
        beta_after = client.get("/api/c/beta/admin/analytics").json()
        assert beta_after["summary"]["total_submissions"] == 1
