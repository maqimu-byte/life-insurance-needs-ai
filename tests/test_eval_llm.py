"""Tests for the evaluation harness, using scripted fake models (no API key needed)."""
import json
from pathlib import Path

from src.eval_llm import FOLDERS, evaluate_model, labelled_examples, score_extraction, summarise
from src.explain import template_summary
from src.factfind import FactFind
from src.llm import EXPLAIN_SYSTEM
from src.needs import calculate_needs

ROOT = Path(__file__).resolve().parents[1]
FOLDERS_ABS = [str(ROOT / f) for f in FOLDERS]


def gold(name):
    for folder in FOLDERS_ABS:
        p = Path(folder) / f"{name}.json"
        if p.exists():
            return FactFind.model_validate_json(p.read_text())
    raise FileNotFoundError(name)


class OracleLLM:
    """Answers extraction with the hand-labelled fact-find and explanation with the template.
    `mutate` lets a test damage the extraction to check the scoring."""

    def __init__(self, mutate=None):
        self.by_notes = {notes.strip(): ff for _, notes, ff in labelled_examples(FOLDERS_ABS)}
        self.mutate = mutate

    def complete(self, system, prompt):
        if system == EXPLAIN_SYSTEM:
            data = json.loads(prompt.split("Needs analysis data:\n", 1)[1].split("\n\nYour draft", 1)[0])
            ff = next(f for f in self.by_notes.values() if f.insured.name == data["insured"])
            return template_summary(calculate_needs(ff))
        notes = prompt.split("<<<\n", 1)[1].split("\n>>>", 1)[0].strip()
        d = self.by_notes[notes].model_dump()
        if self.mutate:
            self.mutate(d)
        return json.dumps(d)


def test_every_eval_client_is_valid_and_unique():
    examples = list(labelled_examples(FOLDERS_ABS))
    assert len(examples) == 14
    assert len({ff.insured.name for _, _, ff in examples}) == 14


def test_perfect_model_scores_perfectly():
    results = evaluate_model(OracleLLM(), FOLDERS_ABS)
    s = summarise(results)
    assert s["stated-fact accuracy"] == 1.0
    assert s["invented values (total)"] == 0
    assert s["same coverage amount"] == "14/14"
    assert s["drafts flagged for advisor"] == "0/14"


def test_debt_wording_and_twin_order_do_not_count_as_errors():
    g = gold("e07_kevin_shorthand")
    d = g.model_dump()
    d["other_debts"] = [{"description": "car", "balance": 19000}, {"description": "LOC", "balance": 7500}]
    assert score_extraction(FactFind.model_validate(d), g)["stated_accuracy"] == 1.0
    g = gold("e01_priya_twins")
    d = g.model_dump()
    d["children"] = list(reversed(d["children"]))
    assert score_extraction(FactFind.model_validate(d), g)["stated_accuracy"] == 1.0


def test_counting_the_spouses_policy_is_caught():
    g = gold("e01_priya_twins")
    d = g.model_dump()
    d["existing_coverage"]["individual_life"] = 500000   # Arjun's own policy: a classic mistake
    s = score_extraction(FactFind.model_validate(d), g)
    assert s["invented_values"] == 1
    assert not s["need_matches"]


def test_wrong_stated_fact_is_caught():
    g = gold("e05_tom_weekly_pay")
    d = g.model_dump()
    d["insured"]["annual_after_tax_income"] = 1250       # weekly pay not annualised
    s = score_extraction(FactFind.model_validate(d), g)
    assert s["stated_correct"] == s["stated_fields"] - 1
    assert s["wrong"][0][0] == "insured.annual_after_tax_income"


def test_income_term_written_out_counts_as_the_default():
    g = gold("e01_priya_twins")              # twins aged 0, "until the twins are 22"
    d = g.model_dump()
    d["goals"]["income_years"] = 22
    s = score_extraction(FactFind.model_validate(d), g)
    assert s["stated_accuracy"] == 1.0 and s["invented_values"] == 0
    d["goals"]["income_years"] = 20          # a different term is still an error
    assert score_extraction(FactFind.model_validate(d), g)["stated_accuracy"] < 1.0
