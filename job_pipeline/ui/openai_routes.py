"""Connection management without returning credentials to the browser."""
from __future__ import annotations

import asyncio
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from ..config import load_secrets
from ..llm.base import LLMError
from ..llm.openai_client import OpenAIClient
from ..onboarding import chatgpt_login
from .setup_routes import AuthBody, _connection_idle


class AccountBody(BaseModel):
    account_id: str = ""


def register_openai_routes(app: FastAPI) -> None:
    @app.get("/api/setup/openai/accounts")
    async def accounts() -> dict[str, Any]:
        return await asyncio.to_thread(chatgpt_login.accounts)

    @app.post("/api/setup/openai/login")
    async def login(body: AccountBody) -> dict[str, Any]:
        _connection_idle(app)
        try:
            return await asyncio.to_thread(chatgpt_login.start, body.account_id)
        except LLMError as e:
            raise HTTPException(400, str(e)) from e

    @app.get("/api/setup/openai/login")
    async def login_status() -> dict[str, Any]:
        return chatgpt_login.status()

    @app.post("/api/setup/openai/cancel")
    async def cancel() -> dict[str, Any]:
        return await asyncio.to_thread(chatgpt_login.cancel)

    @app.post("/api/setup/openai/logout")
    async def logout() -> dict[str, Any]:
        _connection_idle(app)
        async with app.state.lock:
            return await asyncio.to_thread(chatgpt_login.sign_out)

    @app.post("/api/setup/openai/models")
    async def models(body: AuthBody) -> dict[str, Any]:
        s = load_secrets().model_copy(update={
            "auth_mode": body.mode, "openai_api_key": body.api_key or load_secrets().openai_api_key,
            "chatgpt_account_id": body.account_id or load_secrets().chatgpt_account_id,
        })
        if s.provider != "openai":
            raise HTTPException(400, "Connect OpenAI first to list available models.")
        try:
            return {"models": await asyncio.to_thread(OpenAIClient(s).models)}
        except LLMError as e:
            raise HTTPException(503, str(e)) from e

    @app.get("/api/setup/openai/browser")
    async def browser() -> dict[str, Any]:
        from ..openai_browser import check_browser

        return await asyncio.to_thread(check_browser)
