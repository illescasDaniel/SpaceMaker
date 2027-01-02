---
date: 2027-01-02
area: code
severity: confusing
status: open
---

**Call:** `dafny-plus verify` and then `build` of an extern method with a class as an `out` parameter
**Expected:** Both say the same
**Got:** `verify` passes, `build` stops at the warning that the result type is not guaranteed (Disk.dfy, 3 places)
**Workaround:** `{:axiom}` on the extern
**Idea:** `verify` stops at the same warnings as `build`, or says at the end that `build` will
