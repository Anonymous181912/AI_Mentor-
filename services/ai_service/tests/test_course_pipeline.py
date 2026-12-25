from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.course_builder.__main__ import main as cli_main
from app.course_builder.pipeline import CoursePipelineError, run_course_pipeline
from app.providers.base import Provider


class SpyProvider(Provider):
    name = "spy"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, prompt: str, task: str, timeout: float) -> dict:
        self.calls += 1
        return {
            "topics": [
                {
                    "topicKey": "data.query-basics",
                    "title": "Query basics",
                    "skillKey": "data",
                    "level": 1,
                    "pages": "1-8",
                    "summary": "",
                    "isNew": False,
                }
            ]
        }


def _make_sample_pdf(path: Path, heading: str, sections: list[str], salt: str = "") -> Path:
    lines = [f"({heading})"] + [f"({sec})" for sec in sections]
    if salt:
        lines.append(f"({salt})")
    path.write_bytes(b"%PDF-1.4\n" + "\n".join(lines).encode("latin-1") + b"\n%%EOF")
    return path


def test_same_pdf_twice_prints_already_exists_and_skips_ai(tmp_path: Path, capsys):
    pdf = _make_sample_pdf(
        tmp_path / "queries.pdf",
        heading="Relational Queries Guide",
        sections=["Chapter 1 Query basics", "Chapter 2 Table joins"],
    )
    courses_dir = tmp_path / "courses"
    runs_dir = tmp_path / ".course_runs"
    spy = SpyProvider()

    first = run_course_pipeline(
        pdf_path=pdf,
        domain="Data Analyst",
        ai_mode="mock",
        courses_dir=courses_dir,
        runs_dir=runs_dir,
        provider=spy,
    )
    assert first["status"] == "draft"
    assert spy.calls == 1
    assert (courses_dir / "relational-queries-guide.json").exists()

    capsys.readouterr()
    second = run_course_pipeline(
        pdf_path=pdf,
        domain="Data Analyst",
        ai_mode="mock",
        courses_dir=courses_dir,
        runs_dir=runs_dir,
        provider=spy,
    )
    output = capsys.readouterr().out
    assert "already exists: relational-queries-guide" in output
    assert second["status"] == "exists"
    assert spy.calls == 1


def test_resumes_at_step_3_after_step_2_stop(tmp_path: Path):
    pdf = _make_sample_pdf(
        tmp_path / "containers.pdf",
        heading="Container Essentials",
        sections=["Chapter 1 Images", "Chapter 2 Volumes"],
    )
    courses_dir = tmp_path / "courses"
    runs_dir = tmp_path / ".course_runs"
    spy = SpyProvider()
    ran_hooks: list[int] = []

    def step1_hook(data: dict) -> dict:
        ran_hooks.append(1)
        return data

    def step2_hook(data: dict) -> dict:
        ran_hooks.append(2)
        data["title"] = "Container Essentials"
        data["chapters"] = ["Chapter 1 Images", "Chapter 2 Volumes"]
        return data

    def step3_crash(data: dict) -> dict:
        ran_hooks.append(3)
        raise RuntimeError("stop after step 2")

    with pytest.raises(RuntimeError, match="stop after step 2"):
        run_course_pipeline(
            pdf_path=pdf,
            domain="DevOps",
            ai_mode="mock",
            courses_dir=courses_dir,
            runs_dir=runs_dir,
            provider=spy,
            step_hooks={1: step1_hook, 2: step2_hook, 3: step3_crash},
        )

    assert ran_hooks == [1, 2, 3]
    checkpoint = json.loads(next(runs_dir.glob("*.json")).read_text(encoding="utf-8"))
    assert checkpoint["completedSteps"] == [1, 2]

    ran_hooks.clear()
    resumed = run_course_pipeline(
        pdf_path=pdf,
        domain="DevOps",
        ai_mode="mock",
        courses_dir=courses_dir,
        runs_dir=runs_dir,
        provider=spy,
        step_hooks={1: step1_hook, 2: step2_hook},
    )
    assert ran_hooks == []
    assert spy.calls == 1
    assert resumed["status"] == "draft"


def test_near_duplicate_stops_with_matching_slug(tmp_path: Path, capsys):
    courses_dir = tmp_path / "courses"
    courses_dir.mkdir(parents=True)
    (courses_dir / "existing-data-course.json").write_text(
        json.dumps(
            {
                "slug": "existing-data-course",
                "title": "Data Fundamentals!",
                "domain": "Data Analyst",
                "sourceFile": "orig.pdf",
                "sourceSha256": "a" * 64,
                "status": "draft",
                "topics": [
                    {"title": "Filtering"},
                    {"title": "Grouping"},
                    {"title": "Joins"},
                    {"title": "Indexes"},
                    {"title": "Views"},
                ],
            }
        ),
        encoding="utf-8",
    )

    pdf = _make_sample_pdf(
        tmp_path / "revised.pdf",
        heading="Completely New Heading",
        sections=["Filtering", "Grouping", "Joins", "Indexes", "Triggers"],
        salt="different-bytes-999",
    )

    with pytest.raises(CoursePipelineError, match="existing-data-course"):
        run_course_pipeline(
            pdf_path=pdf,
            domain="Data Analyst",
            ai_mode="manual",
            courses_dir=courses_dir,
            runs_dir=tmp_path / ".course_runs",
        )

    assert "already exists: existing-data-course" in capsys.readouterr().out


def test_cli_add_command_twice(tmp_path: Path, monkeypatch, capsys):
    courses_dir = tmp_path / "courses"
    runs_dir = tmp_path / ".course_runs"
    monkeypatch.setattr("app.course_builder.pipeline.DEFAULT_COURSES_DIR", courses_dir)
    monkeypatch.setattr("app.course_builder.pipeline.DEFAULT_RUNS_DIR", runs_dir)

    pdf = _make_sample_pdf(
        tmp_path / "cli-demo.pdf",
        heading="CLI Demo Course",
        sections=["Chapter 1 Setup"],
    )

    assert cli_main(["add", str(pdf), "--domain", "Backend Development"]) == 0
    capsys.readouterr()
    assert cli_main(["add", str(pdf), "--domain", "Backend Development"]) == 0
    assert "already exists: cli-demo-course" in capsys.readouterr().out
