# Glossary

- **Query**: the slow `SELECT` a person asks about.
- **Fix**: one suggested change: an **index** or a **rewrite** of the query.
- **Attempt**: one fix, tested once. A run has at most 3.
- **Copy**: a throwaway clone of the shop database, used for one attempt.
- **Proof**: the measured result of a fix on a copy: times before and after, and whether the rows match.
- **Run**: everything from receiving a query to the final decision.
- **Approval**: a person's yes, tied to the exact SQL shown.
- **Case**: one query in the test set, with a known-good reference fix or "no fix needed".
- **Building cases / final cases**: the 10 used during development, and the 20 kept for the final score.
- **Trap**: an answer to a case that looks right and must fail its proof.
