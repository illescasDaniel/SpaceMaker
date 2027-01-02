---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** Wait until a `Shared.Cell` has a value that satisfies something: a zip is ready, a job has stopped
**Expected:** `cell.WaitUntil(p, milliseconds)`
**Got:** Only `Read` and `Update`
**Workaround:** Polling with `Clock.Sleep`
**Idea:** `WaitUntil` with a monitor in the extern
