"""Provider contracts: no real keys, accounts, models or internet calls."""
from __future__ import annotations

import json
import socket
import time
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field

from job_pipeline.config import Secrets
from job_pipeline.llm import LLMError, build_llm
from job_pipeline.llm.openai_client import OpenAIClient, function
from job_pipeline.onboarding import chatgpt_login as login


@pytest.fixture
def credentials(tmp_path, monkeypatch):
    monkeypatch.setattr(login, "credential_path", lambda: tmp_path / "auth" / "chatgpt.json")
    login.cancel()
    yield
    login.cancel()


def client(mode="openai_api"):
    return OpenAIClient(Secrets(JOB_PIPELINE_AUTH_MODE=mode, OPENAI_API_KEY="test-secret",
                               JOB_PIPELINE_CHATGPT_ACCOUNT_ID="account-one"))


def completed(output, usage=None):
    return {"type": "response.completed", "response": {
        "status": "completed", "output": output, "usage": usage or {}}}


def message(text):
    return {"type": "message", "role": "assistant",
            "content": [{"type": "output_text", "text": text}]}


def call(name="submit", args=None):
    return {"type": "function_call", "name": name, "namespace": "job_pipeline",
            "call_id": "call-1", "arguments": json.dumps(args or {})}


def streaming(monkeypatch, events, status=200):
    captured = []

    @contextmanager
    def stream(*args, **kwargs):
        captured.append(kwargs)
        yield SimpleNamespace(status_code=status, iter_lines=lambda: iter(
            "data: " + json.dumps(e) for e in events))
    monkeypatch.setattr("job_pipeline.llm.openai_client.httpx.stream", stream)
    return captured


@pytest.mark.parametrize("mode", ["openai_api", "chatgpt"])
def test_factory_and_model_roles(mode):
    s = Secrets(JOB_PIPELINE_AUTH_MODE=mode, OPENAI_API_KEY="fake",
                JOB_PIPELINE_OPENAI_MODEL="smart", JOB_PIPELINE_OPENAI_FAST_MODEL="fast",
                JOB_PIPELINE_CHATGPT_ACCOUNT_ID="account-one")
    c = build_llm(s)
    assert isinstance(c, OpenAIClient)
    assert c.resolve_model("claude-haiku-5-5") == "fast"
    assert c.resolve_model("claude-opus-5-5") == "smart"
    assert c.resolve_model("explicit-model") == "explicit-model"


def test_chatgpt_payload_and_usage_do_not_claim_zero_cost(monkeypatch):
    from job_pipeline.llm.usage import rows

    monkeypatch.setattr(login, "access_token", lambda cid: "fake-oauth")
    sent = streaming(monkeypatch, [{"type": "response.output_text.delta", "delta": "OK"},
                                   completed([message("OK")], {"input_tokens": 10})])
    pieces = []
    result = client("chatgpt").response([{"role": "user", "content": "hi"}], model="m",
        tools=[{"type": "web_search"}], on_text=pieces.append)
    assert result["status"] == "completed" and pieces == ["OK"]
    payload = sent[0]["json"]
    assert payload["stream"] is True and payload["store"] is False
    assert "max_output_tokens" not in payload and "previous_response_id" not in payload
    assert "web_search_call.action.sources" in payload["include"]
    assert rows()[-1]["cost_usd"] is None and rows()[-1]["provider"] == "openai"


@pytest.mark.parametrize("events", [[], [{"type": "response.failed"}],
    [{"type": "response.incomplete"}], [completed([{"type": "message", "content": [
        {"type": "refusal", "refusal": "no"}]}])]])
def test_stream_failures_never_return_partial_success(monkeypatch, events):
    streaming(monkeypatch, events)
    with pytest.raises(LLMError):
        client().text("request", model="m")


def test_http_error_does_not_expose_key(monkeypatch):
    streaming(monkeypatch, [], 401)
    with pytest.raises(LLMError, match="Sign in again") as exc:
        client().text("request", model="m")
    assert "test-secret" not in str(exc.value)


class Score(BaseModel):
    value: int = Field(ge=0, le=10)


def test_structured_retries_and_validates_business_bounds(monkeypatch):
    c = client()
    request = Mock(side_effect=[{"output": [call(args={"value": 100})]},
                                {"output": [call(args={"value": 8})]}])
    monkeypatch.setattr(c, "response", request)
    assert c.structured("Score truthfully", Score, model="m").value == 8
    assert request.call_count == 2
    assert request.call_args.kwargs["tools"][0]["type"] == "namespace"


def test_structured_invalid_after_retry_is_error(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "response", Mock(return_value={"output": [call(args={"value": 100})]}))
    with pytest.raises(LLMError, match="two attempts"):
        c.structured("Score", Score, model="m")


def test_tool_loop_preserves_outputs_and_only_executes_allowlist(monkeypatch):
    c = client()
    request = Mock(side_effect=[{"output": [call("read", {"id": "one"})]},
                                {"output": [message("Done")]}])
    monkeypatch.setattr(c, "response", request)
    run = Mock(return_value='{"found": true}')
    assert c.tool_loop([], model="m", system="s", definitions=[function("read", "Read", {})],
                       run_tool=run) == "Done"
    run.assert_called_once_with("read", {"id": "one"})
    assert request.call_args.args[0][-1]["type"] == "function_call_output"
    request.side_effect = None
    request.return_value = {"output": [call("shell")]}
    run.reset_mock()
    with pytest.raises(LLMError, match="unavailable"):
        c.tool_loop([], model="m", system="s", definitions=[], run_tool=run)
    run.assert_not_called()


def test_tool_limit_counts_every_call(monkeypatch):
    c = client()
    monkeypatch.setattr(c, "response", Mock(return_value={"output": [call("read"), call("read")]}))
    run = Mock(return_value="ok")
    with pytest.raises(LLMError, match="limit"):
        c.tool_loop([], model="m", system="s", definitions=[function("read", "Read", {})],
                    run_tool=run, max_calls=1)
    assert run.call_count == 1


def test_budget_stop_cannot_silently_ignore_unknown_openai_costs():
    from job_pipeline.llm.budget import check

    with pytest.raises(LLMError, match="cannot enforce"):
        check(Secrets(JOB_PIPELINE_AUTH_MODE="openai_api", JOB_PIPELINE_MONTHLY_BUDGET=10,
                      JOB_PIPELINE_BUDGET_MODE="stop"))


def test_pkce_stable_host_cancel_and_no_token_in_status(credentials):
    first = login.start()
    params = parse_qs(urlsplit(first["auth_url"]).query)
    assert params["code_challenge_method"] == ["S256"]
    assert params["client_id"] == ["dynamic_agent_client"]
    assert urlsplit(params["redirect_uri"][0]).hostname == "127.0.0.1"
    assert "verifier" not in first and "nonce" not in first
    login.cancel()
    second = parse_qs(urlsplit(login.start()["auth_url"]).query)
    assert second["ext_agent_host_id"] == params["ext_agent_host_id"]
    assert second["state"] != params["state"]
    assert login.credential_path().stat().st_mode & 0o777 == 0o600


def test_callback_rejects_bad_state_before_exchange(credentials, monkeypatch):
    exchange = Mock()
    monkeypatch.setattr(login, "_post_token", exchange)
    params = parse_qs(urlsplit(login.start()["auth_url"]).query)
    response = httpx.get(params["redirect_uri"][0], params={"state": "wrong", "code": "code"})
    assert response.status_code == 400
    exchange.assert_not_called()
    assert not login.connected()


def test_new_login_stages_account_until_selected(credentials, monkeypatch):
    monkeypatch.setattr(login, "_post_token", lambda form: {
        "access_token": "fake-access", "refresh_token": "fake-refresh",
        "scope": "chatgpt.tokens.use.direct", "expires_in": 3600})
    monkeypatch.setattr(login, "_validated_identity",
                        lambda *args: {"sub": "subject", "email": "a@b"})
    params = parse_qs(urlsplit(login.start()["auth_url"]).query)
    httpx.get(params["redirect_uri"][0], params={"state": params["state"][0],
              "code": "code", "client_id": "account-one"})
    assert login.status()["state"] == "done"
    assert not login.connected()
    assert login.access_token("account-one") == "fake-access"
    assert "fake-access" not in json.dumps(login.accounts())
    login.select("account-one")
    assert login.connected()


def test_id_token_signature_audience_nonce_and_scope(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(login.jwt, "PyJWKClient", lambda *args, **kwargs: SimpleNamespace(
        get_signing_key_from_jwt=lambda token: SimpleNamespace(key=key.public_key())))
    claims = {"iss": "https://auth.openai.com", "aud": "account-one", "sub": "user",
              "exp": time.time() + 60, "nonce": "nonce"}
    tokens = {"id_token": jwt.encode(claims, key, algorithm="RS256"),
              "scope": "chatgpt.tokens.use.direct"}
    assert login._validated_identity(tokens, "account-one", "nonce")["sub"] == "user"
    for audience, nonce in [("wrong", "nonce"), ("account-one", "wrong")]:
        with pytest.raises(LLMError):
            login._validated_identity(tokens, audience, nonce)
    with pytest.raises(LLMError):
        login._validated_identity({**tokens, "scope": "openid"}, "account-one", "nonce")


def test_refresh_rotates_atomically_and_reuses_registration(credentials, monkeypatch):
    with login._lock():
        data = login._read()
        data.update(active="account-one", accounts={"account-one": {
            "subject": "user", "refresh_token": "old-refresh", "access_token": "old-access",
            "scope": "chatgpt.tokens.use.direct", "expires_at": 0}})
        login._write(data)
    exchange = Mock(return_value={"access_token": "new-access", "refresh_token": "new-refresh",
                                 "expires_in": 3600})
    monkeypatch.setattr(login, "_post_token", exchange)
    assert login.access_token() == "new-access"
    assert login.access_token() == "new-access"
    exchange.assert_called_once()
    assert exchange.call_args.args[0]["client_id"] == "account-one"
    assert login._read()["accounts"]["account-one"]["refresh_token"] == "new-refresh"


def test_logout_clears_tokens_keeps_registration(credentials, monkeypatch):
    with login._lock():
        data = login._read()
        data.update(active="account-one", accounts={"account-one": {
            "subject": "user", "refresh_token": "refresh", "id_token": "id"}})
        login._write(data)
    monkeypatch.setattr(login.httpx, "post",
                        lambda *args, **kwargs: SimpleNamespace(status_code=200))
    assert login.sign_out()["ok"]
    assert not login.connected()
    assert login._read()["accounts"]["account-one"] == {"subject": "user"}


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://user:pass@example.com",
                                "http://example.com:8000", "http://127.0.0.1"])
def test_public_reader_blocks_local_and_credential_urls(monkeypatch, url):
    from job_pipeline.llm.public_web import fetch

    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 80))])
    with pytest.raises(ValueError):
        fetch(url)


def test_research_only_promotes_fetched_text_to_evidence(monkeypatch):
    from job_pipeline.llm.research import web_research

    c = client()
    result = {"output": [{"type": "web_search_call", "action": {"sources": [
        {"url": "https://public.example/one", "title": "One"},
        {"url": "https://public.example/two", "title": "Two"}]}}, message("Model claim")]}
    monkeypatch.setattr(c, "response", Mock(return_value=result))
    monkeypatch.setattr("job_pipeline.llm.public_web.read_page", Mock(side_effect=[
        ("https://public.example/one", "Actual source text"), ValueError("blocked")]))
    evidence = web_research(c, "Public question", model="m")
    assert c.response.call_args.kwargs["required"] is True
    assert evidence.sources[0].kind == "page"
    assert evidence.sources[0].excerpt == "Actual source text"
    assert evidence.sources[1].kind == "listing" and not evidence.sources[1].excerpt


def test_failed_switch_preserves_connection(tmp_path, monkeypatch):
    import job_pipeline.ui.setup_routes as routes
    from job_pipeline import paths
    from job_pipeline.ui.server import create_app

    env = tmp_path / ".env"
    env.write_text("JOB_PIPELINE_AUTH_MODE=api_key\nANTHROPIC_API_KEY=old-key\n")
    monkeypatch.setattr(paths, "ENV_FILE", env)
    monkeypatch.setattr(routes, "self_check", lambda *args: {"ok": False, "detail": "failed"})
    with TestClient(create_app()) as app:
        result = app.post("/api/setup/auth", json={"mode": "openai_api", "api_key": "new-key"})
        assert result.status_code == 200 and not result.json()["ok"]
        assert "old-key" in env.read_text() and "new-key" not in env.read_text()
        app.app.state.jobi_busy = True
        assert app.post("/api/setup/auth", json={"mode": "openai_api"}).status_code == 409


def test_openai_import_preserves_source(tmp_path):
    from job_pipeline.importers.chrome_claude import import_chrome_claude_jsonl
    from job_pipeline.models import Source
    from job_pipeline.store import JobStore

    path = tmp_path / "jobs.jsonl"
    path.write_text(json.dumps({"company": "Example", "title": "Engineer",
                               "url": "https://example.com/job", "description": "Real JD"}))
    store = JobStore(tmp_path / "store.json")
    store.load()
    stats = import_chrome_claude_jsonl(path, store, source=Source.CHROME_OPENAI)
    assert stats.inserted == 1
    assert store.jobs[0].source == Source.CHROME_OPENAI


def test_browser_import_uses_observed_text_not_model_description(monkeypatch):
    from job_pipeline import openai_browser
    from job_pipeline.config import load_config
    from tests.conftest import EXAMPLE_CONFIG

    if not openai_browser.check_browser()["connected"]:
        pytest.skip("Google Chrome not installed")
    description = "Data Engineer. Build data pipelines using Python and SQL. " * 10
    monkeypatch.setattr(openai_browser, "fetch", lambda url, **kwargs: (
        url, f"<html><body>{description}</body></html>".encode(), {"content-type": "text/html"}))

    class FakeClient:
        def __init__(self, secrets):
            pass

        def tool_loop(self, items, **kwargs):
            page = json.loads(kwargs["run_tool"]("read_page", {"url": "https://example.com/job"}))
            assert "Data Engineer" in page["text"]
            denied = json.loads(kwargs["run_tool"]("read_page", {"url": "http://127.0.0.1"}))
            assert "error" in denied
            return "One matching job"

        def structured(self, *args, **kwargs):
            return openai_browser.Findings(jobs=[
                openai_browser.FoundJob(company="Example", title="Data Engineer",
                                        url="https://example.com/job"),
                openai_browser.FoundJob(company="Example", title="Invented title",
                                        url="https://example.com/job"),
                openai_browser.FoundJob(company="Example", title="Data Engineer",
                                        url="https://example.com/never-visited"),
            ])

    monkeypatch.setattr(openai_browser, "OpenAIClient", FakeClient)
    result = openai_browser.run({"job_urls": ["https://example.com/job"]},
        load_config(EXAMPLE_CONFIG), Secrets(JOB_PIPELINE_AUTH_MODE="openai_api"))
    assert len(result["jobs"]) == 1
    assert result["jobs"][0]["description"].strip() == description.strip()
    assert result["cost"] is None


@pytest.mark.parametrize("url, body, allowed", [
    ("https://example.myworkdayjobs.com/wday/cxs/example/careers/jobs",
     '{"limit":20,"offset":0,"searchText":"Engineer","appliedFacets":{}}', True),
    ("https://example.myworkdayjobs.com/wday/cxs/example/careers/apply", '{}', False),
    ("https://evil.example/wday/cxs/example/careers/jobs", '{}', False),
    ("https://example.myworkdayjobs.com/wday/cxs/example/careers/jobs",
     '{"email":"candidate@example.com"}', False),
    ("https://example.myworkdayjobs.com/wday/cxs/example/careers/jobs", '[]', False),
])
def test_browser_only_allows_read_only_workday_post(url, body, allowed):
    from job_pipeline.llm.public_web import workday_query

    assert workday_query(url, body) is allowed


def test_stream_reassembles_output_when_completion_envelope_is_empty(monkeypatch):
    from job_pipeline.llm.public_web import search_sources

    search = {"type": "web_search_call", "action": {"sources": [
        {"url": "https://public.example/official", "title": "Official"}]}}
    streaming(monkeypatch, [
        {"type": "response.output_item.done", "output_index": 0, "item": search},
        {"type": "response.output_item.done", "output_index": 1, "item": message("Sourced")},
        completed([]),
    ])
    result = client().response([], model="m", tools=[{"type": "web_search"}])
    assert search_sources(result) == [("https://public.example/official", "Official")]
    assert result["output"][1]["content"][0]["text"] == "Sourced"


def test_stream_overload_retries_before_text_but_never_duplicates_visible_text(monkeypatch):
    error = {"type": "response.failed", "response": {"error": {
        "code": "server_is_overloaded", "message": "never expose raw errors"}}}
    calls = []

    @contextmanager
    def stream(*args, **kwargs):
        calls.append(kwargs)
        events = [error] if len(calls) == 1 else [completed([message("OK")])]
        yield SimpleNamespace(status_code=200, iter_lines=lambda: iter(
            "data: " + json.dumps(e) for e in events))

    monkeypatch.setattr("job_pipeline.llm.openai_client.httpx.stream", stream)
    monkeypatch.setattr("job_pipeline.llm.openai_client.time.sleep", lambda _: None)
    assert client().text("request", model="m") == "OK"
    assert len(calls) == 2
    streaming(monkeypatch, [
        {"type": "response.output_text.delta", "delta": "Partial"}, error])
    pieces = []
    with pytest.raises(LLMError, match="server_is_overloaded"):
        client().response([], model="m", on_text=pieces.append)
    assert pieces == ["Partial"]
