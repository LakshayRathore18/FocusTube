"""Shared Workers AI REST authentication for RAG models."""

import re

import httpx

from ..config import get_settings
from .rag_errors import RagError


def configuration(model: str, error_code: str) -> tuple[str, str]:
    settings = get_settings()
    account = settings.cloudflare_account_id.strip()
    token = settings.cloudflare_api_token.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{32}", account) or not re.fullmatch(r"[!-~]+", token):
        raise RagError(error_code)
    return f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}", token


def client(token: str, timeout: float) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=timeout, headers={"Authorization": f"Bearer {token}"})
