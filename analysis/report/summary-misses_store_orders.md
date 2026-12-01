# misses_store_orders judge: summary

Final judge: `misses_store_orders-v2` on `gpt-4o-mini-2024-07-18`, frozen, then run once on the test split.

| | Dev | Test |
|---|---|---|
| TPR (judge Pass when human Pass) | 31/38 = 0.816 | 26/33 = 0.788, 95% interval 0.62–0.89 |
| TNR (judge Fail when human Fail) | 8/8 = 1.000 | 6/13 = 0.462, 95% interval 0.23–0.71 |

Metrics: `analysis/report/dev-misses_store_orders-v2.json`, `analysis/report/test-misses_store_orders-v2.json`.

## Why test is much worse than dev

- **Dev had only 8 failures.** 8/8 looked perfect, but its interval already reached down to 0.68, so dev never measured TNR well.
- **Dev labels were reviewed against the judge's disagreements, test labels weren't.** Only the dev traces the judge disagreed on were re-checked, and the wrong labels among them got fixed. That favours agreement on dev, and test carries no such correction. Some of the 14 test disagreements could be label errors, but re-checking them now and recomputing would bias the result, so these numbers are final.
- **The judge model is the main cause.** The dev critiques showed gpt-4o-mini skipping gates and misreading store ids. On fresh traces, that shows up as missed Fails.

## Would I use it?

Not as an automated monitor:

- TNR of 0.46 means it flags fewer than half of the real store-order misses.
- TPR + TNR − 1 is only 0.25. Bias correction divides by that number, so any corrected failure rate would come with a very wide interval.
- The prompt doesn't need another rewrite. A more capable judge model, re-validated from dev onward, is what I'd try next.
