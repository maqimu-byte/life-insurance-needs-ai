from pathlib import Path

import pandas as pd

from src.app_helpers import list_examples, rows_to_children, rows_to_debts, sensitivity_table
from src.factfind import Assumptions, FactFind
from src.needs import calculate_needs

ROOT = Path(__file__).resolve().parents[1]


def test_examples_listed_with_readable_labels():
    ex = list_examples(ROOT)
    assert len(ex) == 14
    assert "Daniel, 34 · spouse, 2 children" in ex


def test_table_rows_become_children_and_debts():
    kids = pd.DataFrame({"name": ["Leo", None, ""], "age": [3, None, 1]})
    assert rows_to_children(kids) == [{"name": "Leo", "age": 3}, {"name": "Child 2", "age": 1}]
    debts = pd.DataFrame({"description": ["Car loan", "LOC"], "balance": [18000, 0]})
    assert rows_to_debts(debts) == [{"description": "Car loan", "balance": 18000.0}]


def test_sensitivity_centre_matches_engine():
    ff = FactFind.model_validate_json((ROOT / "examples/households/young_family.json").read_text())
    a = Assumptions()
    t = sensitivity_table(ff, a)
    assert t.loc["inflation 2.0%", "return 4%"] == calculate_needs(ff, a).net_need_rounded
    # a higher return lowers the need
    assert t.loc["inflation 2.0%", "return 6%"] < t.loc["inflation 2.0%", "return 3%"]
