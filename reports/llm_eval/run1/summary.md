# LLM evaluation results

Run on 2026-12-01. Synthetic clients only. Default sampling (these models no longer accept a temperature setting), one retry allowed.

| Measure | claude-haiku-5-5 | claude-sonnet-5-5 |
|---|---|---|
| clients | 14 | 14 |
| valid fact-find | 14/14 | 14/14 |
| stated-fact accuracy | 100.0% | 99.6% |
| clients with every fact right | 14/14 | 13/14 |
| invented values (total) | 3 | 4 |
| same coverage amount | 14/14 | 14/14 |
| needed the retry (extraction) | 0 | 0 |
| drafts passing number check, 1st try | 4/14 | 0/14 |
| drafts passing after retry | 9/14 | 11/14 |
| drafts flagged for advisor | 1/14 | 3/14 |

## Every extraction error

### claude-haiku-5-5
- `e01_priya_twins`: `goals.income_years` invented as 22 (should be None)
- `e05_tom_weekly_pay`: `goals.income_years` invented as 15 (should be None)
- `e10_wei_stay_home_spouse`: `goals.income_years` invented as 16 (should be None)
- draft `pre_retirement_couple` (fixed on retry): unmatched none after retry
- draft `single_parent` (fixed on retry): unmatched none after retry
- draft `e03_helen_older_kids` (fixed on retry): unmatched none after retry
- draft `e04_raj_paid_off` (fixed on retry): unmatched none after retry
- draft `e06_fatima_keep_mortgage` (fixed on retry): unmatched none after retry
- draft `e07_kevin_shorthand` (fixed on retry): unmatched none after retry
- draft `e08_alex_single_dad` (fixed on retry): unmatched none after retry
- draft `e09_sophie_high_income` (fixed on retry): unmatched none after retry
- draft `e10_wei_stay_home_spouse` (fixed on retry): unmatched none after retry
- draft `e11_nadia_correction` (flagged): unmatched ['$427,000', '$183,000']

### claude-sonnet-5-5
- `young_family`: `assets.rrsp_rrif` should be 40000.0, got 0
- `e01_priya_twins`: `goals.income_years` invented as 22 (should be None)
- `e05_tom_weekly_pay`: `goals.income_years` invented as 15 (should be None)
- `e08_alex_single_dad`: `goals.income_years` invented as 17 (should be None)
- `e10_wei_stay_home_spouse`: `goals.income_years` invented as 16 (should be None)
- draft `pre_retirement_couple` (fixed on retry): unmatched none after retry
- draft `single_parent` (flagged): unmatched ['$815,000', '$434,000', '$47,000', '$445,000', '$505,000']
- draft `young_family` (fixed on retry): unmatched none after retry
- draft `e01_priya_twins` (fixed on retry): unmatched none after retry
- draft `e02_marco_single` (fixed on retry): unmatched none after retry
- draft `e03_helen_older_kids` (fixed on retry): unmatched none after retry
- draft `e04_raj_paid_off` (fixed on retry): unmatched none after retry
- draft `e05_tom_weekly_pay` (fixed on retry): unmatched none after retry
- draft `e06_fatima_keep_mortgage` (flagged): unmatched ['$725,000', '$67,700', '$598,000', '$228,500', '$412,500', '$725,000', '$67,700', '$598,000', '$228,500', '$412,500']
- draft `e07_kevin_shorthand` (fixed on retry): unmatched none after retry
- draft `e08_alex_single_dad` (fixed on retry): unmatched none after retry
- draft `e09_sophie_high_income` (fixed on retry): unmatched none after retry
- draft `e10_wei_stay_home_spouse` (fixed on retry): unmatched none after retry
- draft `e11_nadia_correction` (flagged): unmatched ['$427,000', '$183,000', '$104,000', '$180,000']

