---
name: transfers-open-folder
description: Open folder sits next to Add on Transfers, outside the collapsed Settings card (SDD-005)
type: decision
date: 2026-12-22
status: current
supersedes:
superseded_by:
source: sdd/transfers-open-folder.md
---

Open folder on Transfers is a static button right after Add in `index.html`, no longer part of the Settings card.

- **Context:** SDD-004 collapsed the settings card, which also hid Open folder; the user asked for it to be moved.
- **Decision:** right after Add, not beside Download all, so it never moves with or without items. Still desktop shell only. Choose folder… stays in Settings.
- **Consequence:** `mountTransferSaveSettings` wires a static button, so its handler must stay a module-level function: an inline one would be added twice on a re-mount and send two requests.
