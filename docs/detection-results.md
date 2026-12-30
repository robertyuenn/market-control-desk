# What the checks find

Written by `run_measure.py`. 300 invented markets of 62 trading days each, rules version 1, count 9ac667d82f.

| Check | Planted | Found | Found % | Only later than the first day | Side effects | False alarms | Planted USD | Missed USD |
|---|---|---|---|---|---|---|---|---|
| 1. Trade on one side only | 842 | 842 | 100.0 | 0 | 0 | 0 | 173,615 | 0 |
| 2. Trade booked twice | 869 | 869 | 100.0 | 0 | 0 | 0 | 187,686 | 0 |
| 3. Wrong quantity or sign | 845 | 845 | 100.0 | 0 | 0 | 0 | 696,181 | 0 |
| 4. Wrong trade price | 842 | 832 | 98.8 | 0 | 0 | 0 | 157,736 | 25 |
| 5. Stale close | 1,171 | 1,156 | 98.7 | 69 | 11 | 3 | 6,900,086 | 1,663 |
| 6. Close away from the independent price | 1,196 | 1,046 | 87.5 | 17 | 25 | 526 | 4,921,157 | 40,879 |
| 7. Dividend missed or wrong | 490 | 490 | 100.0 | 0 | 0 | 0 | 288,370 | 0 |
| 8. Split missed or wrong | 295 | 295 | 100.0 | 0 | 0 | 0 | 165,390,081 | 0 |
| 9. Reported P&L without support | 1,167 | 1,167 | 100.0 | 0 | 0 | 0 | 7,653,661 | 0 |
| 10. Difference that no other check explains | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 |

Planted and missed USD add up the largest effect of each error on the desk's value or its P&L.

**How to read this.** The high numbers are mostly built in. The same author wrote the market, the errors and the checks; both records come from the same trades; and an error touches one share at a time. The table shows that the parts work together. It does not show how the checks would do on a real desk.

- Missed errors are small by nature: a close inside the 0.2% limit, or a trade price one cent off.
- A stale close is found only once the real price has moved by more than 0.1%.
- False alarms in check 6 are honest price differences above the limit. Their number was chosen in rules.toml, so it says nothing about real price sources.
- Check 10 looks for anything the other checks do not explain. Nothing is planted for it.
