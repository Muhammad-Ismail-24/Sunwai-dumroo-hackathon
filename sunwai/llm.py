"""Structured Gemini calls, a local response cache, and offline estimates."""

import hashlib
import json
import re
import time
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
_last_request = float("-inf")
_TIMEOUT_MS = 20_000
_REQUEST_INTERVAL_SECONDS = 1.0


class LLMError(Exception):
    """The requested structured output could not be produced."""


class LLMUnavailable(LLMError):
    """No model response is available without a live request."""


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


def _pace_request() -> None:
    global _last_request
    with _request_lock:
        wait = _REQUEST_INTERVAL_SECONDS - (time.monotonic() - _last_request)
        if wait > 0:
            time.sleep(wait)
        _last_request = time.monotonic()


def _generate(prompt: str, schema: type[_Model]) -> str:
    options = types.HttpOptions(
        timeout=_TIMEOUT_MS, retry_options=types.HttpRetryOptions(attempts=1)
    )
    request = types.GenerateContentConfig(
        temperature=0,
        response_mime_type="application/json",
        response_json_schema=schema.model_json_schema(),
    )
    reason = "Gemini produced no response"
    with genai.Client(api_key=config.GEMINI_API_KEY, vertexai=False, http_options=options) as client:
        for attempt in range(config.MAX_RETRIES + 1):
            _pace_request()
            try:
                response = client.models.generate_content(
                    model=config.GEMINI_MODEL, contents=prompt, config=request
                )
                return response.text or ""
            except errors.APIError as error:
                status = error.code
                if status != httpx.codes.TOO_MANY_REQUESTS and not httpx.codes.is_server_error(status):
                    raise LLMError(f"Gemini rejected the request (HTTP {status})") from None
                reason = f"Gemini remained unavailable (HTTP {status})"
            except httpx.TransportError:
                reason = "Gemini request timed out or had a connection error"
            if attempt < config.MAX_RETRIES:
                time.sleep(2 ** attempt)
    raise LLMError(reason)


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
        text = _generate(prompt, schema)
        result = schema.model_validate_json(text)
    except ValidationError:
        raise LLMError("Gemini returned invalid JSON or a response outside the requested schema") from None
    _save_response(key, result)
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
