---
name: transfers-messages-revision-2
description: Transfers messages revision 2 changes (spec S22, S7, row layout, UI tests) awaiting approval
type: context
date: 2026-12-05
status: current
supersedes:
superseded_by:
source:
---

Transfers messages (sdd/transfers-messages.html), revision 2, 2026-12-05: Copy and Download share one row line (CSS in shell-misc.css; the copy notice is a reserved line under the name). The message dialog placeholder had no ellipsis in code; only the spec mock did, now removed. S7 now says Home is blocked while the dialog is open; the PC F3 case is gone. Playwright UI tests added in web/e2e (`npm run test:ui`, 4 passing). `npm run check` passes (276 web tests). Nothing committed.

Pending user approval: the spec change (S22 Copy, a duplicate closes the dialog at once, S7). Phone page rows (transfer.html) are not covered by the UI tests yet. The Verify tab of the sdd page still shows the NEEDS WORK verdict from before revision 2.
