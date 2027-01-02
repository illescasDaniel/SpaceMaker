---
date: 2027-01-02
area: code
severity: confusing
status: open
---

**Call:** `dafny-plus build` of `module Main { method Main() }`
**Expected:** A program
**Got:** `error CS0119: __default._Main(...) is a method` in C# that nobody wrote
**Workaround:** Another name for the module
**Idea:** `dafny-plus build` says it, or renames the module
