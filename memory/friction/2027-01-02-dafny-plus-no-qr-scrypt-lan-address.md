---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** A QR code for a link, scrypt for a passcode, the address of this machine in the network
**Expected:** Modules for them
**Got:** None
**Workaround:** `Domain.Qr` (verified, 121 proofs), `Adapters.Scrypt` with C#, `Disk.LanAddress`
**Idea:** Move them to dafny-plus: nothing in them is about SpaceMaker
