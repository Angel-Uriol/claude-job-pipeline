"""HTTP routes for the Setup page (connect Claude → resume → interview →
companies → review & save).

Kept out of server.py on purpose: it's a separate flow with its own state
(`profile/.interview.json`) and it must work BEFORE a profile exists, while
every server.py route assumes one. All heavy work (Claude calls, board
probes) runs in a worker thread so the event loop stays responsive.
"""

from __future__ import annotations

import asyncio
import shutil
import tempfile
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError

from .. import paths
from ..config import LLMSettings, load_config, load_secrets
from ..llm import ClaudeClient, LLMError, build_llm, llm_available, self_check
from ..llm.cli_client import describe_cli
from ..onboarding import login as claude_login
from ..onboarding.companies import suggest_companies, verify_companies
from ..onboarding.env_file import mask, set_env_values
from ..onboarding.interview import (
    BUILD_FIELDS,
    OPTIONAL_FIELDS,
    REQUIRED_FIELDS,
    ROUND_NAMES,
    InterviewState,
    field_label,
    reopen,
    resume_received,
    start,
    step,
)
from ..onboarding.market import run_market
from ..onboarding.resume_intake import parse_resume_file
from ..onboarding.system import install, system_checks
from ..onboarding.writer import build_files, write_files

MAX_UPLOAD_BYTES = 10 * 1024 * 1024

# What the user runs in Claude Code (with the Claude in Chrome extension) so a
# session works through queued browser searches.
WATCHER_COMMAND = (
    "/loop 30s drain any pending chrome-claude run requests by following "
    "prompts/chrome_claude_runbook.md"
)


class AuthBody(BaseModel):
    mode: Literal["api_key", "claude_code", "openai_api", "chatgpt"]
    model: str = Field(default="", max_length=120, pattern=r"^[a-zA-Z0-9._/-]*$")
    fast_model: str = Field(default="", max_length=120, pattern=r"^[a-zA-Z0-9._/-]*$")
    account_id: str = Field(default="", max_length=200, pattern=r"^[a-zA-Z0-9_-]*$")
    api_key: str = Field(default="", max_length=1024, pattern=r"^[^\r\n]*$")
    oauth_token: str = Field(default="", max_length=4096, pattern=r"^[^\r\n]*$")


class InstallBody(BaseModel):
    component: Literal["renderer", "claude_cli"]


class PremiumBody(BaseModel):
    companies: list[str]


class LoginStartBody(BaseModel):
    kind: Literal["full", "token"] = "full"


class LoginInputBody(BaseModel):
    text: str


class InterviewBody(BaseModel):
    message: str = ""


class CompaniesBody(BaseModel):
    companies: list[dict[str, Any]]


def _models() -> LLMSettings:
    if paths.is_configured():
        try:
            return load_config().llm
        except Exception:  # noqa: BLE001 - a broken config shouldn't block setup
            pass
    return LLMSettings()


def _llm() -> ClaudeClient:
    try:
        return build_llm()
    except LLMError as e:
        raise HTTPException(503, str(e)) from e


def _state_payload(state: InterviewState) -> dict[str, Any]:
    exps = (state.resume_content or {}).get("experiences") or {}
    return {
        "messages": [m.model_dump() for m in state.messages],
        "draft": state.draft.model_dump(exclude_none=True),
        "missing": [{"field": f, "label": field_label(f)} for f in state.missing()],
        "required_total": len(REQUIRED_FIELDS) + (len(BUILD_FIELDS) if state.build_mode else 0),
        "optional": OPTIONAL_FIELDS,
        "done": state.done,
        "phase": state.phase,
        "round": state.round,
        "round_names": ROUND_NAMES,
        "resume_mode": state.resume_mode,
        "resume": {
            "parsed": state.resume_content is not None,
            "name": ((state.resume_content or {}).get("header") or {}).get("name"),
            "roles": len(exps),
            "bullets": sum(len(e.get("bullets") or []) for e in exps.values()),
        },
        "companies": state.companies,
    }


def _connection_idle(app: FastAPI) -> None:
    if (app.state.pipeline_state.running or app.state.lock.locked()
            or getattr(app.state, "jobi_busy", False)):
        raise HTTPException(409, "Wait for the current search or Jobi answer before "
                                 "changing connections.")


def register_setup_routes(app: FastAPI) -> None:
    """Attach the /api/setup/* routes to `app`."""

    @app.get("/api/setup/status")
    async def setup_status() -> dict[str, Any]:
        s = load_secrets()
        return {
            "configured": paths.is_configured(),
            "profile_dir": str(paths.profile_dir()),
            "auth": {
                "mode": s.auth_mode,
                "connected": llm_available(s),
                "api_key_preview": mask(s.openai_api_key if s.provider == "openai"
                                        else s.anthropic_api_key),
                "openai_model": s.openai_model,
                "openai_fast_model": s.openai_fast_model,
                "cli": describe_cli(s.claude_cli_path, s.claude_code_oauth_token),
            },
            "interview": _state_payload(InterviewState.load()),
        }

    @app.get("/api/setup/system")
    async def setup_system() -> dict[str, Any]:
        s = load_secrets()
        return {"checks": await asyncio.to_thread(system_checks, s.claude_cli_path)}

    @app.post("/api/setup/install")
    async def setup_install(body: InstallBody) -> dict[str, Any]:
        result = await asyncio.to_thread(install, body.component)
        s = load_secrets()
        result["checks"] = await asyncio.to_thread(system_checks, s.claude_cli_path)
        return result

    # One-click "Log in with Claude": runs `claude setup-token` server-side and
    # captures the token (see onboarding/login.py). The page polls /status.
    @app.post("/api/setup/login/start")
    async def setup_login_start(body: LoginStartBody | None = None) -> dict[str, Any]:
        _connection_idle(app)
        kind = body.kind if body else "full"
        return await asyncio.to_thread(claude_login.start, load_secrets().claude_cli_path,
                                       kind)

    @app.get("/api/setup/chrome")
    async def setup_chrome() -> dict[str, Any]:
        """Chrome search checklist: CLI, full Claude sign-in, extension installed."""
        from ..chrome_runner import chrome_readiness

        return await asyncio.to_thread(chrome_readiness)

    @app.get("/api/setup/login/status")
    async def setup_login_status() -> dict[str, Any]:
        return claude_login.status()

    @app.post("/api/setup/login/input")
    async def setup_login_input(body: LoginInputBody) -> dict[str, Any]:
        return claude_login.send(body.text)

    @app.post("/api/setup/login/cancel")
    async def setup_login_cancel() -> dict[str, Any]:
        return claude_login.cancel()

    @app.post("/api/setup/auth")
    async def setup_auth(body: AuthBody) -> dict[str, Any]:
        _connection_idle(app)
        s = load_secrets()
        values: dict[str, str] = {"JOB_PIPELINE_AUTH_MODE": body.mode}
        updates: dict[str, Any] = {"auth_mode": body.mode}
        key = body.api_key.strip()
        if body.mode == "openai_api":
            if not (key or s.openai_api_key):
                raise HTTPException(400, "Paste an OpenAI API key first.")
            if key:
                values["OPENAI_API_KEY"] = key
                updates["openai_api_key"] = key
        elif body.mode == "api_key":
            if key:
                if not key.startswith("sk-ant-"):
                    raise HTTPException(400, "Anthropic API keys start with sk-ant-.")
                values["ANTHROPIC_API_KEY"] = key
                updates["anthropic_api_key"] = key
            elif not s.anthropic_api_key:
                raise HTTPException(400, "Paste an API key first.")
        elif body.mode == "claude_code":
            token = body.oauth_token.strip()
            if token:
                if not token.startswith("sk-ant-oat"):
                    raise HTTPException(400, "Claude setup tokens start with sk-ant-oat.")
                values["CLAUDE_CODE_OAUTH_TOKEN"] = token
                updates["claude_code_oauth_token"] = token
        if body.mode in {"openai_api", "chatgpt"}:
            for field, env, value in (
                ("openai_model", "JOB_PIPELINE_OPENAI_MODEL", body.model or s.openai_model),
                ("openai_fast_model", "JOB_PIPELINE_OPENAI_FAST_MODEL", body.fast_model),
                ("chatgpt_account_id", "JOB_PIPELINE_CHATGPT_ACCOUNT_ID",
                 body.account_id or s.chatgpt_account_id),
            ):
                values[env] = value.strip()
                updates[field] = value.strip()
        async with app.state.lock:
            candidate = s.model_copy(update=updates)
            result = await asyncio.to_thread(self_check, _models().fast_model, candidate)
            if (result["ok"] and candidate.provider == "openai" and
                    candidate.openai_fast_model and
                    candidate.openai_fast_model != candidate.openai_model):
                result = await asyncio.to_thread(self_check, candidate.openai_model, candidate)
            if result["ok"]:
                if body.mode == "chatgpt":
                    from ..onboarding import chatgpt_login

                    chatgpt_login.select(candidate.chatgpt_account_id or
                                         str(chatgpt_login.accounts()["active"]))
                set_env_values(values)
            return result

    @app.post("/api/setup/resume")
    async def setup_resume(file: UploadFile = File(...)) -> dict[str, Any]:  # noqa: B008
        suffix = Path(file.filename or "resume").suffix.lower()
        if suffix not in (".pdf", ".docx", ".txt", ".md"):
            raise HTTPException(400, "Upload a PDF, DOCX, or TXT resume.")
        llm = _llm()
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / f"resume{suffix}"
            with dest.open("wb") as out:
                shutil.copyfileobj(file.file, out, length=1024 * 1024)
            if dest.stat().st_size > MAX_UPLOAD_BYTES:
                raise HTTPException(400, "That file is over 10 MB.")
            try:
                content = await asyncio.to_thread(
                    parse_resume_file, dest, llm=llm, model=_models().smart_model
                )
            except (ValueError, LLMError, ValidationError) as e:
                raise HTTPException(422, f"Couldn't parse that resume: {e}") from e
        state = InterviewState.load()
        resume_received(state, content)
        try:
            state = await asyncio.to_thread(step, state, None, llm=llm,
                                            model=_models().fast_model)
        except LLMError as e:
            state.save()
            raise HTTPException(502, str(e)) from e
        return _state_payload(state)

    @app.post("/api/setup/interview")
    async def setup_interview(body: InterviewBody) -> dict[str, Any]:
        state = InterviewState.load()
        if not state.messages:
            # Opening question is static — no Claude call needed.
            return _state_payload(start(state))
        llm = _llm()
        try:
            state = await asyncio.to_thread(
                step, state, body.message or None, llm=llm, model=_models().fast_model
            )
        except LLMError as e:
            raise HTTPException(502, str(e)) from e
        return _state_payload(state)

    @app.post("/api/setup/market")
    async def setup_market() -> dict[str, Any]:
        """Scan live postings between rounds, then ask the next round's first question."""
        llm = _llm()
        state = InterviewState.load()
        try:
            state = await asyncio.to_thread(run_market, state, llm=llm,
                                            model=_models().fast_model)
        except LLMError as e:
            raise HTTPException(502, str(e)) from e
        return _state_payload(state)

    @app.post("/api/setup/companies/suggest")
    async def setup_suggest() -> dict[str, Any]:
        llm = _llm()
        state = InterviewState.load()
        try:
            state.companies = await asyncio.to_thread(
                suggest_companies, state.draft, llm=llm, model=_models().smart_model
            )
        except LLMError as e:
            raise HTTPException(502, str(e)) from e
        state.save()
        return _state_payload(state)

    @app.post("/api/setup/companies/verify")
    async def setup_verify(body: CompaniesBody) -> dict[str, Any]:
        state = InterviewState.load()
        state.companies = await asyncio.to_thread(verify_companies, body.companies)
        state.save()
        return _state_payload(state)

    # Premium search: queue a Claude-in-Chrome run of specific companies'
    # careers sites for THIS profile (see chrome_queue + the runbook).
    @app.post("/api/setup/premium")
    async def setup_premium(body: PremiumBody) -> dict[str, Any]:
        from ..chrome_queue import ChromeQueue

        names = [n.strip() for n in body.companies if n.strip()]
        if not names:
            raise HTTPException(400, "Pick at least one company.")
        state = InterviewState.load()
        known = {c["name"].lower(): c for c in state.companies}
        record = ChromeQueue().enqueue(
            scope="mix",
            ad_hoc_companies=names,
            score_after=True,
            extra_notes="Premium search requested from Setup. Careers pages, if known: "
            + "; ".join(f"{n}: {(known.get(n.lower()) or {}).get('careers_url') or 'find it'}"
                        for n in names),
            profile=None if paths.pinned_profile_dir() else paths.active_slug(),
            premium=True,
        )
        for c in state.companies:
            if c["name"].lower() in {n.lower() for n in names}:
                c["premium"] = True
        state.save()
        from ..premium_advisor import estimate, usage_message

        profile = None if paths.pinned_profile_dir() else paths.active_slug()
        usage = await asyncio.to_thread(
            usage_message, estimate([{"kind": "company", "company": n} for n in names], profile)
        )
        return {"queued": record, "watcher_command": WATCHER_COMMAND, "usage": usage}

    @app.get("/api/setup/preview")
    async def setup_preview() -> dict[str, Any]:
        state = InterviewState.load()
        try:
            return {"files": build_files(state)}
        except ValidationError as e:
            raise HTTPException(422, f"Profile isn't complete yet: {e}") from e

    @app.post("/api/setup/commit")
    async def setup_commit() -> dict[str, Any]:
        state = InterviewState.load()
        try:
            written = write_files(state)
        except ValidationError as e:
            raise HTTPException(422, f"Profile isn't complete yet: {e}") from e
        return {"written": [str(p) for p in written], "configured": True}

    @app.post("/api/setup/interview/reopen")
    async def setup_reopen() -> dict[str, Any]:
        """Change a finished profile by chatting again (rebuilt from the saved files)."""
        return _state_payload(reopen(InterviewState.load()))

    @app.post("/api/setup/reset")
    async def setup_reset() -> dict[str, Any]:
        return _state_payload(InterviewState.reset())
