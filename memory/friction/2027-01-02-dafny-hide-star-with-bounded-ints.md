---
date: 2027-01-02
area: code
severity: slow
status: open
---

**Call:** `hide *;` in a proof about `uint32` (QR code)
**Expected:** Only what was hidden is missing
**Got:** Also the range of the type goes, and conversions fail
**Workaround:** `hide F, G;` with names
**Idea:** A line in the skill dafny-proofs
