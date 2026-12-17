"""Terminal versions of the Setup page: `job-pipeline auth` and `setup`.

Same engine as the web UI (interview.py / companies.py / writer.py) — just
input()/print() instead of HTTP. Handy over SSH or for people who'd rather
not run the Next.js dev server.
"""

from __future__ import annotations

import getpass
import sys
import textwrap
import time
import webbrowser
from pathlib import Path

from .. import paths
from ..config import LLMSettings, load_config, load_secrets
from ..llm import LLMError, build_llm, self_check
from .companies import suggest_companies, verify_companies
from .env_file import mask, set_env_values
from .interview import (
    UPLOAD_OPTIONS,
    InterviewState,
    Message,
    resume_received,
    start,
    step,
)
from .market import run_market
from .resume_intake import parse_resume_file
from .writer import build_files, write_files

TERMS_NOTE = """\
Note on "Claude Code login" mode: it runs YOUR locally installed, logged-in
Claude Code CLI on YOUR machine, for your own job search. Anthropic's terms
ask third-party tools to use API keys rather than claude.ai logins, so don't
host this app for other people in this mode."""


def _models() -> LLMSettings:
    """Model choices: from the profile config if it exists, else defaults."""
    if paths.is_configured():
        try:
            return load_config().llm
        except Exception:  # noqa: BLE001 - a broken config shouldn't block setup
            pass
    return LLMSettings()


def _say(text: str) -> None:
    print("\n" + textwrap.fill(text, width=88) + "\n")


def run_auth(mode: str | None = None) -> int:
    """Pick an auth mode, save it to .env, and run a live self-check."""
    current = load_secrets()
    print(f"Current mode: {current.auth_mode}"
          + (f" (key {mask(current.anthropic_api_key)})" if current.anthropic_api_key else ""))
    if mode is None:
        print("\nWhich AI connection should this tool use?\n"
              "  1) Anthropic API key   (recommended)\n"
              "  2) My Claude Code login (uses your local `claude` CLI)\n"
              "  3) OpenAI API key\n"
              "  4) Sign in with ChatGPT\n")
        choice = input("Choose 1–4 [1]: ").strip() or "1"
        mode = {"2": "claude_code", "3": "openai_api", "4": "chatgpt"}.get(choice, "api_key")

    values = {"JOB_PIPELINE_AUTH_MODE": mode}
    if mode == "openai_api":
        key = getpass.getpass("OpenAI API key (Enter keeps the saved key): ").strip()
        if key:
            values["OPENAI_API_KEY"] = key
        elif not current.openai_api_key:
            print("No OpenAI API key saved.")
            return 1
    elif mode == "chatgpt":
        from . import chatgpt_login

        saved = chatgpt_login.accounts()
        for account in saved["accounts"]:
            print(f"{account['id']}: {account['label']}")
        account_id = input("Saved account ID, or Enter to add an account: ").strip()
        login = chatgpt_login.start(account_id)
        print("Continue in your browser: " + login["auth_url"])
        webbrowser.open(login["auth_url"])
        while login["state"] == "running":
            time.sleep(1)
            login = chatgpt_login.status()
        if login["state"] != "done":
            print(login["message"])
            return 1
        values["JOB_PIPELINE_CHATGPT_ACCOUNT_ID"] = login["account_id"]
    elif mode == "api_key":
        key = getpass.getpass("Paste your Anthropic API key (input hidden; Enter keeps the "
                              "saved one): ").strip()
        if key:
            values["ANTHROPIC_API_KEY"] = key
        elif not current.anthropic_api_key:
            print("No key given. Create one at https://console.anthropic.com/settings/keys")
            return 1
    else:
        print("\n" + TERMS_NOTE + "\n")
        print("Make sure the CLI is logged in (run `claude`, then /login) — or run "
              "`claude setup-token` and paste the token below.")
        token = getpass.getpass("setup-token (input hidden; Enter to skip): ").strip()
        if token:
            values["CLAUDE_CODE_OAUTH_TOKEN"] = token
    if mode in {"openai_api", "chatgpt"}:
        values["JOB_PIPELINE_OPENAI_MODEL"] = input(
            f"OpenAI model [{current.openai_model}]: ").strip() or current.openai_model
    from ..config import Secrets

    candidate = Secrets(**{**current.model_dump(by_alias=True), **values})
    print("Checking the connection …")
    info = self_check(_models().fast_model, candidate)
    if info["ok"]:
        set_env_values(values)
        if mode == "chatgpt":
            chatgpt_login.select(values["JOB_PIPELINE_CHATGPT_ACCOUNT_ID"])
    print(("OK — " if info["ok"] else "FAILED — ") + info["detail"])
    return 0 if info["ok"] else 1


def _print_message(m: Message) -> None:
    if m.role != "assistant":
        return
    print("\nAssistant: " + textwrap.fill(m.text, width=88, subsequent_indent="        "))
    for j in m.jobs:
        print(f"   • {j['title']} — {j['company']}")
    for i, opt in enumerate(m.options, 1):
        print(f"   {i}) {opt}")
    if m.options:
        print("   (type a number, several like 1,3, or your own answer)")


def _resolve_options(answer: str, options: list[str]) -> str:
    """'2' or '1,3' → the option text; anything else passes through."""
    parts = [p.strip() for p in answer.split(",")]
    if options and all(p.isdigit() and 1 <= int(p) <= len(options) for p in parts):
        return ", ".join(options[int(p) - 1] for p in parts)
    return answer


def run_setup(resume_path: str | None = None, restart: bool = False) -> int:
    """Interactive questionnaire → profile files."""
    models = _models()
    try:
        llm = build_llm()
    except LLMError as e:
        print(f"Claude isn't connected yet: {e}\nRun `job-pipeline auth` first.")
        return 1

    state = InterviewState.reset() if restart else InterviewState.load()
    if state.messages and not restart:
        print("Resuming your saved setup (use --restart to start over).")

    # 1-2. the chat: resume choice → three rounds (with live job scans)
    start(state)
    if resume_path and state.phase == "start":
        state = step(state, "Yes, I'll upload it", llm=llm, model=models.fast_model)
    printed = 0
    while not state.done:
        for m in state.messages[printed:]:
            _print_message(m)
        printed = len(state.messages)
        try:
            if state.phase in ("market1", "market2"):
                print("  … scanning real job postings (this takes ~30s) …")
                state = run_market(state, llm=llm, model=models.fast_model)
                continue
            if state.phase == "upload":
                path = resume_path or input("Resume path (or Enter if you don't have one): ")
                resume_path = None
                if not path.strip():
                    state = step(state, UPLOAD_OPTIONS[0], llm=llm, model=models.fast_model)
                    continue
                print("  … reading your resume with Claude …")
                try:
                    content = parse_resume_file(Path(path.strip()).expanduser(), llm=llm,
                                                model=models.smart_model)
                except (ValueError, OSError, LLMError) as e:
                    print(f"  Couldn't parse that resume: {e}")
                    continue
                resume_received(state, content)
                state = step(state, None, llm=llm, model=models.fast_model)
                continue
            answer = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nSaved — run `job-pipeline setup` again to continue.")
            return 1
        if answer:
            state = step(state, _resolve_options(answer, state.messages[-1].options),
                         llm=llm, model=models.fast_model)
    for m in state.messages[printed:]:
        _print_message(m)

    # 3. companies (the market scans already found some — verified)
    if not state.companies:
        print("Finding companies that fit your profile …")
        state.companies = suggest_companies(state.draft, llm=llm, model=models.smart_model)
        state.save()
    for i, c in enumerate(state.companies, 1):
        print(f"  {i:>2}. [{c['tier']}] {c['name']} — {c.get('why', '')}")
    drop = input("\nNumbers to REMOVE (comma-separated), or Enter to keep all: ").strip()
    if drop:
        idx = {int(x) for x in drop.replace(" ", "").split(",") if x.isdigit()}
        for i, c in enumerate(state.companies, 1):
            c["selected"] = i not in idx
    extra = input("Companies to ADD (comma-separated), or Enter: ").strip()
    for name in (x.strip() for x in extra.split(",") if x.strip()):
        state.companies.append({"name": name, "tier": 1, "why": "added by you", "selected": True})
    print("Checking which companies have a public job board …")
    state.companies = verify_companies(state.companies)
    state.save()
    found = [c for c in state.companies if c.get("selected", True) and c.get("platform")]
    print(f"{len(found)} companies can be scraped directly; the rest get Chrome Claude prompts.")

    # 4. review + write
    files = build_files(state)
    print("\n--- profile/config.yaml (profile section) ---")
    print(files["config.yaml"].split("scrapers:")[0])
    if input("Write your profile files now? [Y/n]: ").strip().lower() in ("", "y", "yes"):
        for p in write_files(state):
            print(f"  wrote {p}")
        print("\nAll set. Next: `make dev` (web UI) or `job-pipeline daily`.")
        return 0
    print("Not written. Your answers are saved — run setup again any time.")
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(run_setup())
