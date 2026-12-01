"""Capital needs analysis for life insurance: a transparent, deterministic engine.

How the need is built
---------------------
If the insured died today, how much money would the family need now?

  needs     = immediate needs (final expenses, debts, emergency fund)
            + education funds (each child's fund, discounted to today)
            + income replacement (present value of the yearly income gap)
  resources = liquid assets + existing life insurance + CPP death benefit
  net need  = needs - resources (never below zero)

Every line carries a plain-language explanation of how it was calculated,
so an advisor (or an LLM drafting a letter) can explain it without doing
any arithmetic.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from src.factfind import Assumptions, FactFind

ADULT_SUPPORT_AGE = 22   # default income term: until the youngest child turns 22
MIN_DEFAULT_YEARS = 5


@dataclass
class LineItem:
    category: str          # "need" or "resource"
    name: str
    amount: float
    how: str               # one sentence on how the amount was worked out


@dataclass
class IncomeYear:
    year: int              # 1 = first year after death
    target: float
    cpp_offset: float
    gap: float
    present_value: float


@dataclass
class NeedsResult:
    insured_name: str
    items: list[LineItem]
    income_schedule: list[IncomeYear]
    income_years: int
    annual_target_income: float
    total_needs: float
    total_resources: float
    net_need: float
    net_need_rounded: float
    net_need_without_group: float
    surplus: float
    assumptions: Assumptions
    notes: list[str] = field(default_factory=list)
    insured_income: float = 0.0

    def item(self, name: str) -> LineItem:
        return next(i for i in self.items if i.name == name)

    def as_dict(self) -> dict:
        """Plain dict, e.g. to pass to an LLM or save as JSON."""
        return {
            "insured": self.insured_name,
            "needs": [{"name": i.name, "amount": round(i.amount), "how": i.how}
                      for i in self.items if i.category == "need"],
            "resources": [{"name": i.name, "amount": round(i.amount), "how": i.how}
                          for i in self.items if i.category == "resource"],
            "insured_after_tax_income": round(self.insured_income),
            "income_replacement_ratio_pct": round(self.annual_target_income / self.insured_income * 100)
            if self.insured_income else 0,
            "income_years": self.income_years,
            "annual_target_income": round(self.annual_target_income),
            "total_needs": round(self.total_needs),
            "total_resources": round(self.total_resources),
            "net_need": round(self.net_need),
            "net_need_rounded": round(self.net_need_rounded),
            "rounded_up_to_nearest": self.assumptions.rounding,
            "net_need_without_group_coverage": round(self.net_need_without_group),
            "surplus": round(self.surplus),
            "assumptions": {
                "investment_return_pct": self.assumptions.investment_return * 100,
                "inflation_pct": self.assumptions.inflation * 100,
                "education_inflation_pct": self.assumptions.education_inflation * 100,
                "registered_assets_counted": self.assumptions.count_registered_assets,
            },
            "notes": self.notes,
        }


def default_income_years(ff: FactFind) -> int:
    if ff.children:
        return max(MIN_DEFAULT_YEARS, ADULT_SUPPORT_AGE - ff.children[0].age)
    return MIN_DEFAULT_YEARS


def education_fund_pv(cost_today: float, child_age: int, a: Assumptions) -> float:
    """Money needed today so that, invested at the return, it pays for
    education costs that grow with education inflation until the child
    starts school. Children already at or past the start age get today's cost."""
    years = max(0, a.education_start_age - child_age)
    return cost_today * ((1 + a.education_inflation) / (1 + a.investment_return)) ** years


def income_schedule(ff: FactFind, years: int, a: Assumptions) -> list[IncomeYear]:
    """Year-by-year income gap and its present value.

    Payments are made at the start of each year. The target and the CPP
    benefits both rise with inflation (CPP is indexed to the CPI). The CPP
    children's benefit stops when each child turns 18.
    """
    target0 = ff.goals.income_replacement_ratio * ff.insured.annual_after_tax_income
    g = ff.government
    rows = []
    for t in range(years):
        growth = (1 + a.inflation) ** t
        kids_under_18 = sum(1 for c in ff.children if c.age + t < 18)
        cpp = (g.cpp_survivor_pension_monthly + g.cpp_children_benefit_monthly * kids_under_18) * 12 * growth
        target = target0 * growth
        gap = max(0.0, target - cpp)
        pv = gap / (1 + a.investment_return) ** t
        rows.append(IncomeYear(t + 1, target, cpp, gap, pv))
    return rows


def calculate_needs(ff: FactFind, a: Assumptions | None = None) -> NeedsResult:
    a = a or Assumptions()
    goals = ff.goals
    items: list[LineItem] = []
    notes: list[str] = []

    # --- immediate needs -----------------------------------------------------
    items.append(LineItem("need", "Final expenses", goals.final_expenses,
                          "Funeral, legal and estate costs, as set in the goals."))
    if goals.pay_off_mortgage and ff.mortgage_balance:
        items.append(LineItem("need", "Mortgage payoff", ff.mortgage_balance,
                              "Pays off the full mortgage balance."))
    if goals.pay_off_other_debts and ff.other_debts:
        total = sum(d.balance for d in ff.other_debts)
        names = ", ".join(d.description for d in ff.other_debts)
        items.append(LineItem("need", "Other debts", total, f"Pays off: {names}."))

    years = goals.income_years or default_income_years(ff)
    if goals.income_years is None:
        notes.append(f"Income term not given; used {years} years "
                     + ("(until the youngest child turns 22)." if ff.children else "(minimum default)."))
    target0 = goals.income_replacement_ratio * ff.insured.annual_after_tax_income

    if goals.emergency_fund_months:
        items.append(LineItem("need", "Emergency fund", target0 * goals.emergency_fund_months / 12,
                              f"{goals.emergency_fund_months} months of the target family income."))

    # --- education -----------------------------------------------------------
    if goals.education_per_child and ff.children:
        edu = sum(education_fund_pv(goals.education_per_child, c.age, a) for c in ff.children)
        items.append(LineItem(
            "need", "Education funds", edu,
            f"${goals.education_per_child:,.0f} per child in today's dollars, grown at "
            f"{a.education_inflation:.0%} a year until age {a.education_start_age} and discounted at "
            f"{a.investment_return:.0%}."))

    # --- income replacement --------------------------------------------------
    schedule = income_schedule(ff, years, a)
    if target0:
        offsets = []
        if ff.government.cpp_survivor_pension_monthly:
            offsets.append("the CPP survivor pension")
        if any(c.age < 18 for c in ff.children) and ff.government.cpp_children_benefit_monthly:
            offsets.append("CPP children's benefits until each child turns 18")
        less = f", less {' and '.join(offsets)}" if offsets else ""
        items.append(LineItem(
            "need", "Income replacement", sum(r.present_value for r in schedule),
            f"{goals.income_replacement_ratio:.0%} of {ff.insured.name}'s after-tax income of "
            f"${ff.insured.annual_after_tax_income:,.0f}, which is a target of ${target0:,.0f} a year, for "
            f"{years} years, rising with {a.inflation:.0%} inflation{less}, valued today at a "
            f"{a.investment_return:.0%} return."))

    # --- resources -----------------------------------------------------------
    liquid = ff.assets.cash_and_savings + ff.assets.non_registered_investments + ff.assets.tfsa
    if liquid:
        items.append(LineItem("resource", "Liquid assets", liquid,
                              "Cash, savings, non-registered investments and TFSA."))
    if ff.assets.rrsp_rrif:
        if a.count_registered_assets:
            items.append(LineItem("resource", "RRSP/RRIF", ff.assets.rrsp_rrif,
                                  "Registered savings counted at full value (assumes a tax-free rollover to the spouse)."))
        else:
            if ff.spouse:
                notes.append(
                    f"RRSP/RRIF of ${ff.assets.rrsp_rrif:,.0f} not counted. On death, best practice is to roll "
                    f"registered savings over to the spouse rather than withdraw them; to keep that "
                    f"tax-deferred status, they are not treated as money available to meet the need.")
            else:
                notes.append(
                    f"RRSP/RRIF of ${ff.assets.rrsp_rrif:,.0f} not counted. There is no spouse to roll it "
                    f"over to, so review the tax on death with the client before counting any of it.")
    if ff.existing_coverage.individual_life:
        items.append(LineItem("resource", "Existing individual life insurance",
                              ff.existing_coverage.individual_life, "Personally owned coverage."))
    if ff.existing_coverage.group_life:
        items.append(LineItem("resource", "Group life insurance", ff.existing_coverage.group_life,
                              "Employer coverage; ends if the insured leaves the job."))
    if ff.government.cpp_death_benefit:
        items.append(LineItem("resource", "CPP death benefit", ff.government.cpp_death_benefit,
                              "One-time CPP payment to the estate."))

    if ff.spouse and ff.spouse.annual_after_tax_income:
        notes.append(
            f"{ff.spouse.name}'s own after-tax income (${ff.spouse.annual_after_tax_income:,.0f} a year) is not "
            f"counted as an offset. Review this if {ff.spouse.name} has a special income level, for example "
            f"much higher than {ff.insured.name}'s, irregular, or about to change.")

    total_needs = sum(i.amount for i in items if i.category == "need")
    total_resources = sum(i.amount for i in items if i.category == "resource")
    net = max(0.0, total_needs - total_resources)
    # group coverage ends with the job, so also show the need without it
    net_wo_group = max(0.0, total_needs - (total_resources - ff.existing_coverage.group_life))
    rounded = math.ceil(net / a.rounding) * a.rounding if net > 0 else 0.0

    surplus = max(0.0, total_resources - total_needs)
    return NeedsResult(ff.insured.name, items, schedule, years, target0, total_needs,
                       total_resources, net, rounded, net_wo_group, surplus, a, notes,
                       ff.insured.annual_after_tax_income)
