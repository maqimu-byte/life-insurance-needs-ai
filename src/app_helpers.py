"""Pure functions used by the Streamlit app (kept here so they can be unit-tested
without Streamlit installed)."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from src.factfind import Assumptions, FactFind
from src.needs import NeedsResult, calculate_needs

EXAMPLE_FOLDERS = ("examples/households", "examples/eval")


def list_examples(root: Path) -> dict[str, Path]:
    """Display name -> JSON path for every synthetic client."""
    out = {}
    for folder in EXAMPLE_FOLDERS:
        for p in sorted((root / folder).glob("*.json")):
            ff = FactFind.model_validate_json(p.read_text())
            family = ["spouse"] if ff.spouse else []
            if ff.children:
                family.append(f"{len(ff.children)} child{'ren' if len(ff.children) > 1 else ''}")
            out[f"{ff.insured.name}, {ff.insured.age} · " + (", ".join(family) or "single")] = p
    return out


def rows_to_children(df: pd.DataFrame) -> list[dict]:
    df = df.dropna(how="all")
    return [{"name": str(r["name"]).strip() or f"Child {i + 1}", "age": int(r["age"])}
            for i, (_, r) in enumerate(df.iterrows()) if pd.notna(r.get("age"))]


def rows_to_debts(df: pd.DataFrame) -> list[dict]:
    df = df.dropna(how="all")
    return [{"description": str(r["description"]).strip() or "Debt", "balance": float(r["balance"])}
            for _, r in df.iterrows() if pd.notna(r.get("balance")) and float(r["balance"]) > 0]


def items_table(result: NeedsResult) -> pd.DataFrame:
    return pd.DataFrame([{"Type": i.category.title(), "Item": i.name, "Amount ($)": round(i.amount),
                          "How it was worked out": i.how} for i in result.items])


def income_table(result: NeedsResult) -> pd.DataFrame:
    return pd.DataFrame([{"Year": r.year, "Target income": round(r.target), "CPP offset": round(r.cpp_offset),
                          "Gap": round(r.gap), "Value today": round(r.present_value)}
                         for r in result.income_schedule])


def sensitivity_table(ff: FactFind, a: Assumptions,
                      returns=(0.03, 0.04, 0.05, 0.06), inflations=(0.015, 0.02, 0.025)) -> pd.DataFrame:
    """Rounded net need for a grid of return and inflation assumptions."""
    rows = {}
    for i in inflations:
        rows[f"inflation {i:.1%}"] = {
            f"return {r:.0%}": calculate_needs(ff, a.model_copy(update={"investment_return": r, "inflation": i}))
            .net_need_rounded for r in returns}
    return pd.DataFrame(rows).T
