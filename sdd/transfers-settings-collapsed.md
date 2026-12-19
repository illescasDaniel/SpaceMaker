---
sdd-id: SDD-004
sdd-summary: Transfers hides Auto-download, Save folder and Who can upload behind a collapsed Settings disclosure
sdd-status: done
sdd-updated: 2026-12-19
sdd-covers: [web/src/transfer-save-settings.ts, web/src/transfer-settings-disclosure.ts, src/spacemaker/adapters/inbound/web/static/index.html, src/spacemaker/adapters/inbound/web/static/shell-misc.css]
---

# Transfers: settings collapsed by default

## Design

> status: approved

### At a glance

On the Transfers screen the only instruction the user has to read is "Scan with a phone on the same Wi-Fi". The settings card (Auto-download, Save folder, Who can upload) moves behind one muted line, **▸ Settings**, closed every time the screen opens. Clicking it (or Enter or Space on it) shows the same card as today; clicking again hides it. Nothing about the settings themselves changes.

| Frame (design file) | State | What the user sees |
|---|---|---|
| `Transfers / default` | Closed (S1, S3) | QR, the scan line, **▸ Settings**, then Add and the list; 160 px shorter |
| `Transfers / settings open` | Open (S2, S6) | **▾ Settings**, then the unchanged settings card |
| `Transfers / save problem` | F1 (S5) | A save problem opens the section by itself so its red banner is seen |
| `Transfers / uploads off` | Closed (S4) | Same as default: no hint that phones cannot upload (Q3) |
| `Transfers / info open` | Closed (S1, S7) | The popover now says "Who can upload is under Settings below." |

```mermaid
stateDiagram-v2
  [*] --> Hidden: screen opens, no settings snapshot yet
  Hidden --> Closed: snapshot with save settings arrives
  Closed --> Open: click, Enter or Space on Settings
  Open --> Closed: click, Enter or Space on Settings
  Closed --> Open: F1 save problem shown
  Open --> Closed: user leaves Transfers (next visit starts closed)
  Closed --> Closed: user leaves Transfers
```

Figure: the disclosure has three states; only the user or a save problem (F1) opens it.

**Proposed decisions:** a native `<details>`/`<summary>` reusing the caret style of the Components screen; placed where the card is today (between the scan line and Add); state is not remembered across visits.

#### Decided questions

**Q1.** Summary text? Options: plain "Settings" (recommended: nothing else to read) or "Settings" plus a one-line summary such as "Auto-download on · Phones can upload".

**Q2.** Remember open/closed between visits? Options: always start closed (recommended: the goal is a quiet screen) or remember in the browser's local storage.

**Q3.** When uploads are set to Only this PC, show anything while closed? Options: nothing (recommended: the phone page already says uploads are off) or a muted "Only this PC can upload" after "Settings".

Q1 to Q3 were approved with the recommended answers: plain "Settings", always start closed, nothing shown for Only this PC.

**Gate:** Approved 2026-12-19 (see Approvals).

### Detailed report

#### Design file

**Design file:** `design/transfers-settings-collapsed.figcraft` (FigCraft proposal: branch `transfers-settings-collapsed` of the main design `design.figcraft`; paths relative to this page), page `Page 1`, sha256 `b918f37142e6`. At approval, `figcraft.py export` writes every frame the proposal adds or changes and a `manifest.json` to `sdd/assets/transfers-settings-collapsed/design/`. After the handoff is accepted, `figcraft.py merge` merges the branch into `design.figcraft`.

| Frame | Change | Viewport | Scenario |
|---|---|---|---|
| `Transfers / default` | changed: settings card replaced by the closed Settings disclosure (new component `Settings disclosure`) | 880 px | S1, S3 |
| `Transfers / settings open` | new: disclosure open, card unchanged below it | 880 px | S2, S6 |
| `Transfers / save problem` | new: opened by F1, existing problem banner at the top of the card | 880 px | S5 (F1) |
| `Transfers / uploads off` | changed: closed disclosure, no uploads-off hint | 880 px | S4 |
| `Transfers / zip preparing` | changed: closed disclosure | 880 px | S1 |
| `Transfers / item problems` | changed: closed disclosure | 880 px | S1 |
| `Transfers / info open` | changed: closed disclosure; popover copy | 880 px | S1, S7 |

Approved frames:

![Transfers / default](assets/transfers-settings-collapsed/design/transfers-default.png)
![Transfers / settings open](assets/transfers-settings-collapsed/design/transfers-settings-open.png)
![Transfers / save problem](assets/transfers-settings-collapsed/design/transfers-save-problem.png)
![Transfers / uploads off](assets/transfers-settings-collapsed/design/transfers-uploads-off.png)
![Transfers / zip preparing](assets/transfers-settings-collapsed/design/transfers-zip-preparing.png)
![Transfers / item problems](assets/transfers-settings-collapsed/design/transfers-item-problems.png)
![Transfers / info open](assets/transfers-settings-collapsed/design/transfers-info-open.png)

Component: `Settings disclosure` (new) is a caret and the label "Settings", 14 px SemiBold, muted `#5B6475`, 8 px gap; every frame uses an instance of it. The open caret is drawn as the closed glyph turned 90 degrees, because Inter in FigCraft has no "▾"; the app keeps the Components screen's `▸`/`▾` characters. Flow: clicking the disclosure in `Transfers / default` leads to `Transfers / settings open`, and back. The annotations on the five changed frames now carry this page's scenario IDs (they carried SDD-003's before).

Design review: `figcraft.py audit` reports 0 high findings. Medium findings left: `Info popover` spacing (from SDD-003, unchanged here) and "6 font sizes" (whole screen, unchanged). Low findings: hairline borders on the QR, the segmented control and the existing problem banner, and the banner's radius 6 and padding 11, all drawn as the app shows them today.

#### Current system

Source-backed (read 2026-12-19):

- `index.html` has an empty `<div class="transfer-save-settings" id="transfer-save-settings" hidden>` between the scan heading and the Add row. `mountTransferSaveSettings` (`web/src/transfer-save-settings.ts`) fills it with `root.innerHTML`, and `updateTransferSaveSettings` un-hides it when a snapshot with `transfer_save` arrives (`updateTransferUi` in `web/src/lan.ts`).
- `#transfer-upload-policy` (Who can upload) is a row inside that card, built by `mountUploadPolicy` (`web/src/transfer-upload-policy.ts`).
- `showTransferSaveProblem` inserts its `role="alert"` banner at the top of `#transfer-save-settings`. It is called for settings errors and also for item errors in `lan.ts` (save to the folder, open a saved file, remove or retry an item, change who can upload).
- The info popover text says "Who can upload is set below." (`index.html`, checked by `web/e2e/transfers-frames-desktop.spec.ts`).
- `<details class="components-details">` on the Components screen (`shell-components.css`) already draws a `▸`/`▾` caret summary.
- `bindTransferInfo` (`web/src/transfer-info.ts`) closes the info popover when the view loses `.active`, through a `MutationObserver`.

#### Walkthrough

- Opening Transfers: no disclosure until the first snapshot with save settings (S6); then **▸ Settings**, closed (S1).
- Click, Enter or Space on Settings: opens; the card shows its current values; again: closes (S2). Screen readers hear a collapsed or expanded button named "Settings".
- Leave to Home and open Transfers again: closed (S3).
- Uploads set to Only this PC while closed: nothing on the summary changes (S4).
- A save problem while closed (for example Open folder when the folder is gone): the section opens and the banner "Save folder not found." with Choose folder… and Dismiss is visible at the top of the card (S5, F1). If it was already open, it stays open.
- The info popover copy changes (S7).

#### Alternatives and reuse

| Option | Trade-off |
|---|---|
| `<details>` disclosure in place (proposed) | Native keyboard and screen reader support; one line of noise |
| Move the card to a gear icon dialog | Less visible still; a new dialog, focus handling and a new pattern |
| Move the card below the item list | Still read on every visit when the list is short |
| Do nothing | The screen keeps three rows of controls the user rarely needs |

Reuse: the caret style of `.components-details > summary` (`shell-components.css`), the view-leave observer of `bindTransferInfo` (`web/src/transfer-info.ts`). Search scope: `web/src`, `src/spacemaker/adapters/inbound/web/static`.

#### Checks run on this page

- `figcraft.py audit`: 0 high findings (see Design file).
- `figcraft.py check`: 0 errors, 0 warnings (frame table and annotations match the design file; all edits on the branch).
- `md_view.py --check`: 0 errors, 0 warnings.
- `mermaid_check.py`: not run, `mmdc` is not installed; the diagrams were not parsed.

## Spec

> status: approved

### At a glance

| ID | Scenario |
|---|---|
| S1 | Given Transfers with settings loaded, then only "▸ Settings" shows between the scan line and Add; Auto-download, Save folder and Who can upload are not visible |
| S2 | When the user activates Settings, then the card shows; again, then it hides |
| S3 | Given the section was opened, when the user leaves Transfers and comes back, then it is closed |
| S4 | Given Only this PC, then the closed summary shows only "Settings" |
| S5 (F1) | Given the section is closed, when any save problem is shown, then the section opens and the banner is visible |
| S6 | Given no settings snapshot yet, then no Settings line shows |
| S7 | The info popover reads "Who can upload is under Settings below." |

| Decision | Approved when you approve |
|---|---|
| Success | S1 to S7 pass in Playwright at 880 px; existing settings tests pass after opening the section first |
| Failure | F1 is not a new error: it only makes the existing banner reachable |
| Budget | No new requests; opening is instant (no animation) |
| Trust | No new inputs; no server change |
| Rollout | Front end only; revert the commit to roll back |

### Detailed report

#### Contracts

- Markup: `<details class="transfer-settings-details" id="transfer-settings-details" hidden>` with `<summary class="transfer-settings-summary">Settings</summary>` wraps the existing `#transfer-save-settings` in `index.html`. The `<details>` starts closed and hidden.
- `web/src/transfer-settings-disclosure.ts` (new) exports `showTransferSettingsDisclosure()` (un-hide), `openTransferSettings()` (set `open`) and `bindTransferSettingsDisclosure()` (close when `#view-transfers` loses `.active`).
- `updateTransferSaveSettings` calls `showTransferSettingsDisclosure()` where it un-hides the card; `showTransferSaveProblem` calls `openTransferSettings()` after inserting the banner.
- Copy: summary "Settings"; popover "Everyone in the session can see and download the items. Who can upload is under Settings below. The session ends when you return to Home."
- No API, snapshot or Python change.

#### Scenarios

- **S1.** Given the Transfers screen after a snapshot with `transfer_save`, then `#transfer-settings-details` is visible and closed, its summary text is "Settings" with a `▸` caret, and the Auto-download switch, the Save folder field and the Who can upload buttons are not visible. Frames `Transfers / default`, `zip preparing`, `item problems`, `info open`.
- **S2.** Given S1, when the user clicks the summary, then the card shows with its current values (frame `Transfers / settings open`) and the caret is `▾`; when the user clicks it again, then the card hides. Enter and Space on the focused summary do the same; the summary has a visible focus outline.
- **S3.** Given the section is open, when the user goes to Home and opens Transfers again, then the section is closed.
- **S4.** Given `transfer_upload_policy` is `pc_only`, then the closed summary text is exactly "Settings" (frame `Transfers / uploads off`), and opening shows Only this PC pressed.
- **S5 (F1).** Given the section is closed, when `showTransferSaveProblem` runs (for example Open folder answers 404), then the section is open and the alert "Save folder not found." with Choose folder… and Dismiss is visible at the top of the card (frame `Transfers / save problem`). Given it is already open, it stays open. Dismiss removes the banner and leaves the section open.
- **S6.** Given no snapshot with `transfer_save` has arrived, then `#transfer-settings-details` is hidden (no empty Settings line).
- **S7.** When the user opens the info popover, then it reads "Everyone in the session can see and download the items. Who can upload is under Settings below. The session ends when you return to Home."

#### Decisions in detail

- Success: each scenario has a Playwright check at 880 px; S5 and S6 also have unit tests on the new module.
- Failure handling: F1 covers every caller of `showTransferSaveProblem`; the banner, its copy and its actions are unchanged. Terminal or retriable is decided by the existing callers, not here.
- Performance: no network, no timers; toggling is the browser's native `<details>` behaviour, no animation.
- Trust: no new input crosses a boundary.
- Compatibility: element IDs inside the card stay the same, so `lan.ts` and the settings modules keep working; tests that use the controls open the section first. Rollback: revert the commit.

#### Autonomy boundary

After approval the agent works alone inside the files listed in Architecture, including tests. It stops and asks before it changes Python code or an API, changes a file outside the file plan, edits the approved design file, or commits.

#### Out of scope and recorded assumptions

Out of scope: the phone page, the settings' own behaviour, a settings summary line. Q1 to Q3 were approved with the recommended answers.

#### Traceability

| Design frame or path | Scenario | Planned verification | Test and code |
|---|---|---|---|
| `Transfers / default`, `zip preparing`, `item problems`, `info open` | S1 | Playwright | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` S1; `index.html` details wrapper, `shell-misc.css` summary rules |
| `Transfers / settings open` | S2, S6 | Playwright; unit | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` S2 click and keyboard, S6; `web/tests/transfer-settings-disclosure.test.ts` S6; native `<details>`, `showTransferSettingsDisclosure` |
| `Transfers / default` | S3 | Playwright | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` S3; `web/tests/transfer-settings-disclosure.test.ts` S3; `bindTransferSettingsDisclosure` wired in `lan.ts` `bindLanDesktop` |
| `Transfers / uploads off` | S4 | Playwright | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` S4; static summary text |
| `Transfers / save problem` | S5 (F1) | Unit; Playwright | `web/tests/transfer-settings-disclosure.test.ts` (4 tests); `web/e2e/transfers-settings-collapsed-desktop.spec.ts` (3 tests); `openTransferSettings()` in `showTransferSaveProblem` |
| `Transfers / info open` | S7 | Playwright (existing copy test) | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` S7; `transfers-frames-desktop.spec.ts` `SESSION_INFO`; `index.html` popover |

## Architecture

> status: approved

### At a glance

```mermaid
flowchart LR
  classDef ex fill:#dbeafe,stroke:#3b82f6
  classDef new fill:#dcfce7,stroke:#22c55e
  classDef chg fill:#fef3c7,stroke:#f59e0b
  H[index.html details wrapper]:::chg --> C[#transfer-save-settings card]:::ex
  L[lan.ts updateTransferUi]:::ex --> S[transfer-save-settings.ts]:::chg
  S --> D[transfer-settings-disclosure.ts]:::new
  M[app start, next to bindTransferInfo]:::chg --> D
  D --> H
```

Figure: blue is existing, green is new, amber is changed. The new module owns the disclosure; the settings module calls it to show and to open it.

| Change | Path |
|---|---|
| Create | `web/src/transfer-settings-disclosure.ts`, `web/tests/transfer-settings-disclosure.test.ts`, `web/e2e/transfers-settings-collapsed-desktop.spec.ts` |
| Modify | `src/spacemaker/adapters/inbound/web/static/index.html` (wrapper, popover copy), `src/spacemaker/adapters/inbound/web/static/shell-misc.css` (summary style), `web/src/transfer-save-settings.ts`, the module that calls `bindTransferInfo`, `web/e2e/transfers-frames-desktop.spec.ts`, `web/e2e/transfers-in-place-desktop.spec.ts`, `web/tests/transfer-save-settings.test.ts` |
| Generated | `src/spacemaker/adapters/inbound/web/static/js/*.js` by `npm run build:web` |

Test approach: unit tests for the new module first, then a new Playwright spec per scenario; existing specs open the section before using its controls.

### Detailed report

#### Interfaces and ownership

```ts
// web/src/transfer-settings-disclosure.ts (new)
export function showTransferSettingsDisclosure(): void; // removes `hidden` from #transfer-settings-details
export function openTransferSettings(): void;           // sets `open`; no-op if missing
export function bindTransferSettingsDisclosure(): void; // closes on leaving #view-transfers
```

The `<details>` wraps the card in `index.html`, not inside it, because `mountTransferSaveSettings` replaces the card's `innerHTML`. CSS: `.transfer-settings-summary` reuses the `▸`/`▾` caret rule of `.components-details > summary` without its border, muted 14 px SemiBold, `:focus-visible` outline; the card keeps its styles with an 8 px top margin. Dependencies point from the settings module to the disclosure module, never back.

#### Test approach and order

Unit (Vitest, jsdom): S5 and S6 on the module. Playwright: S1 to S7 in the new spec. Then update the existing specs and `transfer-save-settings.test.ts`, then `npm run check` and `uv run task checks`.

#### Differences from the design

The design draws the open caret as a turned `▸`; the build uses the `▾` character like the Components screen.

## Build

> status: done

### At a glance

Built test-first by one Sonnet 5.5 worker (high effort), against base `22a7353`, nothing committed. Vitest: 29 files, 362 tests pass (10 new; 7 of them failed against a stub first). Playwright: 62 of 62 pass, run with a temporary config pointing at the installed Chromium 1260 because the repo's Playwright wants build 1255 (not installed). `tsc` both configs pass. `uv run task checks --skip-audit` passes. `npm run check` as a whole stops at a pre-existing Biome schema mismatch (`biome.json` 2.5.14 against CLI 2.6.8); Biome on the changed folders reports no errors.

| Scenario | Tests |
|---|---|
| S1, S2, S4, S7 | `web/e2e/transfers-settings-collapsed-desktop.spec.ts` |
| S3, S6 | unit `web/tests/transfer-settings-disclosure.test.ts` and the e2e spec |
| S5 (F1) | unit (4 tests) and e2e (3 tests: failed row Download while closed, Open folder 404, refused policy change) |

### Detailed report

#### Files

- Created: `web/src/transfer-settings-disclosure.ts`, `web/tests/transfer-settings-disclosure.test.ts`, `web/e2e/transfers-settings-collapsed-desktop.spec.ts`, generated `static/js/transfer-settings-disclosure.js`.
- Modified: `index.html` (details wrapper, popover copy), `shell-misc.css` (summary style), `web/src/transfer-save-settings.ts` (show and open calls), `web/src/lan.ts` (`bindTransferSettingsDisclosure()` after `bindTransferInfo()` in `bindLanDesktop`), generated `static/js/lan.js` and `static/js/transfer-save-settings.js`, `web/e2e/transfers-frames-desktop.spec.ts` and `web/e2e/transfers-in-place-desktop.spec.ts` (an `openSettings` helper before using the controls; S7 copy).
- `lan.ts` is touched for wiring: it is "the module that calls `bindTransferInfo`" in the file plan.
- `web/tests/transfer-save-settings.test.ts` (listed under Modify) needed no change: the new unit file covers the new calls (review G2).

#### Notes

- S5 in Playwright reaches the closed-section case through a failed row Download, because Open folder is itself inside the closed section; the Open folder 404 copy is checked with the section open.
- Spacing: the summary has a 12 px bottom margin and the card an 8 px top margin when open.

#### How to run

1. `uv run spacemaker --server-only --port 8765` (`.claude/launch.json` entry `spacemaker-server`), then open `http://127.0.0.1:8765/`, Home, Transfers. Window width 880 px or wider.
2. Closed state: QR, "Scan with a phone on the same Wi-Fi", "▸ Settings", Add. Click, Enter or Space toggles it. Home and back: closed again. The "i" button shows the popover copy.
3. S4: open Settings, choose Only this PC, close it: the line still reads "Settings".
4. Save problem (F1): browser-only mode cannot add PC files or open folders. In the desktop app (`uv run spacemaker`), set a save folder, add a file, rename the folder on disk, then Download a row while Settings is closed.
5. Automated, mocked backend: `npx playwright test -c web/e2e/playwright.config.ts web/e2e/transfers-settings-collapsed-desktop.spec.ts` (needs the Chromium build Playwright expects, or an `executablePath` override to `~/.cache/ms-playwright/chromium_headless_shell-1260`).
6. Stop the server with Ctrl+C.

## Verify

> status: done

### At a glance

QA tester (fresh, black-box): "Result: S1–S7 all match the spec in a real browser (S5/F1 and S6 needed synthetic backend answers); the only difference found is a low-severity look mismatch on the Settings summary line (caret spacing/size and text colour)."

Code reviewer (fresh, read-only): "Verdict: PASS. The diff delivers S1 to S7 and F1 as specced, with no spec contradictions or out-of-plan code; the only gaps are low-severity verification and record items (G1 to G3)."

| Check | Result |
|---|---|
| Build | Vitest 362 of 362; `tsc` clean; Python gate passes |
| QA, S1 to S7 and F1 | all match; F1 and S6 through intercepted responses |
| Code review | PASS, 3 low findings |
| After the fix round (re-checked by the main agent, not independent) | Vitest 362 of 362; Playwright 63 of 63 with a Chromium 1260 override |

| ID | Label | Severity | Status |
|---|---|---|---|
| Q1 | implementation | low | caret gap fixed (8 px); colour contested |
| G1 | implementation | low | fixed: real Home-and-back test |
| G2 | implementation | low | fixed: recorded in Build |
| G3 | requirement (doc only) | low | fixed: traceability filled |

**Gate:** Accepted 2026-12-19 (see Approvals). Design merged into `design.figcraft` (sha256 `5b22cc55ccd7` before, `f047cef7f8ce` after; 212 changes, no conflicts).

### Detailed report

#### Fixed after the review, not re-reviewed

- Q1: `.transfer-settings-summary::before` is now the bare `▸`/`▾` with `display: inline-block; margin-right: 8px` (the design's 8 px gap). A Playwright assertion on the computed `::before` failed first (`"▸ "`, `0px`) and passes now.
- Q1 colour, contested: the summary uses the app token `--muted` (`#5c6b82`, `theme.css:12`), the same token as the card's other hints; the frames draw that token as `#5B6475`, as SDD-003's frames already did. No change.
- G1: new e2e "S3: going Home and back to Transfers through the UI starts closed again" (breadcrumb Home, then the Transfers tile). It passed on its first run once mocked: regression coverage, the behaviour was already right.
- G1 needed `"POST /api/module/enter"` added to the default mocks in `web/e2e/mock-backend.ts`, a test fixture outside the Architecture file plan. It changes no product behaviour; it is listed here for the handover.
- G2, G3: Build and Spec traceability updated.

#### What nobody verified

- F1 with its real triggers (a missing save folder, a failing item save) in the desktop app: QA ran browser-only with synthetic 404 answers; Playwright covers them with a mocked backend.
- The frames with PC items (`zip preparing`, `item problems`) in a live run; pixel match with the frames (figcraft compare was dominated by data differences: real QR, no items, the browser-only hint).
- Playwright with the repo's own config: it wants Chromium build 1255, which is not installed (`npx playwright install` would fix it; not run, it downloads).
- `npm run check` end to end: it stops at a pre-existing Biome schema mismatch (`biome.json` 2.5.14, CLI 2.6.8).
- Screen reader output (QA read the accessibility tree only).

#### Seen in passing, outside this feature

At 375 px the existing Who can upload control clips its labels (QA `X1-narrow-375-open.png`).

#### Design merge

`figcraft.py merge sdd/design/transfers-settings-collapsed.figcraft` on 2026-12-19: no conflicts, 212 changes; `design.figcraft` sha256 `f047cef7f8ce` (was `5b22cc55ccd7`). The proposal file stays as the approved record.

#### Budget

One verification round: both reviewers once, one fix round (one Sonnet 5.5 worker), re-checked by the main agent. No second round.

## Approvals

> status: approved

### At a glance

Proposal approved in chat on 2026-12-19.

### Detailed report

| Gate | Date | Approved content | The user's words |
|---|---|---|---|
| Proposal | 2026-12-19 | Design, Spec and Architecture as rendered on 2026-12-19, with Q1 to Q3 at the recommended answers; design sha256 `b918f37142e6` | "Approved" (the next-step box offered approval with the recommended answers to Q1 to Q3) |
| Handover | 2026-12-19 | Verify report as rendered on 2026-12-19, including the `mock-backend.ts` fixture change outside the file plan and the contested Q1 colour | "accept and commit, push and release a new version" |
