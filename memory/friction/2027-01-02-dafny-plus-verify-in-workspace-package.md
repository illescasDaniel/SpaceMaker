---
date: 2027-01-02
area: tooling
severity: confusing
status: open
---

**Call:** `dafny-plus.sh verify src/Files.dfy` or `test tests/X.dfy` inside `packages/plus-sys` of dafny-plus
**Expected:** The file is checked with the packages that it needs
**Got:** "module Text does not exist", 34 times: neighbours are named by version, and only `lem` finds them in the workspace
**Workaround:** A scratch project with path dependencies
**Idea:** Resolve the members of the workspace as path dependencies
