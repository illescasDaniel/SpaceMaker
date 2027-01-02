---
date: 2027-01-02
area: code
severity: missing-feature
status: open
---

**Call:** `Archive.WriteZip` for a folder of several GB
**Expected:** A zip written piece by piece
**Got:** It takes and returns all bytes in memory
**Workaround:** `ZipArchive` of .NET behind own externs
**Idea:** `Archive.CreateZip(path)` whose entries are written with `Files.Pump`
