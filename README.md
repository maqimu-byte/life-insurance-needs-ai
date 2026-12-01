# Life Insurance Needs Analysis + AI Explanations

> 🚧 **Nearly done.** The calculation engine, number checker, LLM layer, a 14-client evaluation set and a Streamlit web app are built. Last step: running the evaluation on real LLMs and writing up the results. See the [plan](#plan).

## The problem

Before recommending life insurance, an advisor completes a **fact-find** (income, debts, dependants, assets, existing coverage) and a **needs analysis** that estimates how much coverage the family would need. The advisor then explains the recommendation to the client in plain language (a "reasons why" letter). This is careful, repetitive work, and errors or unclear explanations hurt clients.

I've done this work for about 7 years as a licensed advisor (CLU®). This project turns that domain knowledge into software:

1. **A transparent calculation engine:** deterministic, tested Python that computes the coverage need with a standard capital needs analysis, with every assumption explicit.
2. **An AI layer on top:** an LLM that (a) turns free-text meeting notes into a structured fact-find and (b) drafts a plain-language explanation of the result. **The LLM never does the arithmetic.** It reads the engine's output, and every number in its draft is checked back against the engine.

## Design principles

- **Calculations are code, not prompts.** The numbers come from tested functions; the model only handles language.
- **Trust, but verify every number.** A checker pulls every dollar amount, percentage and number out of a draft and matches it to the engine. A draft that fails is sent back once, then **flagged**, never passed on silently.
- **Human in the loop.** Output is a draft for a licensed advisor to review, never advice sent straight to a client.
- **No real client data.** Only synthetic example clients.

## Results so far

Three synthetic households ([notebook](notebooks/01_needs_demo.ipynb)):

| Household | Needs | Resources in place | Net need (rounded) | Without group cover |
|---|---|---|---|---|
| Young family: Daniel 34, spouse, kids 1 and 3 | $1,376,707 | $229,500 | **$1,150,000** | $1,337,207 |
| Single parent: Sarah 41, child 12 | $815,066 | $370,500 | **$450,000** | $504,566 |
| Pre-retirement couple: Robert 58 | $450,440 | $637,500 | **$0** (surplus $187,060) | $0 |

![Needs vs resources](reports/figures/needs_vs_resources.png)

* **Assumptions move the answer.** For the young family, varying the after-tax return (3–6%) and inflation (1.5–2.5%) moves the need from about $987,000 to $1.27 million. Each 1-point change in the return shifts it by about 6–7%.
* **The checker catches the mistakes an LLM is likely to make.** In a test draft it accepted fair roundings ("about $1.15 million") and flagged transposed digits ($1,174,207 vs. $1,147,207) and a wrong percentage (75% vs. 70%).

## How the need is calculated

| | |
|---|---|
| **Immediate needs** | final expenses, mortgage and other debts paid off, an emergency fund (months of target income) |
| **Education** | a fund per child in today's dollars, grown at education inflation to age 18 and discounted to today |
| **Income replacement** | a share of the insured's after-tax income for a set number of years (default: until the youngest child turns 22), rising with inflation, less the CPP survivor pension and CPP children's benefits (until 18), discounted at the after-tax return |
| **Resources** | cash, non-registered, TFSA, existing individual and group life, CPP death benefit. **RRSP/RRIF are excluded by default:** on death, best practice is to roll registered savings over to the spouse rather than withdraw them, so to keep that tax-deferred status they aren't treated as available money |
| **Net need** | needs − resources, rounded up to the nearest $25,000; also shown without group coverage, which ends with the job |

CPP figures are the 2026 amounts from Canada.ca (death benefit $2,500 basic; children's benefit $307.81/month). The survivor pension depends on the contributor's record, so it is taken from the client's Service Canada statement, never estimated.

## Plan

- [x] Data model for a fact-find (`pydantic`): household, income, debts, assets, existing coverage, goals, CPP benefits
- [x] Needs engine with unit tests (annuity formula, CPP children's benefit ending at 18, education discounting, rounding, surplus)
- [x] Notebook demo on 3 synthetic households, including assumption sensitivity
- [x] Number checker: every figure in a draft must match the engine
- [x] LLM extraction (notes → validated JSON, one self-correction retry) and explanation (with number check and retry); field-level accuracy evaluation. *Tested with a scripted fake model*
- [x] Evaluation set: 11 harder synthetic clients, each with a deliberate trap (weekly pay, a spouse's own policy, a corrected figure, advisor shorthand), plus the 3 demo households
- [x] Evaluation harness: stated-fact accuracy, invented values, whether the extracted fact-find gives the same coverage amount, and how often drafts pass the number check
- [ ] Run and report the evaluation with real LLMs
- [x] Streamlit web app: edit any client, change assumptions, see the result, sensitivity table and summary
- [ ] Deploy the app online
- [ ] Write-up: accuracy, failure cases, the limits of automating advice

## Project structure

```
src/
  factfind.py   data model and validation
  needs.py      capital needs engine
  explain.py    template summary + number checker
  llm.py        LLM extraction, explanation, evaluation (any model with complete(system, prompt))
  eval_llm.py   evaluation harness for real models; writes reports/llm_eval/
  app_helpers.py  helpers for the web app
  cli.py        command-line runner
app.py                 Streamlit web app
examples/households/   3 synthetic demo clients: structured JSON + free-text meeting notes
examples/eval/         11 harder synthetic clients for the LLM evaluation (see its README)
notebooks/             01_needs_demo (src_py/ holds the same notebook as a plain .py script)
tests/                 28 unit tests
```

## How to run

```bash
git clone https://github.com/maqimu-byte/life-insurance-needs-ai.git
cd life-insurance-needs-ai
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
pytest
python -m src.cli examples/households/young_family.json
python -m src.cli examples/households/young_family.json --return 0.05   # try another assumption
```

Web app:

```bash
streamlit run app.py
```

LLM evaluation (needs an Anthropic API key; should cost about a dollar or less per model):

```bash
export ANTHROPIC_API_KEY=...        # keep this out of git
python -m src.eval_llm --models claude-haiku-5-5 claude-sonnet-5-5
```

## Limitations

Simplified taxes (after-tax income and return; CPP benefits subtracted gross), the surviving spouse's own income isn't used as an offset (the engine adds a note to review this when the spouse has a special income level), life insurance only (disability and critical illness are separate analyses), and synthetic clients only. Details in the notebook.

## Tech

Python · pydantic · pytest · pandas · matplotlib · Streamlit · Anthropic Messages API

---
*Qianmeng (Laura) Ma, Master of AI student (Seneca Polytechnic), CLU®. Educational project, not financial advice.*
