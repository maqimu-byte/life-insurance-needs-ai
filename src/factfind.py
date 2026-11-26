"""Data model for a life insurance fact-find.

Every field is validated with pydantic, so a fact-find coming from a form,
a JSON file or an LLM extraction is checked the same way before any
calculation runs. All example data in this repository is synthetic.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, field_validator, model_validator


class Person(BaseModel):
    name: str = Field(description="First name (synthetic examples only)")
    age: int = Field(ge=0, le=110)
    annual_after_tax_income: float = Field(0, ge=0, description="Take-home income per year, $")


class Child(BaseModel):
    name: str
    age: int = Field(ge=0, le=30)


class Debt(BaseModel):
    description: str = Field(description="e.g. 'Car loan', 'Line of credit'")
    balance: float = Field(ge=0)


class Assets(BaseModel):
    cash_and_savings: float = Field(0, ge=0, description="Chequing, savings, emergency fund")
    non_registered_investments: float = Field(0, ge=0)
    tfsa: float = Field(0, ge=0)
    rrsp_rrif: float = Field(0, ge=0, description="Registered retirement savings")


class ExistingCoverage(BaseModel):
    individual_life: float = Field(0, ge=0, description="Personally owned life insurance on the insured")
    group_life: float = Field(0, ge=0, description="Employer group life insurance on the insured")


class Goals(BaseModel):
    """What the family wants the insurance to do if the insured dies."""
    income_replacement_ratio: float = Field(
        0.70, gt=0, le=1.0,
        description="Share of the insured's after-tax income the family needs replaced")
    income_years: Optional[int] = Field(
        None, ge=1, le=50,
        description="Years of income to replace. If empty: until the youngest child turns 22 (minimum 5)")
    pay_off_mortgage: bool = True
    pay_off_other_debts: bool = True
    final_expenses: float = Field(20_000, ge=0, description="Funeral, legal, probate and estate costs")
    emergency_fund_months: int = Field(6, ge=0, le=24, description="Months of the target income set aside")
    education_per_child: float = Field(0, ge=0, description="Post-secondary fund per child, today's dollars")


class GovernmentBenefits(BaseModel):
    """CPP amounts. Defaults are the 2026 figures from Canada.ca; check them each year."""
    cpp_death_benefit: float = Field(2_500, ge=0, description="One-time basic death benefit (2026)")
    cpp_children_benefit_monthly: float = Field(307.81, ge=0, description="Per eligible child under 18 (2026)")
    cpp_survivor_pension_monthly: float = Field(
        0, ge=0, description="Spouse's estimated survivor pension. Depends on the contributor's record, "
                             "so it must come from the client's Service Canada statement; 0 if unknown")


class FactFind(BaseModel):
    insured: Person
    spouse: Optional[Person] = None
    children: list[Child] = []
    mortgage_balance: float = Field(0, ge=0)
    other_debts: list[Debt] = []
    assets: Assets = Assets()
    existing_coverage: ExistingCoverage = ExistingCoverage()
    goals: Goals = Goals()
    government: GovernmentBenefits = GovernmentBenefits()

    @field_validator("children")
    @classmethod
    def _sort_children(cls, v: list[Child]) -> list[Child]:
        return sorted(v, key=lambda c: c.age)

    @model_validator(mode="after")
    def _survivor_pension_needs_spouse(self) -> "FactFind":
        if self.government.cpp_survivor_pension_monthly > 0 and self.spouse is None:
            raise ValueError("A CPP survivor pension was entered but there is no spouse.")
        return self


class Assumptions(BaseModel):
    """Economic assumptions, kept separate from client facts so they are easy to review."""
    investment_return: float = Field(0.04, ge=0, le=0.15, description="After-tax return on the insurance proceeds")
    inflation: float = Field(0.02, ge=0, le=0.10)
    education_inflation: float = Field(0.03, ge=0, le=0.10)
    education_start_age: int = Field(18, ge=14, le=25)
    count_registered_assets: bool = Field(
        False, description="Count RRSP/RRIF toward the need? Off by default: best practice on death is a "
                            "tax-deferred rollover to the spouse, not a withdrawal")
    rounding: int = Field(25_000, ge=1, description="Round the final need up to a multiple of this")
