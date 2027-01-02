---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** Copy a large file with progress, move without replacing, ask for free space, resolve links
**Expected:** In `Plus.Files`, as in Python's `shutil` and `os`
**Got:** None of them; `Move` replaces what is there, and a full disk is `Other(message)`
**Workaround:** 170 lines of C# in `dafny/src/adapters/DiskExterns.cs`, the largest trusted part of the port
**Idea:** `Files.OpenNew`, `MoveNew`, `Pump` (bytes stay in .NET), `FreeSpace`, `RealPath`, an error for a full disk
