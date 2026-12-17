"""Responses transport shared by OpenAI API keys and Sign in with ChatGPT.

ChatGPT's direct OSS flow requires streaming, store=false, full conversation
history and namespaced local tools. Never fall back to a different provider.
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx
from pydantic import ValidationError

from ..config import Secrets
from .base import LLMError, T, tool_schema_for

API = "https://api.openai.com/v1"


def response_text(response: dict[str, Any]) -> str:
    return "".join(str(c.get("text", "")) for item in response.get("output", [])
                   if item.get("type") == "message" for c in item.get("content", [])
                   if c.get("type") == "output_text")


def functions(definitions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "namespace", "name": "job_pipeline",
             "description": "Job Pipeline's explicitly permitted local operations.",
             "tools": definitions}] if definitions else []


def function(name: str, description: str, schema: dict[str, Any]) -> dict[str, Any]:
    # Existing schemas include open dictionaries; strict=true would reject them.
    # The same Pydantic schemas validate every result/argument locally.
    return {"type": "function", "name": name, "description": description,
            "parameters": schema, "strict": False}


class _RetryableResponse(Exception):
    """Transient stream failure before any text reached the caller."""


class OpenAIClient:
    def __init__(self, secrets: Secrets):
        self.secrets = secrets
        self.auth_mode: str = secrets.auth_mode
        self.account_id = secrets.chatgpt_account_id
        if self.auth_mode == "chatgpt" and not self.account_id:
            from ..onboarding.chatgpt_login import accounts

            self.account_id = str(accounts()["active"])
        if self.auth_mode == "openai_api" and not secrets.openai_api_key:
            raise LLMError("Add an OpenAI API key on the Setup page first.")

    def resolve_model(self, model: str) -> str:
        if model.startswith("claude-") or model in {"haiku", "sonnet", "opus"}:
            if "haiku" in model and self.secrets.openai_fast_model:
                return self.secrets.openai_fast_model
            return self.secrets.openai_model
        return model or self.secrets.openai_model

    def _headers(self) -> dict[str, str]:
        if self.auth_mode == "chatgpt":
            from ..onboarding.chatgpt_login import access_token

            token = access_token(self.account_id)
        else:
            token = self.secrets.openai_api_key
        return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def models(self) -> list[dict[str, str]]:
        try:
            r = httpx.get(f"{API}/models", headers=self._headers(), timeout=30)
            r.raise_for_status()
            body = r.json()
            if self.auth_mode == "chatgpt":
                return [{"id": m["slug"], "name": m.get("display_name", m["slug"])}
                        for m in body.get("models", []) if m.get("visibility") == "list"]
            return [{"id": m["id"], "name": m["id"]} for m in body.get("data", [])
                    if m.get("id", "").startswith(("gpt-", "o3", "o4"))]
        except (httpx.HTTPError, ValueError, KeyError) as e:
            raise LLMError("Could not load OpenAI models. Check your connection.") from e

    def response(self, items: list[dict[str, Any]], *, model: str,
                 instructions: str = "", tools: list[dict[str, Any]] | None = None,
                 required: bool = False, max_tokens: int = 8000,
                 on_text: Callable[[str], None] | None = None,
                 deadline: float | None = None) -> dict[str, Any]:
        from .budget import check
        from .usage import record

        check(self.secrets)
        model = self.resolve_model(model)
        end = deadline or time.monotonic() + 180
        payload: dict[str, Any] = {"model": model, "input": items, "store": False,
            "stream": True, "instructions": instructions,
            "include": ["reasoning.encrypted_content"]}
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "required" if required else "auto"
            payload["parallel_tool_calls"] = False
            if any(t["type"] == "web_search" for t in tools):
                payload["include"].append("web_search_call.action.sources")
        if self.auth_mode == "openai_api":
            payload["max_output_tokens"] = max_tokens
        for attempt in range(3):
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise LLMError("OpenAI request reached its time limit.")
            finished_items: dict[int, dict[str, Any]] = {}
            streamed_text = False
            try:
                with httpx.stream("POST", f"{API}/responses", json=payload,
                                  headers=self._headers(), timeout=min(120, remaining)) as r:
                    if r.status_code in (429, 500, 502, 503) and attempt < 2:
                        time.sleep(min(2 ** attempt, max(0, end - time.monotonic())))
                        continue
                    if r.status_code >= 400:
                        label = "Sign in again" if r.status_code in (401, 403) else (
                            "Check your plan usage" if r.status_code == 429 else
                            "Check the selected model and connection")
                        raise LLMError(f"OpenAI request failed (HTTP {r.status_code}). {label}.")
                    for line in r.iter_lines():
                        if time.monotonic() > end:
                            raise LLMError("OpenAI request reached its time limit.")
                        if not line.startswith("data:") or line[5:].strip() == "[DONE]":
                            continue
                        event = json.loads(line[5:])
                        kind = event.get("type")
                        if (kind == "response.output_item.done" and
                                isinstance(event.get("item"), dict)):
                            finished_items[int(event["output_index"])] = event["item"]
                        if kind == "response.output_text.delta" and on_text:
                            streamed_text = True
                            on_text(str(event.get("delta", "")))
                        if kind in {"error", "response.failed", "response.incomplete"}:
                            error = ((event.get("response") or {}).get("error") or
                                     event.get("error") or {})
                            code = str(error.get("code", "")) if isinstance(error, dict) else ""
                            if (code in {"server_is_overloaded", "server_error",
                                         "rate_limit_exceeded"} and attempt < 2 and
                                    not streamed_text):
                                raise _RetryableResponse()
                            detail = f" ({code})" if re.fullmatch(r"[a-z_]{1,60}", code) else ""
                            raise LLMError(
                                f"OpenAI could not complete the response{detail}. Try again.")
                        if kind == "response.completed":
                            result = dict(event.get("response", {}))
                            # Some streaming routes omit output from the completion envelope.
                            # Completed item events remain authoritative, including citations.
                            if not result.get("output") and finished_items:
                                result["output"] = [finished_items[i]
                                                    for i in sorted(finished_items)]
                            if result.get("status") != "completed":
                                raise LLMError("OpenAI returned an incomplete response.")
                            if any(c.get("type") == "refusal" for i in result.get("output", [])
                                   for c in i.get("content", [])):
                                raise LLMError("OpenAI declined this request.")
                            u = result.get("usage") or {}
                            record(model=model, source=self.auth_mode, cost_usd=None,
                                   input_tokens=int(u.get("input_tokens", 0)),
                                   output_tokens=int(u.get("output_tokens", 0)))
                            return dict(result)
                raise LLMError("OpenAI disconnected before completing the response.")
            except _RetryableResponse:
                time.sleep(min(2 ** attempt, max(0, end - time.monotonic())))
                continue
            except (httpx.HTTPError, ValueError) as e:
                raise LLMError("OpenAI connection interrupted. Please try again.") from e
        raise LLMError("OpenAI is temporarily unavailable. Try again shortly.")

    def text(self, prompt: str, *, model: str, system: str | None = None,
             max_tokens: int = 2000) -> str:
        response = self.response([{"role": "user", "content": prompt}], model=model,
                                 instructions=system or "", max_tokens=max_tokens)
        text = response_text(response)
        if not text.strip():
            raise LLMError("OpenAI returned no text.")
        return text

    def structured(self, prompt: str, schema: type[T], *, model: str,
                   system: str | None = None, max_tokens: int = 4000,
                   tool_name: str = "submit",
                   tool_description: str = "Submit the structured answer.") -> T:
        items: list[dict[str, Any]] = [{"role": "user", "content": prompt}]
        definitions = functions([function(tool_name, tool_description, tool_schema_for(schema))])
        deadline = time.monotonic() + 240
        for _ in range(2):
            result = self.response(items, model=model, instructions=system or "",
                                   tools=definitions, required=True, max_tokens=max_tokens,
                                   deadline=deadline)
            calls = [i for i in result.get("output", []) if i.get("type") == "function_call"]
            if len(calls) == 1 and calls[0].get("name") == tool_name:
                try:
                    return schema.model_validate_json(calls[0]["arguments"])
                except (ValidationError, ValueError, KeyError):
                    pass
            # Retry from the original request; malformed tool history is never replayed.
            items = [{"role": "user", "content": prompt + "\nYour previous answer did not "
                      "validate. Call the submit tool once with all required fields, correct "
                      "types and values allowed by its schema. Do not invent missing facts."}]
        raise LLMError("OpenAI's answer did not match the required format after two attempts.")

    def tool_loop(self, items: list[dict[str, Any]], *, model: str, system: str,
                  definitions: list[dict[str, Any]],
                  run_tool: Callable[[str, dict[str, Any]], str],
                  on_text: Callable[[str], None] | None = None,
                  max_calls: int = 12, seconds: int = 300) -> str:
        history = list(items)
        allowed = {d["name"] for d in definitions}
        deadline = time.monotonic() + seconds
        count = 0
        for _ in range(max_calls + 1):
            result = self.response(history, model=model, instructions=system,
                                   tools=functions(definitions), on_text=on_text, deadline=deadline)
            output = result.get("output", [])
            calls = [i for i in output if i.get("type") == "function_call"]
            if not calls:
                return response_text(result)
            history.extend(output)
            for call in calls:
                count += 1
                if count > max_calls or time.monotonic() >= deadline:
                    raise LLMError("This run reached its action or time limit. Narrow the request.")
                if call.get("name") not in allowed or call.get("namespace") not in (
                    None, "job_pipeline"
                ):
                    raise LLMError("OpenAI requested an unavailable tool.")
                try:
                    args = json.loads(call["arguments"])
                    if not isinstance(args, dict):
                        raise ValueError()
                except (ValueError, KeyError) as e:
                    raise LLMError("OpenAI returned invalid tool arguments.") from e
                value = run_tool(call["name"], args)
                history.append({"type": "function_call_output", "call_id": call["call_id"],
                                "output": value})
        raise LLMError("This run reached its action limit.")
