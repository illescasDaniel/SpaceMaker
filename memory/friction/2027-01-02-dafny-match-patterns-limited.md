---
date: 2027-01-02
area: docs
severity: confusing
status: open
---

**Call:** `case Success([]) =>`, and `var a, b := F(), G();` with methods
**Expected:** A pattern for an empty list; two calls
**Got:** "closeparen expected"; "an effectful RHS only if there is just one"
**Workaround:** `|xs| == 0` in the body; a line for each call
**Idea:** The table of mistakes in the skill has the second one; add the first
