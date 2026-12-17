"""A repeatable search cycle, with durable coverage and independent source failures."""
from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .chrome_queue import ChromeQueue
from .chrome_runner import run_pending_premium
from .config import Config, Secrets
from .llm import llm_available

log = logging.getLogger(__name__)


def report_path(cfg: Config) -> Path:
    return Path(cfg.paths.jobs_json).parent / "last_search.json"


def read_report(cfg: Config) -> dict[str, Any] | None:
    try:
        value = json.loads(report_path(cfg).read_text())
        return value if isinstance(value, dict) else None
    except (OSError, ValueError):
        return None


def run_full_search(
    cfg: Config, store: Any, secrets: Secrets, *, profile: str | None,
    stage: Callable[[str], dict[str, Any]], say: Callable[[str], None],
) -> dict[str, Any]:
    report: dict[str, Any] = {
        "started_at": datetime.now(UTC).isoformat(), "finished_at": None,
        "status": "running", "sources": [], "stages": {}, "new_jobs": 0,
    }
    def identities() -> set[tuple[str, str, str]]:
        return {(j.company.casefold(), j.title.casefold(), j.url) for j in store.jobs}

    before = identities()

    def save() -> None:
        path = report_path(cfg)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(report, indent=2), encoding="utf-8")
        temporary.replace(path)

    def run_stage(name: str) -> None:
        try:
            result = stage(name)
            report["stages"][name] = {"status": "partial" if result.get("errors") else "complete",
                                      "result": result}
        except Exception:  # independent stages must not discard earlier imports
            log.exception("Full search stage %s failed", name)
            report["stages"][name] = {"status": "failed", "detail": "Stage failed; see run log."}
            say(f"{name} failed; continuing the remaining search stages.")
        save()

    save()
    run_stage("scrape")
    if cfg.scrapers.jsearch and secrets.jsearch_api_key:
        run_stage("jsearch")
    else:
        report["sources"].append({"name": "JSearch", "status": "skipped",
            "detail": "No API key connected." if not secrets.jsearch_api_key else
                      "No search queries configured."})
    connected = llm_available(secrets)
    queue = ChromeQueue()
    sources = cfg.scrapers.no_api
    # Isolate failures to small batches; never drain unrelated queued user searches.
    for offset in range(0, len(sources), 3):
        batch = sources[offset:offset + 3]
        entries = [{"name": c.name, "url": c.careers_url, "status": "pending"} for c in batch]
        report["sources"].extend(entries)
        save()
        if not connected:
            for entry in entries:
                entry.update(status="skipped", detail="AI is not connected.")
            continue
        say(f"Checking employer sources {offset + 1}–{offset + len(batch)} of {len(sources)}…")
        rec = queue.enqueue(scope="selected", job_urls=[c.careers_url for c in batch],
            profile=profile, premium=True, score_after=False,
            extra_notes="Full search cycle: review EVERY supplied source. Find current individual "
            "vacancies matching the candidate's target roles, locations and availability. "
            "Follow promising posting links. Exclude closed and clearly ineligible roles. "
            "Rolling internships inviting applications can be included, but explicitly flag "
            "unconfirmed timing, pay, hours and work authorization. Program hubs without a "
            "vacancy belong only in notes. Preserve exact titles; never contact or apply.")
        try:
            counts = run_pending_premium(cfg, store, profile=profile, progress=say,
                                        request_ids={rec["id"]})
            done = next((r for r in queue.list_status(limit=1000) if r["id"] == rec["id"]), {})
            if counts.get("failed") and done.get("status") == "pending":
                queue.fail(rec["id"], error=counts.get("error", "Connection unavailable"))
            summary = done.get("summary") or {}
            coverage = {r["url"]: r["status"] for r in summary.get("coverage", [])}
            for entry in entries:
                state = coverage.get(entry["url"], "unverified")
                entry.update(status="failed" if counts.get("failed") else state,
                    detail=counts.get("error") or summary.get("notes", ""), request_id=rec["id"])
        except Exception:
            log.exception("Full search employer batch failed")
            # Keep an honest, durable result even for import/queue errors.
            for entry in entries:
                entry.update(status="failed", detail="Source batch failed; see run log.")
        report["new_jobs"] = len(identities() - before)
        save()
    for name in ("pre-filter", "deep-fit", "digest", "tracker"):
        if not connected and name in ("pre-filter", "deep-fit"):
            report["stages"][name] = {"status": "skipped", "detail": "AI is not connected."}
        else:
            run_stage(name)
    report["new_jobs"] = len(identities() - before)
    report["reviewed_sources"] = sum(s["status"] == "reviewed" for s in report["sources"])
    report["source_count"] = len(sources)
    incomplete = any(s["status"] != "reviewed" for s in report["sources"])
    incomplete |= any(s["status"] != "complete" for s in report["stages"].values())
    report["status"] = "partial" if incomplete else "complete"
    report["finished_at"] = datetime.now(UTC).isoformat()
    save()
    say(f"Search {report['status']}: {report['new_jobs']} new jobs; "
        f"{report['reviewed_sources']} of {len(sources)} employer sources reviewed.")
    return report
