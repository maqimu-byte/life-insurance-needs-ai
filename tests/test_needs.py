import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.factfind import Assumptions, FactFind
from src.needs import calculate_needs, education_fund_pv, income_schedule

EX = Path(__file__).resolve().parents[1] / "examples" / "households"


def load(name: str) -> FactFind:
    return FactFind.model_validate_json((EX / f"{name}.json").read_text())


def minimal(**kw) -> FactFind:
    base = {"insured": {"name": "A", "age": 40, "annual_after_tax_income": 100_000},
            "goals": {"final_expenses": 0, "emergency_fund_months": 0},
            "government": {"cpp_death_benefit": 0}}
    for k, v in kw.items():
        base[k] = {**base.get(k, {}), **v} if isinstance(v, dict) else v
    return FactFind.model_validate(base)


def test_all_examples_validate_and_run():
    for f in EX.glob("*.json"):
        r = calculate_needs(FactFind.model_validate_json(f.read_text()))
        assert r.net_need >= 0 and r.net_need_rounded >= r.net_need


def test_income_replacement_matches_annuity_formula():
    """No CPP offsets, payments at the start of each year growing with inflation:
    PV = P * (1 - v^n) / (1 - v), with v = (1+g)/(1+r)."""
    ff = minimal(goals={"income_replacement_ratio": 0.5, "income_years": 10})
    a = Assumptions(investment_return=0.05, inflation=0.02)
    v = 1.02 / 1.05
    expected = 50_000 * (1 - v**10) / (1 - v)
    assert calculate_needs(ff, a).item("Income replacement").amount == pytest.approx(expected)


def test_zero_rates_give_simple_sum():
    ff = minimal(goals={"income_replacement_ratio": 0.6, "income_years": 5})
    r = calculate_needs(ff, Assumptions(investment_return=0, inflation=0))
    assert r.item("Income replacement").amount == pytest.approx(60_000 * 5)


def test_children_benefit_stops_at_18():
    ff = minimal(children=[{"name": "K", "age": 16}], goals={"income_years": 4})
    rows = income_schedule(ff, 4, Assumptions(inflation=0))
    assert [round(r.cpp_offset, 2) for r in rows] == [3693.72, 3693.72, 0.0, 0.0]


def test_education_fund_discounting():
    a = Assumptions(investment_return=0.04, education_inflation=0.03)
    assert education_fund_pv(50_000, 12, a) == pytest.approx(50_000 * (1.03 / 1.04) ** 6)
    assert education_fund_pv(50_000, 19, a) == 50_000   # already at school age


def test_default_income_years_until_youngest_is_22():
    r = calculate_needs(load("young_family"))
    assert r.income_years == 21 and any("22" in n for n in r.notes)


def test_registered_assets_excluded_by_default():
    ff = load("young_family")
    r_off = calculate_needs(ff)
    r_on = calculate_needs(ff, Assumptions(count_registered_assets=True))
    assert r_off.total_resources + ff.assets.rrsp_rrif == pytest.approx(r_on.total_resources)


def test_net_need_rounds_up_and_group_shown_separately():
    r = calculate_needs(load("young_family"))
    assert r.net_need_rounded % 25_000 == 0 and r.net_need_rounded >= r.net_need
    assert r.net_need_without_group == pytest.approx(r.net_need + 190_000)


def test_surplus_when_resources_exceed_needs():
    r = calculate_needs(load("pre_retirement_couple"))
    assert r.net_need == 0 and r.net_need_rounded == 0
    assert r.surplus == pytest.approx(r.total_resources - r.total_needs)


def test_validation_rejects_bad_input():
    with pytest.raises(ValidationError):
        minimal(insured={"name": "A", "age": 40, "annual_after_tax_income": -5})
    with pytest.raises(ValidationError):   # survivor pension without a spouse
        minimal(government={"cpp_survivor_pension_monthly": 500})


def test_notes_explain_rrsp_and_spouse_income():
    notes = " ".join(calculate_needs(load("young_family")).notes)
    assert "roll" in notes and "tax-deferred" in notes
    assert "Mei's own after-tax income ($52,000 a year) is not counted" in notes
    assert "special income level" in notes
    single = " ".join(calculate_needs(load("single_parent")).notes)
    assert "no spouse to roll it" in single and "special income level" not in single
