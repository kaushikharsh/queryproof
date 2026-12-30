"""Chooses the AI model. QP_MODEL=provider:model is the only thing to change to switch.

LangChain is the adapter: every provider it supports answers through the same BaseChatModel interface, so nothing else
in this project knows which company is behind it.
"""

import os
import time
from dataclasses import dataclass

from dotenv import load_dotenv
from langchain.chat_models import init_chat_model
from langchain.embeddings import init_embeddings
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel, LanguageModelInput
from langchain_core.messages import AIMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from langchain_core.runnables import Runnable

from queryproof.demo import DemoModel

DEFAULT = "google_genai:gemini-3.5-flash-lite"
DEFAULT_EMBEDDER = "google_genai:gemini-embedding-001"

RETRY_WAITS_S = (1, 4)  # two more tries after a dropped connection


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens. The spending limit counts these even while a free tier charges nothing."""
    name: str
    input: float
    cached_input: float
    output: float


# Paid prices on 2026-12-24, from ai.google.dev/gemini-api/docs/pricing and developers.openai.com/api/docs/pricing.
# OpenAI input uses the higher cache-write rate, so the estimate never comes out too low.
PRICES = {price.name: price for price in (
    Price("google_genai:gemini-3.5-flash-lite", 0.30, 0.03, 2.50),
    Price("google_genai:gemini-helium", 1.50, 0.075, 7.50),
    Price("openai:gpt-6-luna", 0.125, 0.01, 0.50),
    Price("openai:gpt-6.1-terra", 1.25, 0.05, 5.00),
)}
KEYS = {"google_genai": "GOOGLE_API_KEY", "openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
        "groq": "GROQ_API_KEY", "mistralai": "MISTRAL_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


def load_model() -> tuple[BaseChatModel, Price]:
    """Build the model named in the settings. Exits with what to fix when a setting is wrong."""
    load_dotenv()
    name = os.environ.get("QP_MODEL") or DEFAULT
    if name == "demo":
        return DemoModel(), Price("demo", 0, 0, 0)
    provider, _, model = name.partition(":")
    if not model:
        raise SystemExit(f"QP_MODEL must look like provider:model, for example {DEFAULT}. It is {name}.")
    price = _price(name)
    _require_key(provider)

    # Five tries is Google's own default. Two let short server faults end a run.
    options = {"timeout": 60, "max_retries": 5, "max_tokens": 8000}
    if provider == "openai":
        options["use_responses_api"] = True
    if per_minute := os.environ.get("QP_REQUESTS_PER_MINUTE"):
        options["rate_limiter"] = InMemoryRateLimiter(requests_per_second=float(per_minute) / 60, max_bucket_size=1)
    try:
        return init_chat_model(model, model_provider=provider, **options), price
    except (ImportError, ValueError) as error:
        raise SystemExit(f"Could not set up {name}: {error}") from error


def load_embedder() -> tuple[Embeddings, str]:
    """Build the embedder named in QP_EMBEDDER. After changing it, run load_docs again: vectors from two models don't mix."""
    load_dotenv()
    name = os.environ.get("QP_EMBEDDER") or DEFAULT_EMBEDDER
    provider = name.partition(":")[0]
    _require_key(provider)
    size = {"google_genai": "output_dimensionality", "openai": "dimensions"}.get(provider)
    try:
        return init_embeddings(name, **({size: 768} if size else {})), name
    except (ImportError, ValueError) as error:
        raise SystemExit(f"Could not set up {name}: {error}") from error


def ask(model: Runnable, messages: LanguageModelInput) -> AIMessage:
    """Get the model's reply, asking again if the connection drops. Google's library retries other faults, but not this one."""
    for wait in RETRY_WAITS_S:
        try:
            return model.invoke(messages)
        except Exception as error:
            # By name, because httpx and its copy httpx2 each have their own class.
            if type(error).__name__ != "RemoteProtocolError":
                raise
            time.sleep(wait)
    return model.invoke(messages)


def cost_usd(reply: AIMessage, price: Price) -> float:
    usage = reply.usage_metadata or {}
    cached = usage.get("input_token_details", {}).get("cache_read", 0)
    return ((usage.get("input_tokens", 0) - cached) * price.input + cached * price.cached_input
            + usage.get("output_tokens", 0) * price.output) / 1e6


def _require_key(provider: str) -> None:
    key = KEYS.get(provider)
    if key and not os.environ.get(key):
        raise SystemExit(f"{key} is missing. Add it to the .env file in the project folder.")


def _price(name: str) -> Price:
    custom = os.environ.get("QP_PRICE")
    if not custom:
        if name in PRICES:
            return PRICES[name]
        raise SystemExit(f"No price is known for {name}, so the spending limit cannot work. Set QP_PRICE to dollars per "
                         "million tokens: input,cached input,output. Use 0,0,0 for a model on your own computer.")
    try:
        amounts = [float(part) for part in custom.split(",")]
        return Price(name, *amounts)
    except (ValueError, TypeError) as error:
        raise SystemExit("QP_PRICE must be three numbers, such as 0.30,0.03,2.50.") from error
