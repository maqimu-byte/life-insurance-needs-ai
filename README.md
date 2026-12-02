# Life Insurance Needs Analysis + AI Explanations

**Status: complete.** Calculation engine, number checker, LLM layer evaluated on real models, and a Streamlit web app.

**▶ Try it live: [laura-needs-analysis.streamlit.app](https://laura-needs-analysis.streamlit.app/)**: pick a synthetic client, change any input or assumption, and see the coverage need, the breakdown and a plain-language summary. (The hosted app runs the calculation engine only; the LLM features need an API key and run locally.)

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

## Results: three demo households

Three synthetic households ([notebook](notebooks/01_needs_demo.ipynb)):

| Household | Needs | Resources in place | Net need (rounded) | Without group cover |
|---|---|---|---|---|
| Young family: Daniel 34, spouse, kids 1 and 3 | $1,376,707 | $229,500 | **$1,150,000** | $1,337,207 |
| Single parent: Sarah 41, child 12 | $815,066 | $370,500 | **$450,000** | $504,566 |
| Pre-retirement couple: Robert 58 | $450,440 | $637,500 | **$0** (surplus $187,060) | $0 |

![Needs vs resources](reports/figures/needs_vs_resources.png)

* **Assumptions move the answer.** For the young family, varying the after-tax return (3–6%) and inflation (1.5–2.5%) moves the need from about $987,000 to $1.27 million. Each 1-point change in the return shifts it by about 6–7%.
* **The checker catches the mistakes an LLM is likely to make.** In a test draft it accepted fair roundings ("about $1.15 million") and flagged transposed digits ($1,174,207 vs. $1,147,207) and a wrong percentage (75% vs. 70%).

## Evaluating real LLMs

Two Claude models were tested on 14 synthetic clients ([examples/eval](examples/eval)): 3 demo households plus 11 written to contain a trap, such as pay given per week, a spouse's own policy that must not be counted, a figure corrected later in the notes, or advisor shorthand ("mtg 455k, LOC 7.5k, EF 6 mo"). Each client has a hand-labelled fact-find. Results and every model reply are in [reports/llm_eval](reports/llm_eval).

| | Haiku 5.5, run 1 | Haiku 5.5, run 2 | Sonnet 5.5, run 1 | Sonnet 5.5, run 2 |
|---|---|---|---|---|
| Stated facts extracted correctly | 100% | 99.6% | 99.6% | 99.6% |
| Same coverage amount as the hand-labelled fact-find | 14/14 | 13/14 | 14/14 | 14/14 |
| Drafts passing the number check on the first try* | 14/14 | 13/14 | 13/14 | 13/14 |
| Drafts presenting the income target as the client's income | **10/14** | **0/14** | **3/14** | **0/14** |

\*Run 1 re-scored with the corrected checker (see below). As first scored, only 4/14 and 0/14 passed.

**What the evaluation found, and what changed because of it**

1. **Extraction is strong, but one miss can move the answer by $125,000.** Both models handled every trap that affects the coverage amount in run 1. In run 2, Haiku dropped a $650/month CPP survivor pension, which overstated the need for that client by $125,000; it had extracted the same pension correctly in run 1. Sonnet twice set a $40,000 RRSP to $0 because the notes said the couple wanted it "left alone for retirement": it mixed the client's wishes into a fact. With one run per model, results vary from run to run, which is why the engine's output still goes to an advisor.
2. **My first number checker was too strict.** It flagged correct roundings such as "$427,000" for $427,331, because it only accepted roundings written like "$1.15 million". It now accepts roundings shown by trailing zeros, capped at 0.5% so real errors still fail. Re-scoring the saved run-1 drafts turned 4/14 and 0/14 first-try passes into 14/14 and 13/14.
3. **The most common error was one the number checker cannot see.** Most run-1 drafts said things like "60% of Robert's after-tax income of $57,000" when $57,000 is the 60% target and his income is $95,000. Every number was real, just attached to the wrong thing. The cause was my engine's own wording, "60% of after-tax income ($57,000 a year)", which the models copied. I changed the engine to state income and target separately, gave the models both values, and added a prompt rule. In run 2 the error dropped from 10/14 and 3/14 drafts to 0/14 for both models (checked by an automated pattern and by reading every draft).

**Limitations.** 14 synthetic clients written and labelled by the same person; one run per model per version, with the models' default sampling; the wording measure is a pattern match backed by manual reading. A production version would need many more varied cases, repeated runs, and a check on what each number is attached to, not just whether it exists.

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
- [x] Run and report the evaluation with real LLMs (two runs; findings and fixes above)
- [x] Streamlit web app: edit any client, change assumptions, see the result, sensitivity table and summary
- [x] Deploy the app online: [laura-needs-analysis.streamlit.app](https://laura-needs-analysis.streamlit.app/)
- [x] Write-up: accuracy, failure cases, the limits of automating advice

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
reports/llm_eval/      evaluation results: run1 (before fixes), run2 (after)
tests/                 31 unit tests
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
