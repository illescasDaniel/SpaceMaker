---
date: 2027-01-02
area: tooling
severity: confusing
status: open
---

**Call:** A `{:test}` whose `expect a == b, a` fails, with texts
**Expected:** The text, and the line of the test
**Got:** A list of characters, and a line of Base64.dfy; `expect c, a - b` does not compile (CS0019)
**Workaround:** Smaller tests, messages as texts put together by hand
**Idea:** Repair the message in `dafny-plus test`
