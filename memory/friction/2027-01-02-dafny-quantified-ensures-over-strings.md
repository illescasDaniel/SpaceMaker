---
date: 2027-01-02
area: code
severity: slow
status: open
---

**Call:** `ensures forall part <- Split(r, '/') :: IsUsable(part)` on functions that take a path apart
**Expected:** Seconds
**Got:** Timeouts, or proofs that pass for some seeds only
**Workaround:** Opaque predicate, one lemma for each step, `hide`
**Idea:** More lemmas about `Split`, `Join` and prefixes in `Plus.Text`
