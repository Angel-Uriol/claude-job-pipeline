from pathlib import Path
from typing import Any

import pytest

from job_pipeline import chrome_queue, chrome_runner, full_search
from job_pipeline.config import NoApiEntry, Secrets, load_config
from job_pipeline.store import JobStore
from tests.conftest import EXAMPLE_CONFIG


def test_full_search_isolates_failures_and_preserves_imports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(chrome_queue, "_DEFAULT_BASE", tmp_path / "queue")
    monkeypatch.setattr(full_search, "llm_available", lambda s: True)
    cfg = load_config(EXAMPLE_CONFIG)
    cfg.paths.jobs_json = str(tmp_path / "jobs.json")
    cfg.scrapers.no_api = [NoApiEntry(name=f"Source {i}", careers_url=f"https://s{i}.example/jobs",
                                      platform="custom") for i in range(4)]
    store = JobStore(cfg.paths.jobs_json)
    store.load()
    q = chrome_queue.ChromeQueue()
    unrelated = q.enqueue(scope="mix", profile="natalie", premium=True)
    calls: list[str] = []

    def browser(record: dict[str, Any], *args: Any, **kwargs: Any) -> dict[str, Any]:
        calls.append(record["id"])
        if "s0.example" in record["job_urls"][0]:
            raise chrome_runner.ChromeRunError("Temporary provider failure")
        return {"jobs": [{"company": "Source 3", "title": "Research Intern",
                 "url": "https://s3.example/jobs/1", "description": "Research internship"}],
                "notes": "Rolling listing; dates unconfirmed", "cost": None, "pages_visited": 1,
                "coverage": [{"url": record["job_urls"][0], "status": "reviewed"}]}

    monkeypatch.setattr(chrome_runner, "run_premium", browser)
    phases: list[str] = []

    def stage(name: str) -> dict[str, Any]:
        phases.append(name)
        if name == "deep-fit":
            raise RuntimeError("Scoring temporarily unavailable")
        return {}

    result = full_search.run_full_search(cfg, store, Secrets(), profile="natalie",
                                         stage=stage, say=lambda s: None)
    assert len(calls) == 2 and unrelated["id"] not in calls
    assert [r["id"] for r in q.pending_for("natalie")] == [unrelated["id"]]
    assert phases == ["scrape", "pre-filter", "deep-fit", "digest", "tracker"]
    assert result["status"] == "partial" and result["new_jobs"] == 1
    assert result["reviewed_sources"] == 1 and result["source_count"] == 4
    assert result["sources"][0]["status"] == "skipped"  # missing JSearch key is explicit
    assert full_search.read_report(cfg) == result
    reloaded = JobStore(cfg.paths.jobs_json)
    reloaded.load()
    assert len(reloaded.jobs) == 1
