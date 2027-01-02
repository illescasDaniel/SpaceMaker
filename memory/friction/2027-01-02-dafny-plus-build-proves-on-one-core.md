---
date: 2027-01-02
area: tooling
severity: slow
status: open
---

**Call:** `dafny-plus build` of the port (about 4,000 lines)
**Expected:** About the time of the proofs on 4 cores
**Got:** 1 min 40 s of proving, mostly on one core, and only then the warnings of the translation, and all again after a fix
**Workaround:** `scripts/v.sh` proves the changed files side by side, `scripts/quick.sh` builds with `-- --no-verify` in 35 s
**Idea:** Prove files in parallel, remember what was proved by hash, and translate first: what fails fast should come first
