import json
from pathlib import Path

from src.explain import check_numbers, find_numbers, template_summary
from src.factfind import FactFind
from src.llm import draft_explanation, evaluate_extraction, extract_factfind, field_accuracy
from src.needs import calculate_needs

EX = Path(__file__).resolve().parents[1] / "examples" / "households"


def case(name="young_family"):
    ff = FactFind.model_validate_json((EX / f"{name}.json").read_text())
    return ff, calculate_needs(ff)


class FakeLLM:
    """Returns scripted replies in order and records the prompts it saw."""
    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def complete(self, system, prompt):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def test_template_summaries_pass_the_number_check():
    for f in EX.glob("*.json"):
        ff, r = case(f.stem)
        assert check_numbers(template_summary(r), r, ff).ok


def test_checker_catches_wrong_numbers_and_accepts_roundings():
    ff, r = case()
    text = ("The family would need about $1.4 million. With $229,500 in place the gap is "
            "$1,174,207, so consider $1.15 million. That replaces 75% of income for 21 years.")
    bad = {m.text for m in check_numbers(text, r, ff).unmatched}
    assert bad == {"$1,174,207", "75%"}


def test_find_numbers_units():
    vals = {(m.kind, m.value) for m in find_numbers("$1.2 million, $450k, 4%, 21 years")}
    assert vals == {("money", 1.2e6), ("money", 450e3), ("percent", 4.0), ("number", 21.0)}


def test_draft_is_retried_then_flagged():
    ff, r = case()
    wrong = "Consider $1,200,000 of coverage."
    llm = FakeLLM(wrong, wrong)
    d = draft_explanation(r, ff, llm)
    assert d.needs_review and d.attempts == 2 and "$1,200,000" in llm.prompts[1]


def test_draft_fixed_on_retry_passes():
    ff, r = case()
    llm = FakeLLM("Consider $1,200,000.", "Consider about $1.15 million of new coverage.")
    d = draft_explanation(r, ff, llm)
    assert not d.needs_review and d.attempts == 2


def test_extraction_validates_and_retries():
    gold_json = (EX / "single_parent.json").read_text()
    bad = gold_json.replace('"age": 41', '"age": -41')
    llm = FakeLLM("```json\n" + bad + "\n```", gold_json)
    ff = extract_factfind((EX / "single_parent.txt").read_text(), llm)
    assert ff.insured.age == 41 and "failed validation" in llm.prompts[1]


def test_field_accuracy():
    ff, _ = case()
    assert field_accuracy(ff, ff)["accuracy"] == 1.0
    wrong = ff.model_copy(deep=True)
    wrong.mortgage_balance = 250_000
    res = field_accuracy(wrong, ff)
    assert res["correct"] == res["fields"] - 1 and res["wrong"][0][0] == "mortgage_balance"


def test_evaluate_extraction_with_perfect_fake():
    golds = [(EX / f"{p.stem}.json").read_text() for p in sorted(EX.glob("*.txt"))]
    rows = evaluate_extraction(FakeLLM(*golds), EX)
    assert len(rows) == 3 and all(r["accuracy"] == 1.0 for r in rows)


def test_anthropic_client_request_format(monkeypatch):
    import io
    import src.llm as llm
    seen = {}

    def fake_urlopen(req, timeout):
        seen["body"] = json.loads(req.data)
        seen["headers"] = {k.lower(): v for k, v in req.header_items()}
        return io.BytesIO(json.dumps({"content": [{"type": "text", "text": "hello"}]}).encode())

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    out = llm.AnthropicClient(model="m").complete("sys", "hi")
    assert out == "hello"
    assert seen["body"]["system"] == "sys" and seen["body"]["messages"][0]["content"] == "hi"
    assert seen["headers"]["x-api-key"] == "test-key"


def test_checker_accepts_roundings_written_with_zeros_but_not_big_errors():
    # Seen in the real-LLM evaluation: correct roundings that the first checker rejected
    ff, r = case("single_parent")      # total needs $815,066, income replacement $434,082, net $444,566
    ok = "Needs are about $815,000, mostly $434,000 of income replacement; the gap is about $445,000."
    assert check_numbers(ok, r, ff).ok
    bad = "Needs are about $820,000 and the gap is $1,000,000."
    assert {m.text for m in check_numbers(bad, r, ff).unmatched} == {"$820,000", "$1,000,000"}


def test_engine_states_income_and_target_separately():
    ff, r = case()
    how = r.item("Income replacement").how
    assert "Daniel's after-tax income of $78,000" in how and "target of $54,600 a year" in how
    d = r.as_dict()
    assert d["insured_after_tax_income"] == 78000 and d["annual_target_income"] == 54600
    assert d["rounded_up_to_nearest"] == 25000
