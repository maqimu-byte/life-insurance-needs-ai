"""Streamlit web app for the life insurance needs engine.

Run locally:  streamlit run app.py

The hosted demo uses only the deterministic engine. The LLM features are not
switched on here, so no API key or client data is ever sent anywhere.
"""
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st
from pydantic import ValidationError

from src.app_helpers import (income_table, items_table, list_examples, rows_to_children, rows_to_debts,
                             sensitivity_table)
from src.explain import template_summary
from src.factfind import Assumptions, FactFind
from src.needs import calculate_needs

ROOT = Path(__file__).resolve().parent
st.set_page_config(page_title="Life insurance needs analysis", page_icon="🛡️", layout="wide")

st.title("Life insurance needs analysis")
st.caption("A capital needs analysis engine built by a licensed advisor (CLU®). Educational demo with "
           "synthetic clients only: not financial advice.")

# ---------------------------------------------------------------------------
# Sidebar: example client and economic assumptions
# ---------------------------------------------------------------------------
examples = list_examples(ROOT)
with st.sidebar:
    st.header("Start from")
    names = list(examples)
    default = next((i for i, n in enumerate(names) if n.startswith("Daniel")), 0)   # a typical young family
    choice = st.selectbox("Synthetic client", names, index=default)
    base = FactFind.model_validate_json(examples[choice].read_text())

    st.header("Assumptions")
    ret = st.slider("After-tax investment return (%)", 0.0, 8.0, 4.0, 0.25) / 100
    infl = st.slider("Inflation (%)", 0.0, 5.0, 2.0, 0.25) / 100
    edu_infl = st.slider("Education inflation (%)", 0.0, 6.0, 3.0, 0.25) / 100
    count_reg = st.checkbox("Count RRSP/RRIF as a resource", value=False,
                            help="Off by default: on death, best practice is a tax-deferred rollover to the "
                                 "spouse, so registered savings aren't treated as money available.")

# ---------------------------------------------------------------------------
# Fact-find inputs (pre-filled from the chosen example; key ties widgets to the example)
# ---------------------------------------------------------------------------
k = choice
money = dict(min_value=0.0, step=1000.0, format="%.0f")
tab_people, tab_money, tab_goals = st.tabs(["Family", "Debts, assets and coverage", "Goals and CPP"])

with tab_people:
    c1, c2 = st.columns(2)
    with c1:
        st.subheader("Insured")
        ins_name = st.text_input("First name", base.insured.name, key=f"{k}-in")
        ins_age = st.number_input("Age", 18, 80, base.insured.age, key=f"{k}-ia")
        ins_inc = st.number_input("After-tax income per year ($)", value=float(base.insured.annual_after_tax_income),
                                  key=f"{k}-ii", **money)
    with c2:
        st.subheader("Spouse")
        has_sp = st.checkbox("Has a spouse or partner", base.spouse is not None, key=f"{k}-hs")
        sp = base.spouse
        if has_sp:
            sp_name = st.text_input("Spouse's first name", sp.name if sp else "", key=f"{k}-sn")
            sp_age = st.number_input("Spouse's age", 18, 90, sp.age if sp else 35, key=f"{k}-sa")
            sp_inc = st.number_input("Spouse's after-tax income ($)",
                                     value=float(sp.annual_after_tax_income) if sp else 0.0, key=f"{k}-si", **money)
    st.subheader("Children")
    kids = st.data_editor(pd.DataFrame([c.model_dump() for c in base.children], columns=["name", "age"]),
                          num_rows="dynamic", key=f"{k}-kids", use_container_width=True)

with tab_money:
    c1, c2, c3 = st.columns(3)
    with c1:
        st.subheader("Debts")
        mortgage = st.number_input("Mortgage balance ($)", value=float(base.mortgage_balance), key=f"{k}-m", **money)
        debts = st.data_editor(pd.DataFrame([d.model_dump() for d in base.other_debts],
                                            columns=["description", "balance"]),
                               num_rows="dynamic", key=f"{k}-debts", use_container_width=True)
    with c2:
        st.subheader("Assets")
        a = base.assets
        cash = st.number_input("Cash and savings ($)", value=float(a.cash_and_savings), key=f"{k}-c", **money)
        nonreg = st.number_input("Non-registered investments ($)", value=float(a.non_registered_investments),
                                 key=f"{k}-nr", **money)
        tfsa = st.number_input("TFSA ($)", value=float(a.tfsa), key=f"{k}-t", **money)
        rrsp = st.number_input("RRSP/RRIF ($)", value=float(a.rrsp_rrif), key=f"{k}-r", **money)
    with c3:
        st.subheader("Existing life insurance")
        indiv = st.number_input("Individual (personally owned) ($)",
                                value=float(base.existing_coverage.individual_life), key=f"{k}-ind", **money)
        group = st.number_input("Group (through work) ($)", value=float(base.existing_coverage.group_life),
                                key=f"{k}-g", **money)

with tab_goals:
    g = base.goals
    c1, c2 = st.columns(2)
    with c1:
        ratio = st.slider("Income to replace (% of after-tax income)", 10, 100,
                          int(round(g.income_replacement_ratio * 100)), 5, key=f"{k}-ratio") / 100
        auto_years = st.checkbox("Income term: until the youngest child turns 22", g.income_years is None,
                                 key=f"{k}-auto")
        years = None if auto_years else st.number_input("Years of income", 1, 50, g.income_years or 10,
                                                        key=f"{k}-yrs")
        pay_mort = st.checkbox("Pay off the mortgage", g.pay_off_mortgage, key=f"{k}-pm")
        pay_debts = st.checkbox("Pay off other debts", g.pay_off_other_debts, key=f"{k}-pd")
    with c2:
        final = st.number_input("Final expenses ($)", value=float(g.final_expenses), key=f"{k}-fe", **money)
        ef = st.number_input("Emergency fund (months of target income)", 0, 24, g.emergency_fund_months,
                             key=f"{k}-ef")
        edu = st.number_input("Education fund per child, today's dollars ($)", value=float(g.education_per_child),
                              key=f"{k}-edu", **money)
        surv = st.number_input("CPP survivor pension, $/month (from the Service Canada statement)",
                               value=float(base.government.cpp_survivor_pension_monthly), key=f"{k}-cpp",
                               min_value=0.0, step=10.0)

# ---------------------------------------------------------------------------
# Build and validate the fact-find, then run the engine
# ---------------------------------------------------------------------------
data = {
    "insured": {"name": ins_name, "age": ins_age, "annual_after_tax_income": ins_inc},
    "spouse": {"name": sp_name, "age": sp_age, "annual_after_tax_income": sp_inc} if has_sp else None,
    "children": rows_to_children(kids),
    "mortgage_balance": mortgage,
    "other_debts": rows_to_debts(debts),
    "assets": {"cash_and_savings": cash, "non_registered_investments": nonreg, "tfsa": tfsa, "rrsp_rrif": rrsp},
    "existing_coverage": {"individual_life": indiv, "group_life": group},
    "goals": {"income_replacement_ratio": ratio, "income_years": years, "pay_off_mortgage": pay_mort,
              "pay_off_other_debts": pay_debts, "final_expenses": final, "emergency_fund_months": ef,
              "education_per_child": edu},
    "government": {"cpp_survivor_pension_monthly": surv},
}
try:
    ff = FactFind.model_validate(data)
    assumptions = Assumptions(investment_return=ret, inflation=infl, education_inflation=edu_infl,
                              count_registered_assets=count_reg)
except ValidationError as err:
    st.error("Please check the inputs:\n\n" + "\n".join(f"- {e['loc']}: {e['msg']}" for e in err.errors()))
    st.stop()

result = calculate_needs(ff, assumptions)

st.divider()
st.header("Result")
m1, m2, m3, m4 = st.columns(4)
m1.metric("Additional coverage to consider", f"${result.net_need_rounded:,.0f}")
m2.metric("Without group coverage", f"${result.net_need_without_group:,.0f}",
          help="Group life ends if the insured leaves the job.")
m3.metric("Total needs", f"${result.total_needs:,.0f}")
m4.metric("Resources in place", f"${result.total_resources:,.0f}")

left, right = st.columns([3, 2])
with left:
    table = items_table(result)
    st.dataframe(table, hide_index=True, use_container_width=True,
                 column_config={"Amount ($)": st.column_config.NumberColumn(format="$%d")})
with right:
    needs = table[table["Type"] == "Need"]
    res = table[table["Type"] == "Resource"]
    fig, ax = plt.subplots(figsize=(5, 3.2))
    bottom = 0
    for _, r in needs.iterrows():
        ax.bar("Needs", r["Amount ($)"], bottom=bottom, label=r["Item"]); bottom += r["Amount ($)"]
    bottom = 0
    for _, r in res.iterrows():
        ax.bar("Resources", r["Amount ($)"], bottom=bottom, label=r["Item"], hatch="//", alpha=0.8)
        bottom += r["Amount ($)"]
    ax.yaxis.set_major_formatter(lambda v, _: f"${v / 1e6:.1f}M")
    ax.legend(fontsize=7, bbox_to_anchor=(1.02, 1), loc="upper left")
    ax.spines[["top", "right"]].set_visible(False)
    st.pyplot(fig, use_container_width=True)

if result.notes:
    for n in result.notes:
        st.info(n)

with st.expander("Income replacement, year by year"):
    st.dataframe(income_table(result), hide_index=True, use_container_width=True)

with st.expander("How sensitive is the answer to the assumptions?"):
    st.caption("Rounded additional coverage for different after-tax returns and inflation rates.")
    st.dataframe(sensitivity_table(ff, assumptions).map(lambda v: f"${v:,.0f}"), use_container_width=True)

summary = template_summary(result)
with st.expander("Plain-language summary (draft for advisor review)", expanded=True):
    st.text(summary)
c1, c2 = st.columns(2)
c1.download_button("Download fact-find (JSON)", ff.model_dump_json(indent=2), file_name="factfind.json")
c2.download_button("Download summary (text)", summary, file_name="needs_summary.txt")

st.caption("Simplified taxes; life insurance needs only. The full project, including the LLM extraction and "
           "explanation layer and its evaluation, is on [GitHub](https://github.com/maqimu-byte/life-insurance-needs-ai).")
