---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** Write a settings file and then change the shared state, one caller at a time
**Expected:** A lock in `Plus.Shared`
**Got:** Nothing; `Update` must not have effects
**Workaround:** A `Variable<bool>` with a polling `Take` and `GiveBack` (`Application.Engine`)
**Idea:** `Shared.NewLock()`
