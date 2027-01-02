---
date: 2027-01-02
area: code
severity: confusing
status: open
---

**Call:** `ServeHandler(config, OnlyHosts(...)(handler), live)`
**Expected:** One login and host check before everything
**Got:** Live handlers (streams, WebSockets) are reached without it. It is documented, but easy to miss, and a miss is a security hole
**Workaround:** Every live handler asks `Guarded.Refusal` first (`dafny/src/web/Streams.dfy`)
**Idea:** A `Gate` put before the live handlers and the ordinary one in one place
