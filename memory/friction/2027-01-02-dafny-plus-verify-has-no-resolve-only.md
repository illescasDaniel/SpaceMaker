---
date: 2027-01-02
area: tooling
severity: missing-feature
status: open
---

**Call:** `verify FILE -- --no-verify`, to see type errors only
**Expected:** Seconds
**Got:** "neither a recognized option nor an input file"; proofs always run, or a whole `build`
**Workaround:** `-- --filter-symbol NothingAtAll`, which proves nothing
**Idea:** `dafny-plus check`: names and types of all files, without proofs
