---
name: transfers-settings-collapsed
description: Transfers settings card sits behind a closed Settings details; save problems open it (SDD-004)
type: decision
date: 2026-12-19
status: current
supersedes:
superseded_by:
source: sdd/transfers-settings-collapsed.md
---

The Transfers settings card (Auto-download, Save folder, Who can upload) is wrapped in a `<details id="transfer-settings-details">` that starts closed on every visit.

- **Context:** The user wanted the screen to ask them to read only "Scan with a phone on the same Wi-Fi".
- **Decision:** plain "Settings" summary, no summary of values, not remembered between visits, nothing shown for Only this PC (Q1 to Q3 at the recommendations). `showTransferSaveProblem` opens the section because its banner lives inside the card (F1). The `<details>` wraps the card in `index.html` because `mountTransferSaveSettings` rebuilds the card's `innerHTML`.
- **Consequence:** e2e tests must click `#transfer-settings-details > summary` before using the card's controls (Playwright will not click inside a closed `<details>`).
- First feature built with the sdd-2 skill using Sonnet 5.5 workers for code and fresh QA and review subagents.
