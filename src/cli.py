"""Run a needs analysis from the command line.

    python -m src.cli examples/households/young_family.json
    python -m src.cli examples/households/young_family.json --return 0.05 --inflation 0.025
"""
import argparse
from pathlib import Path

from src.explain import template_summary
from src.factfind import Assumptions, FactFind
from src.needs import calculate_needs


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("factfind", type=Path, help="fact-find JSON file")
    p.add_argument("--return", dest="ret", type=float, default=0.04, help="after-tax investment return")
    p.add_argument("--inflation", type=float, default=0.02)
    p.add_argument("--count-registered", action="store_true", help="count RRSP/RRIF as a resource")
    args = p.parse_args()
    ff = FactFind.model_validate_json(args.factfind.read_text())
    a = Assumptions(investment_return=args.ret, inflation=args.inflation,
                    count_registered_assets=args.count_registered)
    print(template_summary(calculate_needs(ff, a)))


if __name__ == "__main__":
    main()
