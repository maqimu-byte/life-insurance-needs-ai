"""The AI layer: an LLM reads and writes language, never does the arithmetic.

1. ``extract_factfind``: free-text meeting notes -> a validated ``FactFind``.
   The model fills a JSON structure; pydantic validates it. If validation
   fails, the error is sent back once so the model can correct itself.
2. ``draft_explanation``: engine result -> plain-language draft. Every number
   in the draft is then checked against the engine (``src.explain``). If any
   number doesn't match, the model gets one chance to fix it; a draft that
   still fails is returned *flagged*, never silently passed on.
3. ``field_accuracy`` / ``evaluate_extraction``: measure extraction quality
   against hand-labelled examples.

Any object with a ``complete(system, prompt) -> str`` method can be used as
the model, which keeps the code testable without an API key (see tests).
"""
from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from pydantic import ValidationError

from src.explain import CheckReport, check_numbers
from src.factfind import FactFind
from src.needs import NeedsResult


class LLMClient(Protocol):
    def complete(self, system: str, prompt: str) -> str: ...


class AnthropicClient:
    """Minimal client for the Anthropic Messages API (standard library only).

    Needs the environment variable ANTHROPIC_API_KEY. The model can be set
    with LLM_MODEL.
    """

    URL = "https://api.anthropic.com/v1/messages"

    def __init__(self, model: str | None = None, max_tokens: int = 2000, timeout: int = 60):
        self.api_key = os.environ.get("ANTHROPIC_API_KEY")
        if not self.api_key:
            raise RuntimeError("Set ANTHROPIC_API_KEY to use the LLM features.")
        self.model = model or os.environ.get("LLM_MODEL", "claude-sonnet-5-5")
        self.max_tokens, self.timeout = max_tokens, timeout

    def complete(self, system: str, prompt: str) -> str:
        body = {"model": self.model, "max_tokens": self.max_tokens,
                "system": system, "messages": [{"role": "user", "content": prompt}]}
        req = urllib.request.Request(self.URL, data=json.dumps(body).encode(), headers={
            "x-api-key": self.api_key, "anthropic-version": "2023-06-01",
            "content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.load(resp)
        except urllib.error.HTTPError as err:
            # The API explains what went wrong in the response body; show it.
            detail = err.read().decode(errors="replace")
            raise RuntimeError(f"Anthropic API error {err.code} for model {self.model!r}: {detail}") from None
        return "".join(part.get("text", "") for part in data["content"])


# ---------------------------------------------------------------------------
# 1. Extraction
# ---------------------------------------------------------------------------

EXTRACT_SYSTEM = (
    "You turn an insurance advisor's meeting notes into JSON for a needs-analysis tool. "
    "Use only facts stated in the notes. If a value is not mentioned, leave the field out so "
    "the default applies; never guess. Amounts are plain numbers in dollars (78000, not '$78K'). "
    "Percentages are decimals (70% -> 0.7). Reply with the JSON object only.")


def _extract_prompt(notes: str) -> str:
    schema = json.dumps(FactFind.model_json_schema(), indent=1)
    return f"JSON schema:\n{schema}\n\nMeeting notes:\n<<<\n{notes}\n>>>"


def _parse_json(text: str) -> dict:
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    start, end = text.find("{"), text.rfind("}")
    return json.loads(text[start:end + 1])


def extract_factfind(notes: str, client: LLMClient, retries: int = 1) -> FactFind:
    prompt = _extract_prompt(notes)
    for attempt in range(retries + 1):
        reply = client.complete(EXTRACT_SYSTEM, prompt)
        try:
            return FactFind.model_validate(_parse_json(reply))
        except (ValidationError, ValueError) as err:
            if attempt == retries:
                raise
            prompt = (f"{_extract_prompt(notes)}\n\nYour previous answer was:\n{reply}\n\n"
                      f"It failed validation with this error:\n{err}\nReturn corrected JSON only.")
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# 2. Explanation
# ---------------------------------------------------------------------------

EXPLAIN_SYSTEM = (
    "You draft a short, plain-language summary of a life insurance needs analysis for a licensed "
    "advisor to review before it goes to the client. Rules: (1) use only numbers that appear in "
    "the data; never calculate, re-add or estimate a new number; (2) you may round, e.g. "
    "$1,147,207 -> about $1.15 million; (3) explain what each need is for in everyday words; "
    "(4) mention that group coverage ends if the client changes jobs when it applies; (5) do not "
    "recommend a specific product or insurer; (6) keep the insured's income and the income target "
    "apart: e.g. '70% of Daniel's $78,000 after-tax income, a target of $54,600 a year'; (7) about 200 "
    "words, no headings.")


@dataclass
class Draft:
    text: str
    check: CheckReport
    attempts: int

    @property
    def needs_review(self) -> bool:
        return not self.check.ok


def draft_explanation(result: NeedsResult, ff: FactFind, client: LLMClient, retries: int = 1) -> Draft:
    data = json.dumps(result.as_dict(), indent=1)
    prompt = f"Needs analysis data:\n{data}"
    for attempt in range(1, retries + 2):
        text = client.complete(EXPLAIN_SYSTEM, prompt).strip()
        report = check_numbers(text, result, ff)
        if report.ok or attempt > retries:
            return Draft(text, report, attempt)
        bad = ", ".join(m.text for m in report.unmatched)
        prompt = (f"Needs analysis data:\n{data}\n\nYour draft:\n{text}\n\n"
                  f"These numbers do not appear in the data: {bad}. Rewrite the draft using only "
                  f"numbers from the data.")
    raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# 3. Evaluation
# ---------------------------------------------------------------------------


def _flatten(obj, prefix=""):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _flatten(v, f"{prefix}.{k}" if prefix else k)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _flatten(v, f"{prefix}[{i}]")
    else:
        yield prefix, obj


def field_accuracy(pred: FactFind, gold: FactFind, rel_tol: float = 0.005) -> dict:
    """Share of the gold fact-find's fields that the prediction got right.
    Numbers count as right within 0.5%; names are compared case-insensitively."""
    p, g = dict(_flatten(pred.model_dump())), dict(_flatten(gold.model_dump()))
    wrong = []
    for key, gv in g.items():
        pv = p.get(key)
        if isinstance(gv, (int, float)) and not isinstance(gv, bool) and isinstance(pv, (int, float)):
            ok = abs(pv - gv) <= rel_tol * max(abs(gv), 1)
        elif isinstance(gv, str) and isinstance(pv, str):
            ok = pv.strip().lower() == gv.strip().lower()
        else:
            ok = pv == gv
        if not ok:
            wrong.append((key, gv, pv))
    extra = sorted(set(p) - set(g))
    return {"fields": len(g), "correct": len(g) - len(wrong),
            "accuracy": (len(g) - len(wrong)) / len(g), "wrong": wrong, "extra_fields": extra}


def evaluate_extraction(client: LLMClient, folder: str | Path = "examples/households") -> list[dict]:
    """Run extraction on every <name>.txt that has a hand-labelled <name>.json."""
    rows = []
    for txt in sorted(Path(folder).glob("*.txt")):
        gold = FactFind.model_validate_json(txt.with_suffix(".json").read_text())
        try:
            pred = extract_factfind(txt.read_text(), client)
            rows.append({"example": txt.stem, **field_accuracy(pred, gold)})
        except (ValidationError, ValueError) as err:
            rows.append({"example": txt.stem, "fields": None, "accuracy": 0.0, "error": str(err)})
    return rows
