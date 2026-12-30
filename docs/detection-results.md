# What the checks find

Written by `run_measure.py`. 300 invented markets of 62 trading days each, rules version 1, count 7892415e46.

| Check | Planted | Found | Found % | Only later than the first day | Side effects | False alarms | Planted USD | Missed USD |
|---|---|---|---|---|---|---|---|---|
| 1. Trade on one side only | 834 | 834 | 100.0 | 0 | 0 | 0 | 175,059 | 0 |
| 2. Trade booked twice | 825 | 825 | 100.0 | 0 | 0 | 0 | 154,109 | 0 |
| 3. Wrong quantity or sign | 874 | 874 | 100.0 | 0 | 0 | 0 | 631,383 | 0 |
| 4. Wrong trade price | 877 | 874 | 99.7 | 0 | 0 | 0 | 181,085 | 7 |
| 5. Stale close | 1,161 | 1,142 | 98.4 | 60 | 12 | 3 | 6,393,693 | 1,958 |
| 6. Close away from the independent price | 1,085 | 944 | 87.0 | 10 | 40 | 507 | 4,485,016 | 37,057 |
| 7. Dividend missed or wrong | 512 | 512 | 100.0 | 0 | 0 | 0 | 274,315 | 0 |
| 8. Split missed or wrong | 288 | 288 | 100.0 | 0 | 0 | 0 | 144,665,194 | 0 |
| 9. Reported P&L without support | 1,247 | 1,247 | 100.0 | 0 | 0 | 0 | 8,299,379 | 0 |
| 10. Difference that no other check explains | 0 | 0 | n/a | 0 | 0 | 0 | 0 | 0 |

Planted and missed USD add up the largest effect of each error on the desk's value or its P&L.

**How to read this.** The high numbers are mostly built in. The same author wrote the market, the errors and the checks; both records come from the same trades; and an error touches one share at a time. The table shows that the parts work together. It does not show how the checks would do on a real desk.

- Missed errors are small by nature: a close inside the 0.2% limit, or a trade price one cent off.
- A stale close is found only once the real price has moved by more than 0.1%.
- False alarms in check 6 are honest price differences above the limit. Their number was chosen in rules.toml, so it says nothing about real price sources.
- Check 10 looks for anything the other checks do not explain. Nothing is planted for it.
