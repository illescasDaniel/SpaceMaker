---
date: 2027-01-02
area: tooling
severity: slow
status: open
---

**Call:** `dafny-plus test` of Names with 1000 names that end alike
**Expected:** As fast as the native program
**Got:** 231 s; 49 ms in `build`, which repairs the hash of sequences
**Workaround:** Smaller tests
**Idea:** The same repairs of the C# in `test` as in `build`
