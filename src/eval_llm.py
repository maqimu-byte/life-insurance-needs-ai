"""Evaluate a real LLM on the two AI tasks and write a report.

    export ANTHROPIC_API_KEY=...          # never commit this
    python -m src.eval_llm --models claude-haiku-5-5 claude-sonnet-5-5

For every model it measures:

Extraction (meeting notes -> fact-find), on every client in examples/households
and examples/eval that has a hand-labelled .json:
  * stated-fact accuracy: fields where the notes give a real value
  * invented values: fields that should stay at the default but were filled in
  * the business test: does the extracted fact-find give the same rounded
    coverage amount as the hand-labelled one?

Explanation (engine result -> plain-language draft), on the hand-labelled
fact-finds, so extraction errors don't leak in:
  * how often every number in the draft matched the engine on the first try,
    after the one allowed retry, or never (flagged for the advisor)

Results go to reports/llm_eval/: one JSON file per model with every reply,
plus summary.md.
"""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from pydantic import ValidationError

from src.explain import check_numbers
from src.factfind import FactFind
from src.llm import AnthropicClient, _flatten, draft_explanation, extract_factfind
from src.needs import calculate_needs, default_income_years

FOLDERS = ("examples/households", "examples/eval")


# ---------------------------------------------------------------------------
# Scoring
# ---------------------------------------------------------------------------

def _normalise(ff: FactFind) -> dict:
    """Dump a fact-find in an order-independent form.

    Children are sorted by (age, name) so twins can come back in any order.
    Debts are sorted by balance and their free-text descriptions dropped:
    'LOC' and 'Line of credit' are the same debt, and only the balance
    reaches the calculation.
    """
    d = ff.model_dump()
    # "until the youngest is 22" may come back blank or as the number of years; both mean the same
    d["goals"]["income_years"] = ff.goals.income_years or default_income_years(ff)
    d["children"] = sorted(d["children"], key=lambda c: (c["age"], c["name"].lower()))
    d["other_debts"] = sorted(debt["balance"] for debt in d["other_debts"])
    return d


def _same(p, g, rel_tol=0.005) -> bool:
    if isinstance(g, (int, float)) and not isinstance(g, bool) and isinstance(p, (int, float)) \
            and not isinstance(p, bool):
        return abs(p - g) <= rel_tol * max(abs(g), 1)
    if isinstance(g, str) and isinstance(p, str):
        return p.strip().lower() == g.strip().lower()
    return p == g


def score_extraction(pred: FactFind, gold: FactFind) -> dict:
    """Compare an extracted fact-find with the hand-labelled one."""
    g = dict(_flatten(_normalise(gold)))
    p = dict(_flatten(_normalise(pred)))
    # what the fact-find would look like if the notes said nothing beyond the insured
    blank = dict(_flatten(_normalise(FactFind(insured=gold.insured))))

    stated = [k for k in g if k.startswith("insured.") or k not in blank or not _same(g[k], blank[k])]
    defaults = [k for k in g if k not in stated]
    wrong = [(k, g[k], p.get(k)) for k in stated if not _same(p.get(k), g[k])]
    invented = [(k, g[k], p[k]) for k in defaults if k in p and not _same(p[k], g[k])]
    invented += [(k, None, p[k]) for k in p if k not in g]          # extra children or debts

    need_gold = calculate_needs(gold).net_need_rounded
    need_pred = calculate_needs(pred).net_need_rounded
    return {
        "stated_fields": len(stated),
        "stated_correct": len(stated) - len(wrong),
        "stated_accuracy": (len(stated) - len(wrong)) / len(stated),
        "invented_values": len(invented),
        "need_gold": need_gold,
        "need_extracted": need_pred,
        "need_matches": need_pred == need_gold,
        "wrong": wrong,
        "invented": invented,
    }


def income_wording(text: str, result) -> str:
    """How a draft describes the income target (a heuristic used only for reporting).

    'misstated' : the target is presented as the insured's income
                  ("60% of Robert's after-tax income of $57,000", when $57,000 is the 60%)
    'ambiguous' : "70% of after-tax income ($54,600 a year)"
    'clear'     : income and target kept apart, or the target not mentioned
    The number checker cannot catch this: $57,000 is a real number from the engine,
    just attached to the wrong thing.
    """
    t = re.escape(f"{result.annual_target_income:,.0f}")
    if re.search(rf"income of \${t}|(?:'s|\bher|\bhis|\byour) \${t}[^.]{{0,40}}income", text):
        return "misstated"
    if re.search(rf"income,? \(\${t}", text):
        return "ambiguous"
    return "clear"


# ---------------------------------------------------------------------------
# Running a model
# ---------------------------------------------------------------------------

class CountingClient:
    """Wraps a client to count calls and keep every reply."""

    def __init__(self, client):
        self.client, self.calls, self.replies, self.seconds = client, 0, [], 0.0

    def complete(self, system: str, prompt: str) -> str:
        t0 = time.perf_counter()
        reply = self.client.complete(system, prompt)
        self.seconds += time.perf_counter() - t0
        self.calls += 1
        self.replies.append(reply)
        return reply


def labelled_examples(folders=FOLDERS):
    for folder in folders:
        for txt in sorted(Path(folder).glob("*.txt")):
            gold = txt.with_suffix(".json")
            if gold.exists():
                yield txt.stem, txt.read_text(), FactFind.model_validate_json(gold.read_text())


def evaluate_model(client, folders=FOLDERS) -> dict:
    extraction, explanation = [], []
    for name, notes, gold in labelled_examples(folders):
        c = CountingClient(client)
        try:
            pred = extract_factfind(notes, c)
            row = {"example": name, "valid_json": True, **score_extraction(pred, gold),
                   "extracted": pred.model_dump()}
        except (ValidationError, ValueError) as err:
            row = {"example": name, "valid_json": False, "error": str(err)[:500]}
        row.update(calls=c.calls, seconds=round(c.seconds, 1), replies=c.replies)
        extraction.append(row)

        c = CountingClient(client)
        draft = draft_explanation(calculate_needs(gold), gold, c)
        explanation.append({"example": name, "attempts": draft.attempts, "passed": draft.check.ok,
                            "income_wording": income_wording(draft.text, calculate_needs(gold)),
                            "unmatched": [m.text for m in draft.check.unmatched],
                            "seconds": round(c.seconds, 1), "draft": draft.text, "replies": c.replies})
    return {"extraction": extraction, "explanation": explanation}


def summarise(results: dict) -> dict:
    ex, dr = results["extraction"], results["explanation"]
    ok = [r for r in ex if r["valid_json"]]
    n = len(ex)
    return {
        "clients": n,
        "valid fact-find": f"{len(ok)}/{n}",
        "stated-fact accuracy": (sum(r["stated_correct"] for r in ok) / max(1, sum(r["stated_fields"] for r in ok))),
        "clients with every fact right": f"{sum(r['stated_correct'] == r['stated_fields'] for r in ok)}/{n}",
        "invented values (total)": sum(r["invented_values"] for r in ok),
        "same coverage amount": f"{sum(r['need_matches'] for r in ok)}/{n}",
        "needed the retry (extraction)": sum(r["calls"] > 1 for r in ex),
        "drafts passing number check, 1st try": f"{sum(d['passed'] and d['attempts'] == 1 for d in dr)}/{len(dr)}",
        "drafts passing after retry": f"{sum(d['passed'] and d['attempts'] > 1 for d in dr)}/{len(dr)}",
        "drafts flagged for advisor": f"{sum(not d['passed'] for d in dr)}/{len(dr)}",
        "income target misstated as income": f"{sum(d.get('income_wording') == 'misstated' for d in dr)}/{len(dr)}",
        "income target worded ambiguously": f"{sum(d.get('income_wording') == 'ambiguous' for d in dr)}/{len(dr)}",
    }


def write_summary(summaries: dict, all_results: dict, path: Path) -> None:
    models = list(summaries)
    lines = ["# LLM evaluation results", "",
             f"Run on {time.strftime('%Y-%m-%d')}. Synthetic clients only. Default sampling (these models no longer accept a temperature setting), one retry allowed.", "",
             "| Measure | " + " | ".join(models) + " |", "|---|" + "---|" * len(models)]
    for key in summaries[models[0]]:
        vals = []
        for m in models:
            v = summaries[m][key]
            vals.append(f"{v:.1%}" if isinstance(v, float) else str(v))
        lines.append(f"| {key} | " + " | ".join(vals) + " |")
    lines += ["", "## Every extraction error", ""]
    for m in models:
        lines.append(f"### {m}")
        found = False
        for r in all_results[m]["extraction"]:
            if not r["valid_json"]:
                lines.append(f"- `{r['example']}`: no valid fact-find ({r['error'][:120]})"); found = True
                continue
            for k, g, p in r["wrong"]:
                lines.append(f"- `{r['example']}`: `{k}` should be {g!r}, got {p!r}"); found = True
            for k, g, p in r["invented"]:
                lines.append(f"- `{r['example']}`: `{k}` invented as {p!r} (should be {g!r})"); found = True
            if not r["need_matches"]:
                lines.append(f"  - coverage amount: ${r['need_extracted']:,.0f} instead of ${r['need_gold']:,.0f}")
        if not found:
            lines.append("- none")
        flagged = [d for d in all_results[m]["explanation"] if not d["passed"] or d["attempts"] > 1]
        for d in flagged:
            state = "flagged" if not d["passed"] else "fixed on retry"
            lines.append(f"- draft `{d['example']}` ({state}): unmatched {d['unmatched'] or 'none after retry'}")
        lines.append("")
    path.write_text("\n".join(lines) + "\n")


def rescore(results: dict, folders=FOLDERS) -> dict:
    """Re-apply the current scoring and number checker to saved replies (no API calls)."""
    gold = {name: ff for name, _, ff in labelled_examples(folders)}
    for r in results["extraction"]:
        if r.get("valid_json"):
            pred = FactFind.model_validate(r["extracted"])
            r.update(score_extraction(pred, gold[r["example"]]))
    for d in results["explanation"]:
        ff = gold[d["example"]]
        res = calculate_needs(ff)
        first = check_numbers(d["replies"][0], res, ff)
        final = check_numbers(d["draft"], res, ff)
        d["passed"] = final.ok
        d["attempts"] = 1 if first.ok else d["attempts"]
        d["unmatched"] = [m.text for m in final.unmatched]
        d["income_wording"] = income_wording(d["draft"], res)
    return results


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--models", nargs="+", default=["claude-sonnet-5-5"])
    p.add_argument("--out", type=Path, default=Path("reports/llm_eval"))
    p.add_argument("--rescore", action="store_true",
                   help="re-score saved results in --out with the current checker, without calling the API")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    summaries, all_results = {}, {}
    if args.rescore:
        for model in args.models:
            results = rescore(json.loads((args.out / f"{model}.json").read_text()))
            all_results[model], summaries[model] = results, summarise(results)
        write_summary(summaries, all_results, args.out / "summary_rescored.md")
        print(f"Report written to {args.out / 'summary_rescored.md'}")
        return
    for model in args.models:
        print(f"Evaluating {model} ...", flush=True)
        results = evaluate_model(AnthropicClient(model=model))
        all_results[model], summaries[model] = results, summarise(results)
        (args.out / f"{model}.json").write_text(json.dumps(results, indent=1, default=str))
        print(json.dumps(summaries[model], indent=1, default=str))
    write_summary(summaries, all_results, args.out / "summary.md")
    print(f"Report written to {args.out / 'summary.md'}")


if __name__ == "__main__":
    main()
