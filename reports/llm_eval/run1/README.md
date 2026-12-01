# Run 1 (2026-12-01): before the fixes

* `summary.md`: results as first scored.
* `summary_rescored.md`: the same replies re-scored after fixing two problems in **my own scoring** (`python -m src.eval_llm --rescore`):
  1. the number checker only accepted roundings written like "$1.15 million", so correct roundings like "$427,000" for $427,331 were flagged; it now accepts roundings shown by trailing zeros, within 0.5%;
  2. "until the twins are 22" extracted as 22 years was counted as an invented value, although it is the same answer.
* `claude-*.json`: every reply from both models.

The replies also revealed a problem the number checker cannot catch: most drafts described the income *target* as the client's *income* ("60% of Robert's after-tax income of $57,000", when $57,000 is the 60%). The cause was the engine's own wording, "60% of after-tax income ($57,000 a year)". The engine and prompt were changed after this run; run 2 measures the effect.
