---
sdd-id: SDD-003
sdd-summary: Transfers shares this PC's files in place, prepares folder zips ahead of time, and lets the PC choose who can upload
sdd-status: done
sdd-updated: 2026-12-08
sdd-covers: []
---

# Transfers: share in place, ready zips, who can upload

## Design

> status: approved

### At a glance

Three changes to Transfers. **1.** PC files are served where they are: nothing is copied. **2.** A folder is zipped once, in the background, when added; an early requester waits. **3.** **Who can upload**: *Only this PC* or *This PC and anyone with the QR*. Phone uploads still auto-download (SDD-002).

| Frame (design file) | What the user sees |
|---|---|
| `Transfers / default`, `Phone / default` | **Who can upload** setting; rows show where a file is shared from |
| `Transfers / zip preparing`, `Phone / zip preparing` | **Preparing zip…**, progress bar, Download disabled |
| `Transfers / uploads off`, `Phone / uploads off` | **Uploads are off**; no upload or message controls |
| `Transfers / item problems`, `Phone / item unavailable` | F1 **File moved or deleted**, F2 **Could not prepare zip** |
| `Phone / upload refused` | F3: banner, nothing was added |

```mermaid
sequenceDiagram
  actor PC as PC user
  participant S as Transfers session
  participant Z as Zip builder (new)
  actor P as Phone
  PC->>S: Add folder "vacation" (S3)
  S-->>PC: Row at once
  S->>Z: build in the background
  P->>S: Download zip (S4)
  alt zip ready
    S-->>P: stream the zip
  else still building
    S-->>P: hold up to 120 s, then stream
  else failed (F2) or over 120 s (F4)
    S-->>P: 410, or 503 retry in 5 s
  end
```

Figure: a download waits for the zip. F1, F3 are checked per request.

**Proposed decisions**

- **In place:** the session keeps only the path; ending it never touches an original.
- **Zips:** one at a time, stored uncompressed, a snapshot taken when added; symlinks skipped.
- **Duplicates:** same PC path skipped; a name clash compares content (same skipped, else `name (2).ext`); same-name zips get `(2)` (changes SDD-001's zip-hash rule).
- **Broken rows:** **Remove** never deletes an original; **Try again** for zips.
- **Who can upload:** covers phone files, folders, messages; Download is never restricted.

#### Open questions

None left. Answered 2026-12-08: **Q1** wording **Who can upload**: *Only this PC* / *This PC and anyone with the QR*. **Q2** starts with *This PC and anyone with the QR* and remembers the choice. **Q3** zips are prepared ahead.

**Gate:** Approved 2026-12-08 (see Approvals).

### Detailed report

#### Design file

**Design file:** `design.figcraft` (the main design; the frames were drawn on the FigCraft proposal `design/transfers-in-place.figcraft`, branch `transfers-in-place`, merged on 2026-12-08; there was no main design, so the merge on 2026-12-08 created `design.figcraft` (sha256 `67e5ed74b5d5`; edited 2026-12-08 after the handover: QR 133 px, info button, the `Transfers / info open` frame; now sha256 `5b22cc55ccd7`); paths relative to this page), page `Page 1`, sha256 `5b22cc55ccd7` (the proposal file was `3293f328a90d` at the handover). The project had no design file, so the frames below draw the Transfers screens as proposed, including parts that SDD-002 already approved (Auto-download and Save folder); those parts are repeated, not changed. Icon buttons are drawn as a down arrow (Download) and a green **Open** pill (the eye button of SDD-002).

| Frame | Change | Viewport | Scenario |
|---|---|---|---|
| `Transfers / default` | new: Who can upload; in-place captions; zip row caption; Download all at the right of the Add row (added at Verify) | 880 px | S1, S2, S3, S6, S14 |
| `Transfers / info open` | added 2026-12-08, redesigned later the same day: the QR is 184 px (160 px before the last tweak), the heading "Scan with a phone on the same Wi-Fi" sits below it; a round blue info button sits at the top right of the QR; pressing it opens a popover with the session explanation and the phone URL with Copy (the four desktop frames show the QR, the button and "Scan with a phone on the same Wi-Fi" only) | 880 px | S18 |
| `Transfers / zip preparing` | new: Preparing zip… rows with progress | 880 px | S3, S13, S16 |
| `Transfers / uploads off` | new: Only this PC selected | 880 px | S5, S15 |
| `Transfers / item problems` | new: broken rows with Remove and Try again | 880 px | S9 (F1), S10 (F2) |
| `Phone / default` | changed: temporary note | 390 px | S1, S6 |
| `Phone / zip preparing` | new: disabled Download, waiting Download all | 390 px | S4, S11 (F4), S13 |
| `Phone / uploads off` | new: Uploads are off card | 390 px | S5, S7 |
| `Phone / upload refused` | new: banner after a refused upload | 390 px | S8 (F3) |
| `Phone / item unavailable` | new: unavailable rows | 390 px | S9 (F1), S10 (F2) |

Approved frames:

![Transfers / default](assets/transfers-in-place/design/transfers-default.png)
![Transfers / info open](assets/transfers-in-place/design/transfers-info-open.png)
![Transfers / zip preparing](assets/transfers-in-place/design/transfers-zip-preparing.png)
![Transfers / uploads off](assets/transfers-in-place/design/transfers-uploads-off.png)
![Transfers / item problems](assets/transfers-in-place/design/transfers-item-problems.png)
![Phone / default](assets/transfers-in-place/design/phone-default.png)
![Phone / zip preparing](assets/transfers-in-place/design/phone-zip-preparing.png)
![Phone / uploads off](assets/transfers-in-place/design/phone-uploads-off.png)
![Phone / upload refused](assets/transfers-in-place/design/phone-upload-refused.png)
![Phone / item unavailable](assets/transfers-in-place/design/phone-item-unavailable.png)

Design review: `figcraft.py audit` reports score 93, no high or medium findings; 15 low findings are borders more opaque than a hairline (the blue outline buttons and the QR frame, kept on purpose). Components: the frames are generated from one script and not built from FigCraft components, so a later merge into a main design should convert the row, badge and button layers to components.

Flow: Add on `Transfers / default` leads to `Transfers / zip preparing` (folder) and back to `Transfers / default` when ready. The Who can upload control switches between `Transfers / default` and `Transfers / uploads off`, and the open phone page follows between `Phone / default` and `Phone / uploads off` within one poll. An upload after the switch shows `Phone / upload refused`. A moved file or a failed zip shows `Transfers / item problems` and `Phone / item unavailable`.

#### Current system

Source-backed (read 2026-12-08):

- A PC file is copied twice before it is shared: `add_transfer_paths_from_desktop` (`src/spacemaker/bootstrap/services/lan_sessions.py`) copies it to a temp file, then `StageTransferItem.stage_file` (`src/spacemaker/application/transfer_session.py`) copies it into the session staging folder and hashes it (`ContentHasher.sha256_file`). `TransferSessionItem.staged_path` is the only path an item has (`src/spacemaker/domain/transfer_session.py`).
- A PC folder is zipped (deflate, `write_folder_zip` in `src/spacemaker/application/file_share_manifest.py`) inside the request that adds it, then copied again into staging. A phone folder upload is copied into a work folder, zipped inside the upload request and copied into staging (`handle_transfer_upload_folder_files`). Nothing reports progress.
- Phone upload routes `POST /api/transfer` and `POST /api/transfer/text` check only the session token (`src/spacemaker/adapters/inbound/web/routes/lan.py`). There is no upload setting.
- Ending the session deletes the staging folder (`_wipe_transfer_staging`). Send files serves paths in place and zips a folder at download time (`resolve_share_download`, `materialize_share_folder_zip`).
- SDD-002 code exists (`src/spacemaker/application/transfer_auto_save.py`, `transfer_save_folder.py`) but SDD-002's build is marked as needing work; this proposal reuses its hooks (`enqueue_received`, `save_and_wait`, the preferences port) and does not depend on the parts that are unfinished.
- Unknown: how long `write_stored_zip` takes for a multi-GB folder on the user's disks; the budget in the Spec is a target measured in QA.

#### Walkthrough

PC adds `report.pdf` (4.2 MB): the row appears at once with "Shared from ~/Documents/Reports/report.pdf"; nothing is written under the session folder. PC adds `vacation` (118 files, 312 MB): the row appears as **Preparing zip…**, the bar moves to 100 %, the row becomes `vacation.zip` with a Download button. A phone that taps Download at 42 % sees a disabled button and the percentage; at 100 % it enables itself (a request already sent is held and then streams). A phone uploads a folder: the files are received, the row shows **Preparing zip…** for every device, then becomes ready and is auto-downloaded to the PC if Auto-download is on. The PC picks **Only this PC**: open phone pages replace the Upload card with **Uploads are off**; a phone still holding the old page that uploads anyway gets the refusal banner. If `report.pdf` is moved, the row on the PC and on the phones turns to the unavailable state until the file returns or the PC removes the row. Exact outputs are in the Spec scenarios.

#### Alternatives and reuse

| Option | Trade-off |
|---|---|
| Prepare zips ahead in the background (proposed, Q3) | Progress, resume-friendly file, one build for many downloads; uses temporary disk about the folder's size |
| Stream the zip while sending | No disk copy; no size or resume; every download repeats the work |
| Zip at download time (what Send files does) | Simplest; the first phone waits with no feedback |
| Keep copying PC files into staging (today) | Survives the original being moved; costs time and disk for large files, and nothing says where the file lives |
| One shared checkbox "Allow uploads" instead of a two-option control | Less to read; hides what the other state means for phones |

Reuse (searched `src/spacemaker/application`, `ports/outbound`, `adapters/outbound` for zip, hash, disk-space and policy code): `ArchiveWriterPort.write_stored_zip` and `DownloadAll` (zip writing), `DiskSpacePort.free_bytes` (F2 pre-check), `UserPreferencesPort` (the setting), `TransferAutoSave` (hooks), `require_loopback` (desktop-only routes). The push-state progress throttle (`PROGRESS_MIN_INTERVAL_MS`) is reused for zip progress.

#### Checks run on this page

2026-12-08: `figcraft.py audit` (score 93, see Design file); `figcraft.py check` (frame table and annotations match the design file) and `md_view.py --check` both report 0 errors, 0 warnings. Mermaid diagrams (2) were **not parsed**: `mmdc` is not installed here. The FigCraft frames were looked at as screenshots; the page was not compared with the running app.

## Spec

> status: approved

### At a glance

| ID | Scenario |
|---|---|
| S1 | PC adds a file: row < 300 ms, no copy |
| S2 | Duplicate rules |
| S3 | PC adds a folder: Preparing, then a ready zip |
| S4 | Phone downloads a building zip: waits, then streams |
| S5 | **Only this PC**: controls hidden, uploads 403 |
| S6 | **This PC and anyone with the QR**: uploads as today |
| S7 | Switching updates an open phone page |
| S8 (F3) | Upload after switch-off: banner, nothing added |
| S9 (F1) | Shared file gone |
| S10 (F2) | Zip fails: failed row, Try again |
| S11 (F4) | Wait over 120 s: 503 |
| S12 | Session end: builds stop, staging deleted, originals kept |
| S13 | Download all with building or broken rows |
| S14 | PC Download of an in-place file saves a copy |
| S15 | The choice is remembered |
| S16 | Phone folder upload: Preparing, ready, auto-downloaded |
| S17 | Download of an already saved item returns the same file |
| S18 | Info button at the QR shows and hides the explanation and the phone URL with Copy |

**Decisions.** *Failure:* F1, F3 terminal until the cause changes; F2 per attempt; F4 retriable. *Budget:* add < 300 ms for any size; zip ≥ 50 MB/s; memory < 50 MB over idle; wait cap 120 s. *Trust:* paths only from loopback calls; phones use `file_id`; policy enforced server-side. *Rollout:* additive; one new preference.

### Detailed report

#### Contracts

All routes keep their current paths; new fields are additive.

- `GET /api/transfer/session?t=` → `{active, uploads_allowed: bool, files: [row]}`. Row: `{id, name, kind, origin, origin_label, download_name, state: "ready"|"preparing"|"failed"|"unavailable", progress?: {done, total}, failure?: "source_missing"|"zip_failed"|"no_space", source_display?: str}`. `unavailable` is computed on each call (the file is checked with a stat); `source_display` is set for PC items only and is the user-style path (`~/…`). Phones never receive `source_display`: it is added only on the loopback snapshot, so a phone cannot learn the PC's folder names.
- `GET /api/transfer/download?t=&file_id=`: `ready` streams. `preparing`: the request waits up to 120 s, then 503 `{"detail":"still_preparing"}` with `Retry-After: 5`. `failed` or a missing source: 410 `{"detail":"unavailable"}`. Unknown id: 404. Invalid token: 404 as today.
- `POST /api/transfer?t=` and `POST /api/transfer/text?t=`: when the policy is `pc_only`, 403 `{"detail":"uploads_disabled"}` before any byte is read. The session-ended 403 keeps its current detail text, so a client can tell them apart.
- `POST /api/transfer/upload-policy` (loopback) body `{"policy": "pc_only"|"anyone_with_qr"}` → the desktop snapshot, which gains `transfer_upload_policy`. Other values: 400.
- `POST /api/transfer/retry` and `POST /api/transfer/remove` (loopback), body `{"file_id": …}` → snapshot. Retry on a non-failed item: 409. Remove on a ready, available item: 409 (Remove exists only for broken rows). Unknown id: 404.
- `POST /api/transfer/add` (loopback) is unchanged in shape; it returns after the rows exist, not after zips are built. `POST /api/transfer/save` for a PC item copies from the original path; if the original is gone it answers 404 `transfer item not found` and the row flips to unavailable.
- Domain: `TransferUploadPolicy.allows(origin)`: `PC_ONLY` allows `TransferOrigin.PC` only; `ANYONE_WITH_QR` allows both.

#### Scenarios

- **S1.** Given an active session and a 4.2 MB `report.pdf` on the PC, when the user adds it with Add → Files…, then the row appears within 300 ms with "Shared from ~/Documents/Reports/report.pdf", no file for it exists under the session staging folder, a phone `GET /api/transfer/download` returns bytes identical to the source, and the source file's modification time is unchanged.
- **S2.** Given `report.pdf` already in the session from `/home/u/a/report.pdf`, when the PC adds that same path, then no row is added. When the PC adds a different file `/home/u/b/report.pdf` with different bytes, then it is listed as `report (2).pdf`. When it has identical bytes, then it is skipped. Adding the same folder path twice yields one zip row; two different folders both named `vacation` yield `vacation.zip` and `vacation (2).zip`.
- **S3.** Given a folder `vacation` with 118 files (nested, plus one empty subfolder), when the PC adds it, then within 300 ms a row `vacation.zip` shows state `preparing` with `progress.total` 118 and `progress.done` rising to 118; afterwards the state is `ready`, one `vacation.zip` exists in staging with 118 entries whose paths match the folder tree (the empty subfolder omitted), and the folder on the PC is unchanged. A folder with zero files is rejected with the existing empty-folder error and no row.
- **S4.** Given `vacation.zip` is `preparing` at 42 %, when a phone requests its download, then the request is held, no bytes are sent until the zip is ready, and then the zip streams with status 200; the phone page shows a disabled Download and "Preparing zip… 42%", and enables Download within 1 s of the state turning `ready` (the page polls every 1 s while any item is preparing, every 5 s otherwise).
- **S5.** Given the PC chose **Only this PC**, when a phone opens or polls the page, then `uploads_allowed` is false, the Upload card is replaced by "Uploads are off" and neither Choose files or folder nor Send a message is shown; a direct `POST /api/transfer` or `POST /api/transfer/text` returns 403 `uploads_disabled`, adds no item and writes no file; the PC can still add files, folders and messages; phone downloads still work.
- **S6.** Given the PC chose **This PC and anyone with the QR**, when a phone uploads a file, a folder or a message, then each is added as today and listed for every device.
- **S7.** Given a phone page is open, when the PC switches the control, then within 6 s the phone page shows the matching card (Upload card or "Uploads are off"); items already in the list stay.
- **S8 (F3).** Given a phone page still shows the Upload card, when the PC has switched to **Only this PC** and the phone uploads `notes.txt`, then the response is 403 `uploads_disabled`, the page shows "The PC turned off uploads. Nothing was added. You can still download.", no item is added and the Upload card is replaced by "Uploads are off".
- **S9 (F1).** Given `report.pdf` is a PC item and the file is moved away, when the page next polls (or a download is attempted), then the PC row shows **File moved or deleted** with a Remove button and no Download; the phone row shows "No longer available on the PC" with no Download; a download request returns 410 `unavailable`. When the file is put back at the same path, the rows return to normal by themselves. Remove deletes the row only; no file outside staging is touched.
- **S10 (F2).** Given a folder whose zip cannot be built (a file is unreadable, the folder disappears mid-build, or free space is below the folder's size plus 64 MB), when the build fails, then the row shows **Could not prepare zip** with the reason ("Not enough free disk space for the zip (needs about 4.1 GB)" for the space case), a partial file is not left in staging, phones see "Could not be prepared", and Try again starts a new build; Remove forgets the row.
- **S11 (F4).** Given a zip still building after 120 s, when a phone's download request has waited that long, then it ends with 503 `still_preparing` and `Retry-After: 5`; the page keeps showing Preparing and the user's next tap, or the page itself, retries.
- **S12.** Given a session with a build running, one PC file in place, one phone upload in staging and one message, when the user returns to Home (or quits), then the running build stops and its partial file is removed, the staging folder is deleted, the token is invalid, the PC file still exists with the same bytes and modification time, files already saved to the save folder remain, and a new session starts empty.
- **S13.** Given one `preparing` zip, one `failed` row and two ready items, when a phone presses Download all (.zip), then the button is disabled with "waiting for zips" while any item is preparing; a request that arrives anyway waits like S4; the archive contains the ready items only, and a PC press of Download all does the same. With only broken items, the answer is the existing 404 `nothing to download`.
- **S14.** Given an in-place PC file, when the user presses Download on its row, then a copy named like the original (suffixed if taken) is written to the save folder with the existing progress and eye button, and the original is unchanged. PC items are never auto-downloaded.
- **S15.** Given the PC chose **Only this PC**, when the user leaves Transfers, re-enters it, or restarts the app, then the control shows **Only this PC** again (per Q2's answer) and `uploads_allowed` is false. On first run it shows the Q2 default.
- **S16.** Given Auto-download is on and `uploads_allowed`, when a phone uploads a folder `trip-photos` of 40 files, then the upload response arrives when the files are received (not when the zip is built), every device sees a `preparing` row `trip-photos.zip`, the row becomes `ready` when the zip is built, and only then is it queued for auto-download (so the saved file is the complete zip).
- **S17.** (added 2026-12-08 after the first review; the user asked for the duplicate save to be fixed; it changes SDD-002's behaviour) Given an item already saved in this session (by Auto-download or an earlier Download) whose saved file still exists inside the current save folder, when Download is pressed on it again, then the existing file's path is returned and no new file is written. When the saved file was deleted or moved, or the save folder was changed since, a new copy is written into the current folder (a name taken by another file gets `(2)`). An edited PC source does not produce a new copy (recorded assumption). The row's Saved badge and Open button follow the same check.
- **S18.** (added 2026-12-08, small changes after the handover; the user asked for them) Given the desktop Transfers screen, then the QR code is drawn at 184 px with a round info button at its top right and the heading "Scan with a phone on the same Wi-Fi" below it, and the phone URL with its Copy button is not shown. When the user presses the info button, then a popover shows "Everyone in the session can see and download the items. Who can upload is set below. The session ends when you return to Home." and the phone URL with its Copy button, and the button reports it is expanded; pressing the button again, pressing Escape or clicking elsewhere hides it.

#### Decisions in detail

**Success criteria.** Verified at the level that holds the risk: unit for the policy, state machine, duplicate rules and name allocation; integration for the routes (status codes, the wait, `uploads_disabled`), the session end and the in-place invariant (an original is never written, moved or deleted by any code path in this feature); end-to-end for the two screens against the exported frames.

**Failure handling.** F1 source gone: terminal for that request, recovers by itself when the file returns; state left: row kept; recovery: restore the file or Remove. F2 zip failed: terminal for the attempt; the partial zip is deleted (the writer already writes to a temporary file and renames on success); recovery: Try again (a manual retry, never automatic, so a full disk is not retried in a loop). F3 uploads off: terminal until the PC changes the control; nothing is stored. F4 wait elapsed: retriable, the client may repeat at once; no state changes. A refusal never arrives as an empty 200.

**Performance and resource budget.** Reliability floor first: PC add < 300 ms for any file size and for a folder of 10 000 files (only counting and stat, no bytes read; the count that rejects empty folders stops at the first file); first progress < 1 s; wait cap 120 s; one zip build at a time. Then throughput: zip build ≥ 50 MB/s on a local SSD (stored, streamed in 1 MB chunks), memory under 50 MB over idle for a 2 GB folder; progress published at most 4 times per second per item; the phone polls every 1 s while any item is preparing and every 5 s otherwise. Temporary disk use is about the folder's size per zip, freed at Home or quit. Instrumented by tests with a 1 GB sparse file (S1) and a 500 MB folder measured in QA (build rate).

**Trust boundary and validation.** Outside inputs: the phone's file ids, upload bodies, the policy request body, the desktop's chosen paths. Paths are accepted only on loopback routes (`require_loopback`, answered 403 `desktop-only` otherwise), resolved with `Path.resolve()` once and stored; a phone names items by `file_id`, never by path. The new routes are not added to `LAN_ALLOWED_ROUTES` (default-deny stays); `specs/lan-access/SPEC.md` needs no change. The upload policy is enforced in an app-level middleware that runs before the body is read (a route cannot, because FastAPI reads the body first) and again in the service that stores uploads, not only by hiding the controls. A symlink inside a shared folder is skipped (never followed), so a folder cannot expose a file outside it; a symlink the user picks directly as a file resolves to its target, because the user chose it. `source_display` (the PC's folder path) goes only to loopback snapshots. Names in `Content-Disposition` keep the existing escaping.

**Compatibility, rollout and rollback.** Everything is additive: existing routes keep their paths and meaning, old phone pages ignore `uploads_allowed` and `state` (they keep showing the Upload card and a Download button; a refused upload shows their existing generic error, a download of a preparing item waits). No data migration; the new preference key is read with a default. Receive files, Send files and USB transfer are untouched. Rollback: revert the commit; the preference key is ignored. The SDD-001 duplicate rule for zip bytes changes as described in Design; its scenarios `same name and same hash` still hold for files.

#### Autonomy boundary

After approval the agent works alone inside the files listed in Architecture: tests, code, fixtures, the exported frames. It stops and asks before it: edits `specs/`, `wireframes/` or SDD-001/SDD-002 pages, changes any file outside the Architecture plan, deletes or rewrites anything outside the session staging folder, runs against the user's real Documents or Pictures folders (QA uses temporary folders only), or finds the approved behaviour contradictory or impossible. Sensitive code a person should read in the final diff: the path handling and `_wipe_transfer_staging` (it deletes folders) and the upload-policy check.

#### Out of scope and recorded assumptions

Out of scope: removing or merging Receive files, Send files or their Home tiles; relative-path preservation for single phone uploads and direct-to-Documents saving (Auto-download covers it); a Clear or Remove for ready rows; compressing zips; resuming interrupted downloads; per-device permissions; password-protecting uploads (the network passcode already exists); changing the phone-side Download all into a streamed zip.

Recorded assumptions: (1) the PC's original path stays valid for the session; if it does not, S9 applies. (2) A file modified while it is being downloaded can produce a short download; not detected. (3) One build at a time is enough for a single user's folders. (4) Stored zips are acceptable because the content is mostly photos and video. (5) Wait cap 120 s and Retry-After 5 s are proposed values and become approved with the proposal. (6) If Q1–Q3 are left unanswered, the recommended option applies.

#### Traceability

| Design frame or path | Scenario | Planned verification | Test and code |
|---|---|---|---|
| `Transfers / default`, `Phone / default` | S1, S2, S6, S14 | Unit: in-place item, duplicate rules. Integration: download bytes, mtime. UI test | `tests/integration/test_transfers_in_place_api.py` (S1 bytes and mtime, 1 GB sparse add, duplicates, S14 copy); `tests/unit/test_transfer_session.py`, `test_transfer_zip_domain.py`; vitest `transfer-state.test.ts`; Playwright `transfers-in-place-*.spec.ts`. Code: `application/transfer_session.py`, `bootstrap/services/lan_sessions.py` |
| `Transfers / info open` | S18 | UI test: button toggles the popover, Escape and outside click close it, QR width | `web/e2e/transfers-frames-desktop.spec.ts` |
| `Transfers / zip preparing`, `Phone / zip preparing` | S3, S4, S11 (F4), S13, S16 | Unit: zip job states. Integration: wait, 503, Download all. UI test | `tests/integration/test_transfers_in_place_api.py` (S3, S4 wait, S11 fake clock, S13, S16, one deadline for Download all); `tests/unit/test_prepare_transfer_zip.py`, `test_zip_writer_progress.py`. Code: `application/transfer_zip.py`, `routes/lan.py` |
| `Transfers / uploads off`, `Phone / uploads off`, `Phone / upload refused` | S5, S7, S8 (F3), S15 | Unit: policy. Integration: 403 and persistence. UI test | `tests/integration/test_transfers_in_place_api.py` (403 before the body is read, persistence, invalid policy 400); `tests/unit/test_transfer_upload_settings.py`, `test_json_user_preferences.py`; vitest `transfer-upload-policy.test.ts`. Code: `adapters/inbound/web/app.py`, `application/transfer_upload_settings.py` |
| `Transfers / item problems`, `Phone / item unavailable` | S9 (F1), S10 (F2) | Unit: failure mapping. Integration: 410, Remove, Retry. UI test | `tests/integration/test_transfers_in_place_api.py` (410, Remove and Retry guards, no_space and zip_failed details loopback only). Code: `domain/transfer_session.py`, `bootstrap/services/snapshots.py` |
| (no frame: backend) | S12, S17 | Integration: session end, original untouched | `tests/integration/test_transfers_in_place_api.py` (gated running build is cancelled, staging gone, original unchanged); `tests/unit/test_transfer_auto_save.py`, `tests/integration/test_transfer_save_once_api.py` (S17). Code: `bootstrap/services/lan_sessions.py`, `application/transfer_zip.py` |

## Architecture

> status: approved

### At a glance

```mermaid
flowchart LR
  classDef ex fill:#dbeafe,stroke:#3b82f6
  classDef new fill:#dcfce7,stroke:#22c55e
  classDef chg fill:#fef3c7,stroke:#f59e0b
  UI[Desktop and phone UI]:::chg --> R[routes/lan.py]:::chg
  R --> S[LanSessionMixin]:::chg
  S --> I[StageTransferItem]:::chg
  S --> Z[PrepareTransferZip]:::new
  S --> U[TransferUploadSettings]:::new
  I --> D[domain: item, state, policy]:::new
  Z --> A[ArchiveWriterPort]:::chg
  U --> P[UserPreferencesPort]:::chg
```

Figure: blue existing, green new, amber changed.

| Change | Path |
|---|---|
| Create | `domain/transfer_upload_policy.py`, `domain/transfer_zip.py`, `application/transfer_zip.py`, `application/transfer_upload_settings.py` |
| Modify | transfer domain and application, archive-writer, file-system and preferences ports, `bootstrap/services/`, `adapters/inbound/web/app.py`, `routes/lan.py`, `models.py`, `static/{transfer,index}.html`, `web/src/lan.ts` |

Tests: unit, integration, vitest, Playwright.

### Detailed report

#### Interfaces and ownership

```python
# domain/transfer_upload_policy.py (new)
class TransferUploadPolicy(StrEnum):
	PC_ONLY = "pc_only"
	ANYONE_WITH_QR = "anyone_with_qr"
	def allows(self, origin: TransferOrigin) -> bool: ...
class TransferUploadsDisabledError(Exception): ...

# domain/transfer_zip.py (new)
class TransferItemState(StrEnum): READY = "ready"; PREPARING = "preparing"; FAILED = "failed"
class TransferFailure(StrEnum): SOURCE_MISSING = "source_missing"; ZIP_FAILED = "zip_failed"; NO_SPACE = "no_space"
@dataclass(frozen=True, slots=True)
class TransferZipProgress: done: int; total: int
WAIT_SECONDS = 120; MAX_CONCURRENT_ZIPS = 1; MIN_FREE_MARGIN_BYTES = 64 * 1024 * 1024

# domain/transfer_session.py (modified)
@dataclass(frozen=True, slots=True)
class TransferSessionItem:
	file_id: str; display_name: str
	source_path: str          # replaces staged_path: where the bytes are read from
	owned: bool               # True: a file in session staging (deleted with the session); False: the user's file, never touched
	content_hash: str | None  # computed only on a name collision
	kind: TransferItemKind; origin: TransferOrigin
	state: TransferItemState = TransferItemState.READY
	failure: TransferFailure | None = None
	...

# ports/outbound/archive_writer.py (modified, backward compatible)
def write_stored_zip(self, destination, entries, *, skip_missing=False,
	on_progress: Callable[[int, int], None] | None = None,
	should_cancel: Callable[[], bool] | None = None) -> int: ...   # raises ZipCancelledError when cancelled

# ports/outbound/user_preferences.py (modified)
def get_transfer_upload_policy(self) -> str | None: ...
def set_transfer_upload_policy(self, value: str) -> None: ...

# application/transfer_zip.py (new)
class PrepareTransferZip:
	def start(self, item: TransferSessionItem, entries: Sequence[ArchiveEntry], destination: str) -> None: ...
	def wait_ready(self, file_id: str, timeout_s: float) -> TransferItemState: ...
	def progress_of(self, file_id: str) -> TransferZipProgress | None: ...
	def retry(self, file_id: str) -> None: ...
	def session_ended(self) -> None: ...   # cancels and deletes partial files

# application/transfer_upload_settings.py (new)
class TransferUploadSettings:
	def policy(self) -> TransferUploadPolicy: ...
	def set_policy(self, policy: TransferUploadPolicy) -> None: ...
	def require_allowed(self, origin: TransferOrigin) -> None: ...   # raises TransferUploadsDisabledError
```

Reuse: `DownloadAll`, `DiskSpacePort.free_bytes` (F2 pre-check), `TransferAutoSave`, `require_loopback`, `PROGRESS_MIN_INTERVAL_MS`.

Ownership: `PrepareTransferZip` owns zip jobs, their threads and partial files (injected `start`, clock and archive writer, like `TransferAutoSave`); `LanSessionMixin` owns the item list and its lock and replaces an item (`dataclasses.replace`) when a job reports ready or failed; `TransferUploadSettings` owns the preference; the route layer owns status codes and messages. `_wipe_transfer_staging` stays the only deleter and only removes the staging root, so an `owned=False` path can never be deleted by it. Dependencies point from adapters and bootstrap to application, never back.

#### Test approach and order

1. Domain: policy `allows`, name allocation with lazy hash, state transitions. 2. `PrepareTransferZip` with a fake writer: progress, failure mapping (F2), cancel on session end, one at a time, wait with a fake clock (S3, S4, S10, S11). 3. `StageTransferItem` in place with a fake filesystem: no copy and no hash on add; collision hashing (S1, S2). 4. Integration (TestClient): upload policy 403 before the body is read, persistence, 410, 503, Remove and Retry guards, session end leaves an original and its mtime (S5, S8, S9, S12, S15). 5. Web logic (vitest): row states, the phone's poll rate, the control. 6. Playwright: each frame state against its exported frame. Existing transfer tests keep passing; those that assert `staged_path` or the zip-in-request behaviour change with the model.

#### Differences from the design

Recorded at the Verify step; the first bullet and the file list were accepted in Approvals (rows 2 and 4).

- The upload refusal is an app-level middleware (`transfer_uploads_policy` in `adapters/inbound/web/app.py`) and again a check in the service; the Spec and the file list above now say so.
- Added fields and members: `TransferSessionItem.folder_path`, `file_count`, `total_bytes`; `TransferItemState.UNAVAILABLE` (computed, never stored); row fields `failure_detail` (loopback only), `file_count` and `total_bytes` (loopback, PC folder zips only); `FileSystemPort.list_folder_regular_files`; `PrepareTransferZip.wait_all_ready`; `TransferAutoSave.saved_path_if_current`.
- Phone folder uploads are zipped from `staging/<id>.parts/`; session end waits up to 5 s for a running build to stop.
- SDD-002's `application/transfer_auto_save.py` changed (S17): a required `exists` argument, the save-once rule, `_saved` cleared at session start and end. `core.py` wires it.
- Files outside the plan's list: `app.py`, `shell-misc.css`, `web/src/{transfer-poll,transfer-row-parts,transfer-state,transfer-upload-policy}.ts` and the other restyled web files, `tests/conftest.py` with `tests/_isolation.py` (every test now runs with a temporary `HOME`, and a guard fails the run if a test writes into the real `~/Documents/SpaceMaker`), and `web/e2e/transfers-desktop.spec.ts` (a flaky wait fixed). The conftest change needs your acceptance (see Verify).
- Desktop page: a 5 s poll while Transfers is open and holds a PC item, and a refresh after a 404 on save, so a moved file shows as such (S9).
- Differences from the frames that remain: the app's accent blue (the frames use another blue; the user chose to keep the app's blue) and browser-mode differences (no Open pill and no Choose folder… outside the desktop shell, by SDD-002's design). The Download all button was drawn into the four desktop frames at Verify.

## Build

> status: done

### At a glance

Built test-first on 2026-12-08 over base commit `1ad7bf5` (nothing committed; all work is in the working tree), then a first fix round, a restyle to the approved frames (the user's request), a second QA and review and a second fix round. Final gate `uv run task checks -- --skip-audit` exit 0 (run by the main agent): ruff, ty, pytest 1744, web (Biome, tsc, vitest 349). Playwright `npm run test:ui` 44 pass. SDD-002's `TransferAutoSave` changed (S17, Approvals row 4).

### Detailed report

#### How to run

Start a throwaway server with its own data folder, then open it in a browser:

```bash
export SPACEMAKER_TOOLS_DIR="$(mktemp -d)"; export HOME="$(mktemp -d)"; uv run spacemaker --server-only --port 8765
```

Open `http://127.0.0.1:8765`, choose the **Transfers** tile on Home, press **Start**. The desktop page is the loopback address; a "phone" is any request that comes from this machine's LAN address: open the phone URL shown under the QR code (for example `http://192.168.x.y:8765/transfer?t=...`) in a second browser tab or window, or call the routes in the Spec with `curl` using that URL. Use synthetic files in a temporary folder only (the Add menu has **Files…** and **Folder…** dialogs; if a native dialog cannot be driven, use `POST /api/transfer/add` on the loopback address with the JSON body `{"paths": ["/tmp/x/report.pdf", "/tmp/x/vacation"]}`). Auto-download writes phone uploads into the save folder: set the save folder to a temporary folder first (`PUT /api/transfer/save-settings {"folder": "/tmp/x/save"}`). Browser mode has no Open pill and no Choose folder… (desktop shell only).

#### What was built

Python: `domain/transfer_upload_policy.py`, `domain/transfer_zip.py`, `application/transfer_zip.py`, `application/transfer_upload_settings.py`; changed `domain/transfer_session.py`, `application/transfer_session.py`, `application/transfer_auto_save.py`, the archive-writer, file-system and preferences ports with their adapters, `bootstrap/services/{core,lan_sessions,snapshots}.py`, `adapters/inbound/web/{app,models}.py`, `routes/lan.py`. Web: `web/src/{transfer-state,transfer-upload-policy,transfer-row-parts,transfer-poll}.ts` (new), `lan.ts`, `transfer-phone.ts`, `transfer-message.ts`, `transfer-save-settings.ts`, `transfer-save-progress.ts`, `types.ts`, `static/{index,transfer}.html`, `shell-misc.css` and the rebuilt `static/js/`. Tests: new unit and integration files for each part, `tests/_isolation.py` with `tests/conftest.py`, vitest files, and Playwright specs `transfers-in-place-*.spec.ts` and `transfers-frames-*.spec.ts`. Additions beyond the approved plan are listed in Architecture, "Differences from the design".

#### Checks run on this build

- Final (main agent, 2026-12-08): `uv run task checks -- --skip-audit` exit 0, pytest 1744, vitest 349 (27 files); `npm run test:ui` 44 passed; `git status` unchanged by the gate; `~/Documents/SpaceMaker` unchanged by the test run (it held only the user's four original files). The audit step (pip-audit, npm audit) was skipped. Biome reports 28 warnings and 0 errors; an unused `catch (e)` at `transfer.html:411` pre-dates this work.
- Test isolation: before the fix, every full pytest run wrote `notes.txt` and `report.pdf` (and renamed copies) into the real `~/Documents/SpaceMaker` (1274 files accumulated and were moved to the trash). `tests/conftest.py` now runs every test with a temporary `HOME`; a guard fails the session if the real folder changes.
- The flaky `notes (2).txt` test: it came from SDD-002 behaviour (an explicit Download after a finished auto-save wrote a second copy), now removed by S17; 100 runs with 0 failures.
- A flaky existing Playwright wait (`transfers-desktop.spec.ts`) was fixed: 4 of 300 runs failed before, 0 of 500 after.
- Zip build speed was measured only on tmpfs with zeros (about 2,300 MB/s); the 50 MB/s floor on a real disk and the 2 GB memory budget were not measured. The 10,000-file add takes about 45 ms.
- Playwright specs use mocked responses and check structure, not pixels; two QA rounds drove the real server.

## Verify

> status: done

### At a glance

**QA, round 2 (black box, real server and browser, after the restyle):** Result: All nine frames are reproduced closely on the running app (copy, order, badges, buttons, light and dark), and S1–S5, S8–S10, S13–S16 behave as specified, including the new "second Download returns the same saved file" rule. Defects found: the PC desktop row never turns into "File moved or deleted" on its own, and after a failed Download (404), which breaks S9 as specified (Q1); a saved phone row shows a download arrow instead of the "Open" pill (Q2); and a few small visual differences from the frames.

**Code review, round 2 (read-only):** NEEDS WORK. The documented gate is red at the current revision (ruff fails on the new `tests/conftest.py`), the Build and Verify records still claim a green gate and "SDD-002 behaviour is unchanged", and the SDD-002 save-once fix still lets a duplicate copy through in a narrow race. Behaviour, security invariants and the restyle are otherwise largely sound.

**After the second fix round (no third review was run):** the gate is green again (pytest 1744, vitest 349, Playwright 44, run by the main agent). Fixed with a failing test first: G10 lint, G12 save-once race, G13 the Saved badge follows file existence, G14 leak guard made robust, G15 phone banner clears, Q1 the PC row flips within 5 s or after a failed save, Q4 hint on one line, Q6 phone spacing, Q7 focus after Escape, and the QR image re-fetch. The records are updated (S17, Build, Architecture differences).

**Decided by the user on 2026-12-08 ("Accept; take defaults", see Approvals):**

1. **Frame differences that remain.** The desktop "Download all" button is not in any frame (S13 needs it); the app's accent blue differs from the frames' blue, and the accent text on white is about 4.2:1 contrast (below 4.5:1 for small text). Decision: keep the button, redraw the four desktop frames with it (done, hash re-recorded), keep the app's blue and the contrast as is.
2. **Edited PC file.** Pressing Download again returns the first saved copy even if the PC file changed since. Decision: accepted as is.
3. **Open on a deleted saved file.** The row stops saying Saved, but a stale Open click still raises a file-not-found error. Decision: accepted as is.
4. **Outside the plan.** `tests/conftest.py` now redirects `HOME` for every test and fails the run if a test writes into the real `~/Documents/SpaceMaker`. Decision: accepted.

**Not run:** S11 (F4) in the real app, S12 and the no-space text in QA (covered by integration tests), zip speed on a real disk, the desktop shell (Open pill, Choose folder…), the Escape focus return and the new 5 s poll in a real browser (covered by Playwright on a mock).

**Gate:** Accepted 2026-12-08 (see Approvals).

### Detailed report

#### Receipts

| Role | Model and host | Revision | Dispatch | Inputs | Status |
|---|---|---|---|---|---|
| QA tester | general-purpose subagent, Claude desktop; model not recorded | working tree over `1ad7bf5` before the fix round | fresh subagent, no parent context; black-box by instruction only (the host did not stop it reading the repository) | persona and context files, Design and Spec tabs, Build "How to run", exported frames, design file | completed; evidence in `assets/transfers-in-place/qa/` |
| Code reviewer | `code-reviewer` subagent, Claude desktop; model not recorded | same | fresh subagent, read-only tools (it could not edit); did not see QA's result | whole page, `git diff HEAD`, untracked files, frames | completed; it ran the gate once and the page lint |

Tool traces of the reads were not available; the reports show the files they cite.

#### QA results

Evidence: `assets/transfers-in-place/qa/evidence/` (one file per scenario) and `qa/shots/` (screenshots). Matches: S1 to S10 and S12 to S16, including F1, F2 and F3, plus extra probes E1 (symlinks) and E3 (queued builds). Not run: S11. Differs: the design frames (Q1 to Q3). Measured: 1 GB sparse add 33 ms, 118-file zip with `testzip` OK, 500 MB folder zip 0.23 s on tmpfs, 10,000-file add 270 ms (before the walk was rewritten), a 1000-file phone folder upload received in 1.05 s and zipped by 1.31 s.

| ID | Label | Severity | Disposition |
|---|---|---|---|
| Q1 | implementation (may be requirement) | medium | **Escalate** (decision 2): the frames show a restructured header and settings card |
| Q2 | implementation | low | **Fix** for the captions (with G3); the "Not downloaded" badge goes with decision 2 |
| Q3 | implementation (may be requirement) | low | **Escalate** (decision 2) |
| Q4 | implementation | low | **Fix**: `test_given_pc_text_message_when_listed_on_loopback_then_no_source_display` |
| Q5 | requirement | low | **Decline**: S2 compares with the same-name item as written; the case (a new file equal to a `(2)` copy) adds a third copy. Residual: a possible duplicate the user can remove by hand |
| Q6 | requirement | low | **Decline**: adding a nonexistent path answers 200 with no row, as before this feature; the Spec defines no failure for it |
| Q7 | implementation | low | **No change**: matches today's session-ended answers |
| Q8 | implementation | low | **Fix**: one `os.scandir` pass; 10,000 files now about 45 ms |
| Q9 | implementation | low | **Decline**: a stale add request finishing after the session ended adds nothing to a new session; residual: a 200 for a request that did nothing useful |

#### Code review results

| ID | Label | Severity | Disposition and test |
|---|---|---|---|
| G1 | requirement | medium | **Escalate** (decision 1). A drift test for the guarded paths was not added; the path set is `/api/transfer` and `/api/transfer/text` |
| G2 | implementation | medium | **Fix**: `test_given_running_build_phone_upload_and_pc_file_when_home_then_build_cancelled_staging_gone_original_untouched`. It passed on the existing code (production already cancelled correctly); it fails if `session_ended` stops setting the cancel flag (checked by temporarily removing it) |
| G3 | implementation | medium | **Fix**: vitest `desktopRowView` folder caption tests; backend test for loopback `file_count` and `total_bytes` |
| G4 | implementation | low | **Fix**: `test_given_folder_of_10000_files_when_added_then_row_appears_under_300ms` (the timing assertion also passed on the old code; the test failed on the new `file_count` check) |
| G5 | implementation | low | **Fix**: phone rows no longer carry `failure_detail`; `needed_bytes` removed |
| G6 | implementation | low | **Fix**: policy values `5` and `null` give 400 `invalid policy` |
| G7 | implementation | low | **Fix**: `test_given_queued_and_running_jobs_when_session_ended_then_partials_are_deleted_through_the_filesystem_port` |
| G8 | implementation | low | **Fix**: `test_given_first_zip_ready_at_100s_and_second_never_when_download_all_then_503_at_120s_total` |
| G9 | implementation (records) | low | **Fix**: traceability filled; the flaky tests made deterministic; cause recorded in Build |
| H1 | hypothesis | not scored | **Decline** for now: 120 s holds are sync routes in the default thread pool; the current page disables Download while preparing, so only old phone pages could pile up holds. Not shown to exhaust the pool |
| H2 | hypothesis | not scored | **Decline**: a user file dated before 1980 fails the zip as before this feature |
| H3 | hypothesis | not scored | **Fix**: it was a real race; two barrier tests failed before the fix |

Reviewer's cleared concerns: no code path writes, moves, renames or deletes a user's original; the policy check runs before the body is read on both phone routes; the new routes are loopback only and absent from `LAN_ALLOWED_ROUTES`; `source_display` never reaches a phone; symlinks are skipped; all dynamic text uses `textContent`.

#### Checks run on this page

2026-12-08: after the fix round the gate (`uv run task checks -- --skip-audit`) and `npm run test:ui` pass as stated in Build. The page lint is run before each stop. The reviewers did not re-run after the fixes, so the fixes are checked only by their tests and the gate, not by a second review.
#### Second round (after the restyle and the save-once fix)

Receipts: QA tester (general-purpose subagent, fresh, black-box by instruction only; it ran the real server in a sandbox with its own `HOME`; evidence in `assets/transfers-in-place/qa2/`) and code reviewer (`code-reviewer` subagent, fresh, read-only; it received the page with the first-round findings and the Approvals). Both completed; model names were not recorded and no tool traces were available.

QA round 2 matched all nine frames and S1–S5, S8–S10, S13–S16 and the save-once rule; not run: S11, S12, the no-space text, the build rate.

| ID | Label | Severity | Disposition |
|---|---|---|---|
| Q1 | implementation | medium | **Fix**: `web/src/transfer-poll.ts`; Playwright shows the row flipping within 7 s and after a 404 on save and save-all |
| Q2 | implementation | medium | **Decline**: browser mode has no Open pill by SDD-002's design (the desktop shell shows it); residual: not seen in the shell |
| Q3 | requirement | low | **Escalate** (decision 1) |
| Q4 | implementation | low | **Fix** for the hint wrap (Playwright test); the other copy differences are browser-mode or the frames omit the app header |
| Q5 | requirement | low | **Escalate** (decision 1) |
| Q6 | implementation | low | **Fix**, best effort: offsets reduced from 11–16 px to about 1–4 px (author's pixel comparison, `figcraft compare` not re-run) |
| Q7 | implementation | low | **Fix**: Escape returns focus to Add (vitest and Playwright) |
| QR re-fetch | implementation | low | **Fix**: the QR loads once per session (Playwright counts requests) |
| Zip entry names carry no top folder | requirement | low | **Decline**: existing behaviour of the zip writer; S3 says paths match the folder tree and was read either way |

| ID | Label | Severity | Disposition |
|---|---|---|---|
| G10 | implementation | high | **Fix**: ruff clean; gate green |
| G11 | implementation (records) | medium | **Fix**: Build, Architecture differences and this tab rewritten |
| G12 | implementation | medium | **Fix**: `test_given_auto_save_finishing_between_check_and_enqueue_when_explicit_save_then_one_copy` failed first with two copies |
| G13 | requirement | medium | **Partly fixed, partly escalated**: S17 added to the Spec; the Saved badge follows existence (two tests failed first); the edited-PC-file case is decision 2 |
| G14 | implementation | low | **Fix**: `tests/_isolation.py` with six tests (the old helper could not be run against them; the old code's `FileNotFoundError` on a dangling symlink was confirmed) |
| G15 | implementation | low | **Fix**: Playwright test fails without the fix |
| G16 | implementation (records) | low | **Escalate** (decision 4) |
| G17 | implementation | low | **Decline**: Playwright checks structure on a mock; two QA rounds compared the real pages with the frames; residual: no pixel test |
| G18 | requirement | low | **Escalate** (decision 1) |
| H1, H4 | hypothesis | not scored | H4 confirmed by QA (QR re-fetch) and fixed; H1 (120 s holds in the thread pool) still open, see the first round |

#### Checks run on this page

The page lint (`md_view.py --check`) is run before each stop. After the second fix round the gate and Playwright were run by the main agent only; the reviewers did not re-check the fixes.

## Approvals

> status: done

### At a glance

One approval covers the proposal (SDD 2).

### Detailed report

| Gate | Date | Approved content | The user's words |
|---|---|---|---|
| Proposal (Design, Spec, Architecture) | 2026-12-08 | Frames exported to `assets/transfers-in-place/design/`, design file sha256 `8f804d321935` at the proposal approval, re-recorded as `3293f328a90d` on 2026-12-08 after the four desktop frames gained the Download all button (decision 1 of the Verify step); Q1–Q3 answered with the recommendations | "accept open question recommendations. from the previous first message, i saw the designs, designs approved. so approved, let's go ahead" |
| Amendment G1: Spec trust boundary names the app-level middleware; Architecture lists `app.py` | 2026-12-08 | The two edited sentences above | "1) accept" |
| Decision on Q1 and Q3: restyle the desktop and phone pages to the approved frames (a second build round, Verify budget extended by the user) | 2026-12-08 | The delivered pages are restyled to match the nine frames; no frame changes | "let's 'Restyle to frames' so our final design truly matches the specification design" |
| Fix the duplicate save after Auto-download (SDD-002 behaviour) with a subagent | 2026-12-08 | An explicit save of an item that was already saved returns the existing file instead of writing `name (2)` | "what is this? let's try to spawn a subagent to fix it pls" |
| Handover accepted with the defaults for decisions 1 to 4 (keep Download all and redraw the four desktop frames; keep the app's blue; edited PC file returns the first copy; Open on a deleted file as is; the test-isolation change accepted) | 2026-12-08 | Frames re-exported to `assets/transfers-in-place/design/`, design file sha256 `3293f328a90d`; the proposal merged into `sdd/design.figcraft` | "Accept; take defaults" |
| Small change after the handover: QR 15% larger (116 to 133 px) and the explanation behind an info button (S18); no full SDD round | 2026-12-08 | Design file edited and frames re-exported, sha256 `5b22cc55ccd7`; app updated to match | "increase 15% the size of the QR code … move the outlined text into an info button … we don't need the whole sdd workflow for this small change" |
| Second small change: QR 20 percent larger again (160 px), info button at the QR top right, URL and Copy inside the info popover; design first, then code | 2026-12-08 | Design file edited, frames re-exported, sha256 `5b22cc55ccd7` | "let's do a quick simple redesign of the transfer top part … we MUST make the design changes first in the figcraft file" |
| Third small change: QR 15 percent larger (184 px) and the heading moved below it; design first, then code | 2026-12-08 | Design file edited, frames re-exported, sha256 `5b22cc55ccd7` | "please make the QR code image 15% bigger, then move the text outlined in the screenshot below it and adjust spacing" |
