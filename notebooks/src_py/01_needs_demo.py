# %% [markdown]
# # 01 · Needs analysis engine: three synthetic households
#
# This notebook runs the calculation engine (`src/needs.py`) on three **synthetic** households, shows how sensitive the answer is to the assumptions, and demonstrates the number checker that will guard the AI-written explanations.
#
# **Method: capital needs analysis.** If the insured died today:
#
# | | |
# |---|---|
# | **Needs** | final expenses + debts paid off + emergency fund + education funds + present value of the yearly income the family loses |
# | **Resources** | cash, non-registered investments, TFSA, existing life insurance, CPP death benefit (RRSP/RRIF excluded by default) |
# | **Net need** | needs − resources, rounded up to the nearest $25,000 |
#
# Income replacement is a growing annuity: the target income rises with inflation, CPP survivor and children's benefits are subtracted while they are paid, and each year's gap is discounted at the after-tax investment return.

# %%
import sys
sys.path.insert(0, "..")

import json
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt

from src.factfind import Assumptions, FactFind
from src.needs import calculate_needs
from src.explain import check_numbers, template_summary

plt.rcParams.update({
    "figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.8,
    "axes.edgecolor": "#999999", "axes.labelcolor": "#333333",
    "xtick.color": "#666666", "ytick.color": "#666666",
})
FIG_DIR = Path("../reports/figures"); FIG_DIR.mkdir(parents=True, exist_ok=True)
EX = Path("../examples/households")

households = {p.stem: FactFind.model_validate_json(p.read_text()) for p in sorted(EX.glob("*.json"))}
results = {k: calculate_needs(ff) for k, ff in households.items()}

# %% [markdown]
# ## 1. The three households

# %%
rows = []
for k, ff in households.items():
    rows.append({"household": k, "insured": f"{ff.insured.name}, {ff.insured.age}",
                 "after-tax income": ff.insured.annual_after_tax_income,
                 "spouse": f"{ff.spouse.name}, {ff.spouse.age}" if ff.spouse else "none",
                 "children (ages)": ", ".join(str(c.age) for c in ff.children) or "none",
                 "mortgage": ff.mortgage_balance,
                 "existing life cover": ff.existing_coverage.individual_life + ff.existing_coverage.group_life})
pd.DataFrame(rows).set_index("household")

# %% [markdown]
# ## 2. Results

# %%
summary = pd.DataFrame({
    k: {"total needs": r.total_needs, "total resources": r.total_resources, "net need": r.net_need,
        "net need, rounded": r.net_need_rounded, "net need without group cover": r.net_need_without_group,
        "surplus": r.surplus, "income years": r.income_years}
    for k, r in results.items()}).T
summary.round(0)

# %%
breakdown = pd.DataFrame({k: {(i.category, i.name): i.amount for i in r.items} for k, r in results.items()}).fillna(0)
names = [("need", n) for n in ["Final expenses", "Mortgage payoff", "Other debts", "Emergency fund",
                                "Education funds", "Income replacement"]]
breakdown = breakdown.reindex(names + [ix for ix in breakdown.index if ix[0] == "resource"]).fillna(0)
breakdown.round(0)

# %% [markdown]
# * **Young family (Daniel, 34):** a need of about **$1.15 million**, mostly the mortgage ($520,000) and 21 years of income ($722,863). His $190,000 group coverage helps, but if he changed jobs the gap would rise to about $1.34 million.
# * **Single parent (Sarah, 41):** she already has $250,000 of personal coverage, but still has a gap of about **$450,000**. With no spouse, there is no survivor pension; only the CPP children's benefit (until Noah turns 18) offsets the income need.
# * **Pre-retirement couple (Robert, 58):** existing savings and insurance already cover the need with about **$187,000 to spare**, so no new coverage is needed. That is a useful reminder that a needs analysis can legitimately conclude "no".

# %%
need_order = ["Final expenses", "Mortgage payoff", "Other debts", "Emergency fund", "Education funds", "Income replacement"]
need_colors = ["#9ca3af", "#257de0", "#7cb4f0", "#00a080", "#8b5cf6", "#f47230"]
fig, ax = plt.subplots(figsize=(9, 4))
labels = {"young_family": "Young family\n(Daniel, 34)", "single_parent": "Single parent\n(Sarah, 41)",
          "pre_retirement_couple": "Pre-retirement\n(Robert, 58)"}
order = ["young_family", "single_parent", "pre_retirement_couple"]
y = np.arange(len(order))[::-1]
for yi, k in zip(y, order):
    left = 0
    for name, c in zip(need_order, need_colors):
        v = breakdown.loc[("need", name), k]
        if v:
            ax.barh(yi + 0.18, v, left=left, height=0.32, color=c, edgecolor="white", linewidth=1)
            left += v
    res = results[k].total_resources
    ax.barh(yi - 0.18, res, height=0.32, color="#4b5563", edgecolor="white", linewidth=1)
    r = results[k]
    msg = f"gap ${r.net_need/1e3:,.0f}k" if r.net_need else f"surplus ${r.surplus/1e3:,.0f}k"
    ax.text(max(left, res) + 15_000, yi, msg, va="center", fontsize=9, color="#333333")
ax.set_yticks(y, [labels[k] for k in order])
ax.xaxis.set_major_formatter(lambda v, _: f"${v/1e6:.1f}M")
handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in need_colors] + [plt.Rectangle((0, 0), 1, 1, color="#4b5563")]
ax.legend(handles, need_order + ["Resources (lower bar)"], frameon=False, fontsize=8,
          loc="upper left", bbox_to_anchor=(1.01, 1))
ax.set_xlim(0, 1_650_000)
ax.set_title("Needs (upper bar) vs. resources already in place (lower bar)", loc="left", fontsize=10)
ax.grid(axis="y", visible=False)
fig.savefig(FIG_DIR / "needs_vs_resources.png", bbox_inches="tight", dpi=150)

# %% [markdown]
# ## 3. How much do the assumptions matter?
#
# The client's facts are fixed, but the economic assumptions are judgement calls. Here is the young family's net need under different after-tax returns and inflation rates.

# %%
ff = households["young_family"]
grid = pd.DataFrame(
    {f"inflation {inf:.1%}": {f"return {ret:.0%}": calculate_needs(ff, Assumptions(investment_return=ret, inflation=inf)).net_need
                             for ret in [0.03, 0.04, 0.05, 0.06]}
     for inf in [0.015, 0.02, 0.025]})
grid.round(-3)

# %%
base = results["young_family"].net_need
print(f"Base case (4% return, 2% inflation): ${base:,.0f}")
print(f"Range across the grid: ${grid.min().min():,.0f} to ${grid.max().max():,.0f} "
      f"({grid.min().min()/base-1:+.0%} to {grid.max().max()/base-1:+.0%})")

# %% [markdown]
# * Across reasonable assumptions, the young family's need ranges from about **$987,000 to $1.27 million**, from 14% below to 11% above the base case.
# * The return assumption matters most: each 1-point change moves the need by roughly 6–7%, because the income replacement runs for 21 years.
# * So an advisor should treat the rounded figure as a reasonable midpoint, not a precise answer, and be able to show the client why it moves.

# %% [markdown]
# ## 4. A plain-language summary (template, no AI)
#
# This is the baseline the LLM draft will have to beat: correct, but stiff.

# %%
print(template_summary(results["single_parent"]))

# %% [markdown]
# ## 5. The number checker
#
# An LLM can write a fluent paragraph with a wrong number in it. Before any draft reaches an advisor, `check_numbers` pulls out every dollar amount, percentage and number and checks it against what the engine produced. Roundings the text itself shows are allowed ("about $1.15 million"); anything else is flagged.
#
# Below is a made-up draft with two planted mistakes: transposed digits in the gap, and the wrong replacement percentage.

# %%
ff, r = households["young_family"], results["young_family"]
draft = ("If Daniel died, his family would need about $1.4 million. With $229,500 already in place, "
         "the gap is $1,174,207, so we suggest looking at about $1.15 million of new coverage. "
         "This would replace 75% of his take-home pay for 21 years and pay off the $520,000 mortgage.")
report = check_numbers(draft, r, ff)
pd.DataFrame([{"in text": m.text, "kind": m.kind, "matches engine": m not in report.unmatched}
              for m in report.mentions])

# %% [markdown]
# The checker accepts the honest roundings ($1.4 million, $1.15 million) and catches both planted errors ($1,174,207 should be $1,147,207; 75% should be 70%). In the LLM workflow (`src/llm.py`) a failed check sends the draft back to the model once with the bad numbers listed; if it still fails, the draft is returned **flagged for review**, never passed on silently.

# %% [markdown]
# ## 6. Running the LLM steps
#
# The LLM features need an API key (`ANTHROPIC_API_KEY`). The code is unit-tested with a scripted fake model; results from a real model will be added here once evaluated.

# %%
import os
if os.environ.get("ANTHROPIC_API_KEY"):
    from src.llm import AnthropicClient, draft_explanation, evaluate_extraction
    client = AnthropicClient()
    print(pd.DataFrame(evaluate_extraction(client, EX))[["example", "fields", "correct", "accuracy"]])
    d = draft_explanation(r, ff, client)
    print("\nNumber check passed" if not d.needs_review else "\nFLAGGED for review", "\n\n", d.text)
else:
    print("ANTHROPIC_API_KEY not set: skipping the live LLM demo.")

# %% [markdown]
# ## Limitations
# * **Simplified tax treatment.** Income is after tax and insurance proceeds are tax-free, but investment income on the proceeds is only reflected through an after-tax return, and CPP benefits (which are taxable) are subtracted at their gross amount.
# * **The surviving spouse's own income is not used as an offset.** The target replaces part of the insured's income. The engine adds a note asking the advisor to review this when the spouse has a special income level (for example much higher than the insured's, irregular, or about to change).
# * **CPP survivor pension must come from the client's Service Canada statement.** It depends on the contributor's record, so the engine never estimates it.
# * **RRSP/RRIF excluded by default.** On death, best practice is to roll registered savings over to the spouse rather than withdraw them. To keep that tax-deferred status, they are not treated as money available to meet the need. (`count_registered_assets=True` overrides this.)
# * **Life insurance only.** Disability and critical illness needs are different questions and would each need their own analysis.
# * **Educational project, not financial advice.** Every output is a draft for a licensed advisor to review.
