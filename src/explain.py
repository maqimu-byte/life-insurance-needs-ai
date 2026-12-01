"""Plain-language summaries of a needs analysis, and a checker that makes
sure every number in a summary really comes from the engine.

The checker is the safety net for the LLM layer: a model may write fluent
text with a wrong figure in it. Before a draft reaches an advisor, every
dollar amount, percentage and plain number in it must match a value the
engine produced (allowing only for the rounding the text itself shows).
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from src.factfind import FactFind
from src.needs import ADULT_SUPPORT_AGE, NeedsResult

# ---------------------------------------------------------------------------
# Template summary (no AI): the baseline an LLM draft has to beat
# ---------------------------------------------------------------------------


def template_summary(result: NeedsResult) -> str:
    name = result.insured_name
    lines = [f"Life insurance needs summary for {name} (draft for advisor review)", ""]
    if result.net_need > 0:
        lines.append(
            f"If {name} died today, we estimate the family would need about "
            f"${result.total_needs:,.0f}. Existing resources cover ${result.total_resources:,.0f}, "
            f"leaving a gap of ${result.net_need:,.0f}. Rounded up, that is "
            f"${result.net_need_rounded:,.0f} of additional life insurance to consider.")
    else:
        lines.append(
            f"If {name} died today, we estimate the family would need about "
            f"${result.total_needs:,.0f}. Existing resources of ${result.total_resources:,.0f} "
            f"already cover this, with about ${result.surplus:,.0f} to spare, so no additional "
            f"life insurance is needed on these assumptions.")
    lines += ["", "What the family would need:"]
    lines += [f"- {i.name}: ${i.amount:,.0f}. {i.how}" for i in result.items if i.category == "need"]
    lines += ["", "What is already in place:"]
    lines += [f"- {i.name}: ${i.amount:,.0f}. {i.how}" for i in result.items if i.category == "resource"]
    group = next((i for i in result.items if i.name == "Group life insurance"), None)
    if group and result.net_need_without_group > result.net_need:
        lines += ["", f"Group coverage ends if {name} changes jobs. Without it, the gap would be "
                      f"${result.net_need_without_group:,.0f}."]
    if result.notes:
        lines += ["", "Notes:"] + [f"- {n}" for n in result.notes]
    lines += ["", "This is an estimate based on the information provided and the assumptions above. "
                  "It is not a recommendation of a specific product."]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Number checker
# ---------------------------------------------------------------------------

_SCALE = {"million": 1e6, "m": 1e6, "k": 1e3, "thousand": 1e3}
_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)(?:\s?(million|thousand|k|m)\b)?", re.I)
_PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s?(?:%|per\s?cent\b)", re.I)
_PLAIN = re.compile(r"(?<![\w$.,])(\d[\d,]*(?:\.\d+)?)(?![\w%])")


@dataclass
class Mention:
    text: str
    value: float
    kind: str          # "money", "percent" or "number"
    tolerance: float   # how far off it may be and still count as a correct rounding


@dataclass
class CheckReport:
    mentions: list[Mention]
    unmatched: list[Mention]

    @property
    def ok(self) -> bool:
        return not self.unmatched


def _decimals(s: str) -> int:
    return len(s.split(".")[1]) if "." in s else 0


def find_numbers(text: str) -> list[Mention]:
    found: list[Mention] = []
    taken: list[tuple[int, int]] = []

    def free(span):
        return all(span[1] <= a or span[0] >= b for a, b in taken)

    for m in _MONEY.finditer(text):
        num, unit = m.group(1).rstrip(",."), (m.group(2) or "").lower()
        scale = _SCALE.get(unit, 1)
        d = _decimals(num)
        if scale > 1:                      # "$1.15 million": rounded to the digits shown
            tol = 0.5 * 10 ** -d * scale
        else:                              # "$427,000" may be a rounding of $427,331
            digits = num.replace(",", "").split(".")[0]
            zeros = len(digits) - len(digits.rstrip("0")) if d == 0 else 0
            tol = max(1.0, min(0.5 * 10 ** zeros, 0.005 * float(num.replace(",", ""))))
        shown = "$" + num + (" " + m.group(2) if m.group(2) else "")
        found.append(Mention(shown, float(num.replace(",", "")) * scale, "money", tol))
        taken.append(m.span())
    for m in _PERCENT.finditer(text):
        if free(m.span()):
            found.append(Mention(m.group(0), float(m.group(1)), "percent", 0.5 * 10 ** -_decimals(m.group(1))))
            taken.append(m.span())
    for m in _PLAIN.finditer(text):
        if free(m.span()):
            num = m.group(1).rstrip(",.")
            found.append(Mention(num, float(num.replace(",", "")), "number", 0.5 * 10 ** -_decimals(num)))
    return found


def _collect(obj, out: set):
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)):
        out.add(float(obj))
    elif isinstance(obj, dict):
        for v in obj.values():
            _collect(v, out)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _collect(v, out)


def allowed_values(result: NeedsResult, ff: FactFind) -> dict[str, set[float]]:
    """Every value a summary may legitimately mention, by kind."""
    money: set[float] = set()
    _collect(result.as_dict(), money)
    _collect([i.amount for i in result.items], money)
    _collect(ff.model_dump(), money)   # client facts (balances, incomes, ages...)
    a = result.assumptions
    pct = {a.investment_return * 100, a.inflation * 100, a.education_inflation * 100,
           ff.goals.income_replacement_ratio * 100}
    numbers = set(money) | {float(result.income_years), float(len(ff.children)),
                            float(a.education_start_age), float(ADULT_SUPPORT_AGE),
                            float(ff.goals.emergency_fund_months)}
    return {"money": money, "percent": pct, "number": numbers}


def check_numbers(text: str, result: NeedsResult, ff: FactFind) -> CheckReport:
    allowed = allowed_values(result, ff)
    mentions = find_numbers(text)
    unmatched = [m for m in mentions
                 if not any(abs(m.value - v) <= m.tolerance for v in allowed[m.kind])]
    return CheckReport(mentions, unmatched)
