# LLM evaluation results

Run on 2026-12-01. Synthetic clients only. Default sampling (these models no longer accept a temperature setting), one retry allowed.

| Measure | claude-haiku-5-5 | claude-sonnet-5-5 |
|---|---|---|
| clients | 14 | 14 |
| valid fact-find | 14/14 | 14/14 |
| stated-fact accuracy | 100.0% | 99.6% |
| clients with every fact right | 14/14 | 13/14 |
| invented values (total) | 0 | 0 |
| same coverage amount | 14/14 | 14/14 |
| needed the retry (extraction) | 0 | 0 |
| drafts passing number check, 1st try | 14/14 | 13/14 |
| drafts passing after retry | 0/14 | 1/14 |
| drafts flagged for advisor | 0/14 | 0/14 |
| income target misstated as income | 10/14 | 3/14 |
| income target worded ambiguously | 2/14 | 6/14 |

## Every extraction error

### claude-haiku-5-5
- none

### claude-sonnet-5-5
- `young_family`: `assets.rrsp_rrif` should be 40000.0, got 0.0
- draft `e05_tom_weekly_pay` (fixed on retry): unmatched none after retry

