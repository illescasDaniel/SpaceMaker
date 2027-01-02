---
date: 2027-01-02
area: docs
severity: confusing
status: open
---

**Call:** `import opened Application.State` and a function `Text` from another opened module
**Expected:** `Text(...)` is the function
**Got:** `name of module (Text) is used as a function`: an opened module also opens its own imports, here `Plus.Text`, and hides the function
**Workaround:** The function is called `Str`
**Idea:** The table of mistakes in the skill; export sets in the packages
