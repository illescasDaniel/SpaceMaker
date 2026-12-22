---
sdd-id: SDD-005
sdd-kind: mini
sdd-summary: Transfers shows Open folder next to Add instead of inside the collapsed Settings
sdd-status: done
sdd-updated: 2026-12-22
sdd-covers: [web/src/transfer-save-settings.ts, src/spacemaker/adapters/inbound/web/static/index.html, src/spacemaker/adapters/inbound/web/static/shell-misc.css]
---

# Transfers: Open folder next to Add

## Design

> status: approved

### At a glance

**Open folder** moves out of the collapsed Settings card to the row of the **Add** button, so received files are one click away. Choose folder… stays in Settings.

**Size check:** no new endpoint, route, command or public interface; no schema or migration; no auth, secrets or trust boundary; no new dependency, job or service; 1 screen changed; 6 checks. A mini change.

| Frame (design file) | Change | Check |
|---|---|---|
| `Transfers / empty` | new: Add, then Open folder, no items yet | S1, S2 |
| `Transfers / default` | changed: Open folder after Add; Download all stays on the right | S1, S2 |
| `Transfers / settings open` | changed: the Save folder row keeps only Choose folder… | S3 |
| `Transfers / save problem` | changed: same move; the missing-folder banner is as today | S4 (F1) |

The info open, zip preparing, uploads off and item problems frames get the same button.

**Q1 (approved: right after Add).** Where in the row? Options: right after Add (recommended: it never moves, with or without items) or on the right beside Download all.

**Gate:** Approved 2026-12-22 (see Approvals).

### Detailed report

**Design file:** `design/transfers-open-folder.figcraft` (FigCraft proposal: branch `transfers-open-folder` of the main design `design.figcraft`; paths relative to this page), sha256 `97a85e16d787`.

| Frame | Change | Viewport | Scenario |
|---|---|---|---|
| `Transfers / empty` | new: the screen before any item is added | 880 px | S1, S2 |
| `Transfers / default` | changed: Open folder after Add | 880 px | S1, S2 |
| `Transfers / settings open` | changed: Open folder moved out of the Save folder row | 880 px | S3 |
| `Transfers / save problem` | changed: Open folder moved out of the Save folder row | 880 px | S4 (F1) |
| `Transfers / info open` | changed: Open folder after Add | 880 px | S1 |
| `Transfers / zip preparing` | changed: Open folder after Add | 880 px | S1 |
| `Transfers / uploads off` | changed: Open folder after Add | 880 px | S1 |
| `Transfers / item problems` | changed: Open folder after Add | 880 px | S1 |

Approved frames:

![Transfers / empty](assets/transfers-open-folder/design/transfers-empty.png)
![Transfers / default](assets/transfers-open-folder/design/transfers-default.png)
![Transfers / settings open](assets/transfers-open-folder/design/transfers-settings-open.png)
![Transfers / save problem](assets/transfers-open-folder/design/transfers-save-problem.png)
![Transfers / info open](assets/transfers-open-folder/design/transfers-info-open.png)
![Transfers / zip preparing](assets/transfers-open-folder/design/transfers-zip-preparing.png)
![Transfers / uploads off](assets/transfers-open-folder/design/transfers-uploads-off.png)
![Transfers / item problems](assets/transfers-open-folder/design/transfers-item-problems.png)

Current system: `mountTransferSaveSettings` (`web/src/transfer-save-settings.ts`) builds `#btn-transfer-save-open` in the Save folder row, and `updateTransferSaveSettings` hides it without the desktop shell. The Add row is `#transfer-picker-actions` in `index.html`. Reuse: the existing button, its click handler and `POST /api/transfer/open-folder`.

F1: the save folder no longer exists, so the endpoint answers 404.

## Spec

> status: approved

### At a glance

| ID | Check |
|---|---|
| S1 | Given the desktop app on Transfers with Settings closed, with 0 items or with items, then Open folder shows right after Add |
| S2 | When the user clicks Open folder, then the save folder opens (one `POST /api/transfer/open-folder`) and Settings stays closed |
| S3 | Given Settings is open, then the Save folder row has Choose folder… and no Open folder, and the screen has only one Open folder |
| S4 (F1) | Given the save folder is missing, when the user clicks Open folder, then Settings opens with "Save folder not found.", Choose folder… and Dismiss |
| S5 | Given a plain browser instead of the desktop app, then Open folder is not shown |
| S6 | Given a 375 px wide window with items, then Add, Open folder and Download all are fully visible without sideways scrolling |

### Detailed report

**Files:** modify `web/src/transfer-save-settings.ts`, `index.html` and `shell-misc.css` in `src/spacemaker/adapters/inbound/web/static/`, `web/tests/transfer-save-settings.test.ts`, `web/e2e/transfers-frames-desktop.spec.ts`; rebuild the served web bundle if the project commits one.

**Out of scope:** the button's label and behaviour, the backend, the phone page, the clipped Who can upload labels at 375 px.

**How to run:** `uv run spacemaker` opens the desktop app: Home, then Transfers. The button needs the desktop shell; in a browser, define `window.pywebview = { api: { choose_transfer_save_folder: () => null } }` before the page loads, as `web/e2e/transfers-frames-desktop.spec.ts` does against its mock backend. Tests: `npm run check`, `npm run test:ui`. Quality gate: `uv run task checks`.

## Verify

> status: pass

### At a glance

Verdict: PASS

All six approved checks (S1 to S6) were met on the built screen against the mock backend. The quality gate still exits 1, only because of a Pillow advisory in a dependency this change does not touch.

| Check | Result | Evidence |
|---|---|---|
| S1 | met | 8 px right of Add, same line, with 0 and 3 items; `web/e2e/transfers-frames-desktop.spec.ts` |
| S2 | met | one click, one request, Settings stayed closed (mock backend) |
| S3 | met | no Open folder in the card, one on the screen |
| S4 (F1) | met | mocked 404 opened Settings with the banner; `web/e2e/transfers-settings-collapsed-desktop.spec.ts` |
| S5 | met | not shown without the desktop shell |
| S6 | met | at 375 px Download all wraps to a second line; no sideways scroll |

**Not covered by the checker:** the real desktop app and a real folder opening; both were left to the user's own test before accepting.

**Gate:** Accepted 2026-12-22 (see Approvals).

### Detailed report

![Built screen, 880 px](assets/transfers-open-folder/qa/default.png)

- Checker: one fresh subagent, diff base `8fb0755`, no findings against S1 to S6. Nothing was changed after the check.
- Tests: 364 unit and 67 Playwright tests pass; ruff, ty, pytest and web are ok in `uv run task checks`.
- The gate's audit step fails for reasons that predate this change. Pillow 13.0.0 has CVE-2026-137940 (moderate, published 2026-12-22, no fixed release); it needs `ImageMath`, which SpaceMaker does not use. `npm audit` also reports 1 high (`parse5`) and 6 moderate, all in development dependencies.
- `figcraft.py compare` gave no usable match (the live page has the app header and other fonts); the frames were compared by eye. The info open, zip preparing, uploads off and item problems frames were not captured.
- Differences from the frames that predate this change: the app says "Download all" where the frames say "Download all (.zip)", and the banner text is dark, not red.
- Design merged into `design.figcraft` on 2026-12-22 without conflicts; its new sha256 starts with `1630d3cb2e92`.

## Approvals

> status: approved

### At a glance

Design and Spec approved, then the build accepted, on 2026-12-22.

### Detailed report

| Gate | Date | Approved content | The user's words |
|---|---|---|---|
| Design and Spec | 2026-12-22 | Design file `97a85e16d787`, checks S1 to S6, Q1: right after Add | "Approved" |
| Handoff | 2026-12-22 | The built change and its release as 1.7.0 | "Accept, publish it" |
