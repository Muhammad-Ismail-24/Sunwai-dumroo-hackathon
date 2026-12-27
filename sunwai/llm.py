"""Structured Gemini calls, a local response cache, and offline estimates."""

import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Callable
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from typing import Any, TypeVar

import httpx
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, ValidationError

from . import config
from .contracts import Category, Facts

_Model = TypeVar("_Model", bound=BaseModel)
_cache_lock = Lock()
_request_lock = Lock()

# Older google-genai versions send requests with httpx, newer ones with httpx2.
_CONNECTION_ERRORS = tuple(import_module(name).TransportError
                           for name in ("httpx", "httpx2") if find_spec(name))

# What this run has learned about each model. Restarting the program forgets it.
_next_turn: dict[str, float] = {}
_unusable: set[str] = set()  # Over the daily limit, or unknown to Google.
answers_by_model: Counter[str] = Counter()
on_switch: Callable[[str, str, str], None] = lambda old, new, reason: None


class LLMError(Exception):
    """The requested structured output could not be produced."""


class LLMUnavailable(LLMError):
    """No model response is available without a live request."""


class LLMKeyError(LLMError):
    """The API key was refused, so no model can answer."""


class _NextModel(Exception):
    """This model cannot answer. The text says why."""


def _read_cache() -> dict[str, Any]:
    try:
        entries = json.loads(config.LLM_CACHE_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        raise LLMError("Could not read the response cache") from None
    if not isinstance(entries, dict):
        raise LLMError("The response cache must contain a JSON object")
    return entries


def _save_response(key: str, result: BaseModel) -> None:
    with _cache_lock:
        entries = _read_cache()
        entries[key] = result.model_dump(mode="json")
        path = config.LLM_CACHE_PATH
        temporary_path = None
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as file:
                temporary_path = Path(file.name)
                json.dump(entries, file, indent=2, ensure_ascii=False, sort_keys=True)
                file.write("\n")
            temporary_path.replace(path)
        except OSError:
            raise LLMError("Could not save the response cache") from None
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)


# Choosing and pacing models

def _models() -> list[tuple[str, int]]:
    """Models in the order to try them, each with its requests per minute."""
    listed = list(config.LLM_MODELS)
    if not config.GEMINI_MODEL:
        return listed
    limit = dict(listed).get(config.GEMINI_MODEL, config.LLM_DEFAULT_RPM)
    return [(config.GEMINI_MODEL, limit)] + [item for item in listed if item[0] != config.GEMINI_MODEL]


def _wait_turn(model: str, requests_per_minute: int) -> None:
    """Space out requests to one model. Other models are not held up."""
    with _request_lock:
        now = time.monotonic()
        turn = max(now, _next_turn.get(model, now))
        _next_turn[model] = turn + 60 / requests_per_minute
    if turn > now:
        time.sleep(turn - now)


def _error_details(error: errors.APIError) -> list[dict[str, Any]]:
    body = error.details if isinstance(error.details, dict) else {}
    details = body.get("error", body).get("details", [])
    return [item for item in details if isinstance(item, dict)]


def _is_key_error(error: errors.APIError) -> bool:
    """Google reports a wrong key as 400 with a reason, not only as 401 or 403."""
    invalid = any(item.get("reason") == "API_KEY_INVALID" for item in _error_details(error))
    return invalid or error.code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN)


def _rate_limit(error: errors.APIError) -> tuple[bool, float]:
    """Read a 429: is it a daily limit, and how many seconds should we wait?"""
    details = _error_details(error)
    quotas = [str(quota.get("quotaId")) for item in details for quota in item.get("violations", [])]
    delays = [re.fullmatch(r"(\d+(?:\.\d+)?)s", str(item.get("retryDelay"))) for item in details]
    wait = next((float(delay[1]) for delay in delays if delay), config.LLM_RATE_LIMIT_WAIT)
    return any("PerDay" in quota for quota in quotas), wait


def _wait_after(error: Exception, model: str, attempt: int) -> float:
    """Seconds to wait before asking the same model again, or raise _NextModel to give up on it."""
    if not isinstance(error, errors.APIError):
        reason, wait, retries = "timed out or lost the connection", 2 ** attempt, config.MAX_RETRIES
    elif _is_key_error(error):
        raise LLMKeyError(f"Gemini refused the API key (HTTP {error.code}). Check GEMINI_API_KEY in .env")
    elif error.code == httpx.codes.TOO_MANY_REQUESTS:
        is_daily, wait = _rate_limit(error)
        if is_daily:
            _unusable.add(model)
            raise _NextModel("daily limit reached")
        reason, retries = "still over its per-minute limit", config.LLM_RATE_LIMIT_RETRIES
    elif httpx.codes.is_server_error(error.code):
        reason, wait, retries = f"unavailable (HTTP {error.code})", 2 ** attempt, config.MAX_RETRIES
    else:
        if error.code == httpx.codes.NOT_FOUND:
            _unusable.add(model)
        raise _NextModel(f"rejected the request (HTTP {error.code})")
    if attempt >= retries:
        raise _NextModel(reason)
    return wait


def _ask_model(client: genai.Client, model: str, requests_per_minute: int, prompt: str,
               request: types.GenerateContentConfig) -> str:
    """Ask one model, waiting and retrying when that can help."""
    timeout = config.LLM_SLOW_TIMEOUTS.get(model, config.LLM_TIMEOUT) * 1000
    request = request.model_copy(update={"http_options": types.HttpOptions(timeout=timeout)})
    attempts: Counter[str] = Counter()
    while True:
        _wait_turn(model, requests_per_minute)
        try:
            return client.models.generate_content(model=model, contents=prompt, config=request).text or ""
        except (errors.APIError, *_CONNECTION_ERRORS) as error:
            kind = "limit" if getattr(error, "code", None) == httpx.codes.TOO_MANY_REQUESTS else "fault"
            wait = _wait_after(error, model, attempts[kind])
        attempts[kind] += 1
        time.sleep(wait)


def _generate(prompt: str, schema: type[_Model]) -> tuple[str, str]:
    """Return the reply and the name of the model that wrote it."""
    options = types.HttpOptions(
        timeout=config.LLM_TIMEOUT * 1000, retry_options=types.HttpRetryOptions(attempts=1)
    )
    request = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
    )
    models = [item for item in _models() if item[0] not in _unusable]
    if not models:
        raise LLMError("Every model has reached its daily limit or is unavailable")
    with genai.Client(api_key=config.GEMINI_API_KEY, vertexai=False, http_options=options) as client:
        for index, (model, limit) in enumerate(models):
            try:
                return _ask_model(client, model, limit, prompt, request), model
            except _NextModel as problem:
                reason = str(problem)
                if index + 1 < len(models):
                    on_switch(model, models[index + 1][0], reason)
    raise LLMError(f"Every model failed. The last one, {model}: {reason}")


def ask_json(prompt: str, schema: type[_Model], cache_key: str) -> _Model:
    """Return a validated response for this prompt, schema, and cache namespace."""
    mode = config.LLM_MODE
    if mode not in {"live", "auto", "offline"}:
        raise LLMError("LLM_MODE must be live, auto, or offline")
    identity = json.dumps([cache_key, schema.__name__, prompt], ensure_ascii=False)
    key = hashlib.sha256(identity.encode("utf-8")).hexdigest()
    if mode != "live":
        with _cache_lock:
            entries = _read_cache()
        if key in entries:
            try:
                return schema.model_validate(entries[key])
            except ValidationError:
                if mode == "offline" or not config.GEMINI_API_KEY:
                    raise LLMUnavailable("The cached response failed schema validation") from None
    if mode == "offline" or not config.GEMINI_API_KEY:
        raise LLMUnavailable("No cached response is available and Gemini is disabled or has no key")
    try:
        text, model = _generate(prompt, schema)
        result = schema.model_validate_json(text)
    except ValidationError:
        raise LLMError("Gemini returned invalid JSON or a response outside the requested schema") from None
    _save_response(key, result)
    answers_by_model[model] += 1
    return result


_CATEGORY_TERMS = {
    Category.EXAM: r"\b(exams?|resit|retake|answer booklet|invigilator|marking rubric)\b",
    Category.CONDUCT: r"\b(harass\w*|threaten\w*|bully\w*|classmate|hurt themselves)\b",
    Category.FEES: r"\b(fees?|charges?|refund|receipt|waiver)\b",
    Category.SCHEDULE: r"\b(timetable|workshop|classes?|calendar|seminar|lecture|studio slot)\b",
    Category.IT: r"\b(wi-fi|wifi|password|login|network|printer queue)\b",
    Category.FACILITIES: r"\b(labs?|sockets?|wires?|fountain|leak\w*|railing|ceiling|stair\w*|extension lead)\b",
}
_SAFETY_TERMS = (
    r"\b(exposed (?:live )?wire|live wire|sparks?|gas (?:smell|leak)|smell of gas"
    r"|fire in|blocked fire exit|fire exit.{0,35}blocks?|power sockets?|electric shock"
    r"|threatened to|harass\w*|self-harm|hurt themselves|\w*injured|could fall|nearly fell)\b"
    r"|\b(?:water|leak\w*)\b.{0,45}\b(?:sockets?|extension leads?|electrical outlets?)\b"
)
_PROPERTY_TERMS = r"\b(sparks?|fire in|damag\w*|ruined|already wet)\b"


def fallback_reader(text: str) -> Facts:
    """Estimate facts from the complaint alone when no model response is available."""
    source = text.strip()
    normalized = " ".join(source.lower().split())
    category = next(
        (category for category, terms in _CATEGORY_TERMS.items() if re.search(terms, normalized)),
        Category.OTHER,
    )
    deadline = re.search(r"\b(?:in|within|due in) (\d{1,5}) hours?\b", normalized)
    people = re.search(r"\b(\d{1,5}) (?:of us|students|candidates|people)\b", normalized)
    return Facts(
        category=category,
        summary=f"Offline estimate: {' '.join(source.split())}",
        life_or_safety_risk=bool(re.search(_SAFETY_TERMS, normalized)),
        property_risk=bool(re.search(_PROPERTY_TERMS, normalized)),
        deadline_hours=int(deadline[1]) if deadline else None,
        people_affected=int(people[1]) if people else None,
        evidence=source,
    )
