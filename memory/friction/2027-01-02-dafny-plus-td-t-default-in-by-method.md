---
date: 2027-01-02
area: code
severity: confusing
status: open
---

**Call:** A `function F<T(==)>` with `new Buffer<T>()` in its `by method`
**Expected:** Verified code compiles
**Got:** Verifies, then C# fails: CS0103 `_td___T`
**Workaround:** `T(0)` on the function
**Idea:** `Buffer<T(0)>`, so that the verifier says it
