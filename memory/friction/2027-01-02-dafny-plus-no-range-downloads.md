---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** `Transfer.SendFile(stream, path, head)` for a download that a phone resumes
**Expected:** `Range` and `If-Range` answered with 206 and 416
**Got:** Always 200 with the whole file; nothing in `Plus.Http` reads `Range`
**Workaround:** Own sender in `dafny/src/web/Ranges.dfy` on `Files.OpenParts`
**Idea:** A pure `Plus.Http.Ranges` and a `Transfer` method that uses it
