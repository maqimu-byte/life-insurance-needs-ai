# Evaluation clients

Synthetic meeting notes (`.txt`) with a hand-labelled fact-find (`.json`) for each. They are written to be harder than the three demo households: each one has a trap that a careless extraction would fall into.

| Client | What makes it tricky |
|---|---|
| `e01_priya_twins` | group life given as a multiple of gross salary; the spouse's own policy must not be counted |
| `e02_marco_single` | income given per month; 0-month emergency fund; no spouse or children |
| `e03_helen_older_kids` | child already over 18; explicit income term; HELOC as a debt |
| `e04_raj_paid_off` | no mortgage; spouse with zero income; survivor pension unknown (must stay 0) |
| `e05_tom_weekly_pay` | income given per week; partner's own student loan and own policy must be left out |
| `e06_fatima_keep_mortgage` | mortgage recorded but not to be paid off; RESP is not a field |
| `e07_kevin_shorthand` | advisor shorthand (mtg, LOC, EF, FE, 2x) |
| `e08_alex_single_dad` | no spouse, no mortgage, two small debts; 'no education fund' means 0 |
| `e09_sophie_high_income` | '$1.2 million'; title and surname in the name |
| `e10_wei_stay_home_spouse` | insured is the higher earner; spouse income 0 |
| `e11_nadia_correction` | a figure corrected later in the notes; adult child |
