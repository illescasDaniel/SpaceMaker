---
sdd-id: SDD-002
sdd-summary: Auto-download items from other devices, a save folder for every download, and open-saved-file buttons
sdd-status: in-progress
sdd-updated: 2026-12-05
sdd-covers: []
---

# Auto-download and save folder

## Design

> status: approved

### At a glance

The transfers screen gets two settings above the **Add** button: an **Auto-download** switch (on by default) and a **Save folder** (default `~/Documents/SpaceMaker`). Items added by another device are saved to the save folder as they arrive. The save folder is used by every Download, so a manual click saves there too. When an item is saved, its Download button turns into an eye button that opens the saved file. Each item being saved shows a progress bar under it. An **Open folder** button next to the save folder field opens the save folder in the file manager.

<svg class="dg" viewBox="0 0 640 210" role="img" aria-label="Flow: item from another device, auto-download check, save to the save folder, progress bar, eye button to open, with failure F1">
  <defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto"><path class="ar" d="M0 0L10 5L0 10z"/></marker></defs>
  <rect class="n ex" x="10" y="40" width="140" height="56" rx="8"/><text class="h" x="80" y="68" text-anchor="middle">Other device adds</text><text class="t" x="80" y="84" text-anchor="middle">an item</text>
  <rect class="n new" x="190" y="40" width="130" height="56" rx="8"/><text class="h" x="255" y="68" text-anchor="middle">Auto-download</text><text class="t" x="255" y="84" text-anchor="middle">switch on?</text>
  <rect class="n new" x="360" y="40" width="130" height="56" rx="8"/><text class="h" x="425" y="68" text-anchor="middle">Save to folder</text><text class="t" x="425" y="84" text-anchor="middle">progress bar</text>
  <rect class="n new" x="520" y="40" width="110" height="56" rx="8"/><text class="h" x="575" y="68" text-anchor="middle">Eye opens</text><text class="t" x="575" y="84" text-anchor="middle">the file</text>
  <path class="ln" d="M150 68H190" marker-end="url(#arr)"/><path class="ln" d="M320 68H360" marker-end="url(#arr)"/><path class="ln" d="M490 68H520" marker-end="url(#arr)"/>
  <rect class="fr" x="190" y="170" width="300" height="28" rx="6"/><text class="t" x="340" y="188" text-anchor="middle">F1 · folder not writable: nothing saved, retry offered</text>
  <path class="ln" d="M425 96V170" stroke-dasharray="4 3"/>
</svg>

Text equivalent: an item from another device is checked against the auto-download switch. If it is on, the item is saved to the save folder with a progress bar under it; when the save finishes, the Download button becomes an eye button that opens the saved file. Failure F1: the folder cannot be written, so nothing is saved and the item offers a retry.

| Path | What the user sees |
|---|---|
| Auto-download on, phone sends `holiday.jpg` | The item appears with a progress bar, then an eye button; the file is in the save folder |
| Auto-download off | The item shows a Download button; nothing is written until it is pressed |
| Download on an item from this PC | The file goes to the save folder; the button becomes an eye |
| Choose folder… | The native folder dialog opens; the new path applies to every later download |
| Switch turned on with items waiting | Dialog: "Download received content now?" with Yes and No |
| F1 · folder not writable | Banner with "Choose folder…", the item shows "Not saved" with a retry button |

**Proposed decisions**

- **Other devices:** an item is "from another device" when its origin is not this PC. Today that is the phones; the rule does not name them, so a future source is covered too. Items from this PC are never saved automatically.
- **Switch:** on by default (Q1). Its state is remembered in preferences (Q3). It sits above the Add button, with the label "Auto-download".
- **Save folder:** one folder for all downloads: automatic saves, Download on any item, and Download all. The default is `~/Documents/SpaceMaker`. The field can be edited and "Choose folder…" opens the folder dialog. "Use default" restores the default. The **Open folder** button next to the field opens the save folder in the desktop file manager. It opens the folder only, never a file; browser-only mode hides it.
- **Waiting items:** turning the switch on with items from other devices waiting shows the dialog (Q2). "Yes" downloads them all now, "No" leaves them; the switch stays on either way. The dialog never appears when nothing is waiting.
- **Eye button:** replaces the Download button once an item is saved. It opens the saved file with the desktop's default app. The user decides whether to click it, so no file type is blocked (Q5). Save and open are desktop-only: browser-only mode keeps the Download button.
- **Progress bar:** appears under the item while it is being saved, manual or automatic. It shows bytes and percent. Queued items show a grey bar at 0%.
- **Cancel:** the x button on a running save stops it, removes the partial file and gives back the Download button.
- **Size:** no limit (Q4). A user who does not want automatic downloads turns the switch off.
- **Session list:** unchanged. Every item stays in the list whether or not it was saved.
- **Names:** the existing save helper picks a unique name and never overwrites a file.
- **Phone page:** no change in this feature (wireframe 8). Phones have no switch, no save folder and no eye: the files are on the PC, and the phone cannot open them. The phone page is a shared bucket: anyone on the network can upload and download. Download on a phone always saves to that phone, for every item, including items the phone sent. The phone never shows "Saved on computer" (Q6).

<details class="questions" open>
<summary>Q5, answered in chat (2026-12-05)</summary>

**Q5 answer.** The user clicks the eye button and is responsible for what it opens. No file type is blocked: the eye opens any saved file with the desktop's default app.

</details>

<details class="questions" open>
<summary>Q6, answered in chat (2026-12-06)</summary>

**Q6 answer.** Keep wireframe 8; option B is dropped. The phone page is a shared bucket that anyone on the network can upload to and download from, so Download on a phone always saves to that phone and never shows "Saved on computer".

</details>

<details class="questions">
<summary>Answered in chat (2026-12-05)</summary>

**Q1.** On by default. **Q2.** Dialog when the switch turns on and items from other devices are waiting: "Download received content now?" Yes downloads them, No does not. **Q3.** Yes, remembered. **Q4.** No size limit; a user who does not want automatic downloads turns the switch off.

</details>

**Gate:** Design approved 2026-12-06 (see Approvals), including wireframe 8 and Q6.

### Detailed report

#### Current system

Source-backed:

- Phone uploads enter `handle_transfer_upload_file` (`src/spacemaker/bootstrap/services/lan_sessions.py:352`), which stages the file and appends it to the session list. Folder uploads (`:384`) and messages (`add_transfer_text`, `:253`) use the same list.
- The desktop Download copies a staged item into `self._documents_receive_root` through `save_transfer_item_to_documents` (`lan_sessions.py:223`). The root is fixed to the default; there is no save-folder preference for transfers.
- Download all copies into the same root through `save_transfer_all_to_documents` (`lan_sessions.py:308`).
- The save service (`src/spacemaker/application/transfer_session.py:52`) picks a unique name. It has no progress callback, so a progress bar needs one.
- The default root is `default_documents_receive_root()` (`src/spacemaker/bootstrap/paths.py:25`), that is `~/Documents/SpaceMaker`.
- A custom folder exists for USB transfers (`src/spacemaker/bootstrap/services/core.py`, `usb_transfer_destination`) with a folder dialog in `src/spacemaker/adapters/inbound/desktop_api.py`. It is a separate preference and is not reused.

Unknown: whether the desktop transfers screen already has a folder-row component, and whether the eye button can reuse an existing "open file" call. Both are unchecked in `web/src/` and `desktop_api.py`.

#### Full wireframes

Seven desktop screens, all 880 px wide; one phone screen follows (8, 400 px wide), generated from `sdd/assets/auto-download/*.html`. Each one shows a state the feature changes.

**1. Switch on, mixed list.** The settings block sits above Add. Saved items show the eye, items from this PC show Download, and a text item keeps Copy and Show full text.

![Switch on: settings above Add, saved items show the eye, PC items show Download](assets/auto-download/wf-1-idle.png)

**2. Switch off.** Phone items wait with a Download button until pressed.

![Switch off: nothing is saved until Download is pressed](assets/auto-download/wf-2-switch-off.png)

**3. Switch turned on with items waiting (Q2).** The dialog asks whether to download the waiting items from other devices now; items from this PC are not included.

![Dialog: Download received content now? Yes or No](assets/auto-download/wf-3-enable-dialog.png)

**4. Downloads in progress.** A progress bar sits under each item being saved: a manual download at 30%, an automatic one at 62%, and a queued item at 0%. A saved file shows the eye.

![Progress bars under items being saved; saved items show the eye](assets/auto-download/wf-4-progress.png)

**5. Save folder.** The folder field is editable, "Choose folder…" opens the native dialog, and the note says the folder applies to every download.

![Save folder field, Choose folder dialog, and the note that it applies to every download](assets/auto-download/wf-5-folder.png)

**6. Errors.** F1 (folder not writable) shows a banner and a retry on the item; F2 (no disk space) stops at 44%, removes the partial file and offers a retry; F3 (the eye cannot open the file) shows a toast with "Open folder".

![Errors: F1 folder not writable, F2 not enough disk space, F3 cannot open](assets/auto-download/wf-6-errors.png)

**7. Open save folder.** The Open folder button sits next to Choose folder…; a note says it opens the folder only, never a file.

![Open folder button next to the save folder field, with its note](assets/auto-download/wf-7-open-folder.png)

**8. Phone page, current (no change).** The phone's session list as it is today: PC items and the phone's own items keep the Download button; text rows keep Copy and Show full text. This is the design's proposal.

![Phone page, current: Download on every file, Copy and Show full text on text rows](assets/auto-download/wf-8-phone-current.png)
#### Failure paths

| ID | Trigger | Result for the user | Stored |
|---|---|---|---|
| F1 | Save folder missing or not writable | Banner; the item shows "Not saved: folder not writable" with a retry | No |
| F2 | Disk full during a save | The save stops at its current percent; partial file removed; "Not enough disk space" with retry | No |
| F3 | The eye cannot open the file (moved, deleted, or no app) | Toast "Could not open …" with "Open folder" | Yes |
| F4 | "Choose folder…" cancelled | No change | — |
| F5 | Session ends while a save runs | The running save finishes; no new save starts | Yes |
| F6 | The x (cancel) is pressed on a running save | Save stops, partial file removed, Download button comes back | No |
| F7 | Switch turned off while items are queued | Queued items stop; a save already running finishes | Partly |
| F8 | Open folder pressed and the save folder is missing | Toast "Save folder not found" with "Choose folder…" | No |

#### Alternatives and reuse

| Option | Trade-off |
|---|---|
| Switch on the list items, progress and eye as described (proposed) | Matches the requests; needs a progress callback in the save service |
| Keep Download as text and add the eye next to it | Simpler, but the request was to swap the button |
| Open files in the browser instead of the OS app | Works in browser-only mode, but opens received files inside the page; rejected |

Reuse: `save_transfer_item_to_documents` and `save_transfer_all_to_documents` (write path), `default_documents_receive_root()`, the folder dialog pattern in `desktop_api.py`, and the progress look of existing bars (where present).

#### Trust boundary

Files and text from other devices are untrusted input from the LAN. Saving writes them as data only. The eye button is the only action that runs anything, and Q5 decides how it treats program and script types. Names pass through the existing staging and save helpers. The save folder is chosen by the desktop user.

#### Checks run on this page

- Source references checked against `src/spacemaker/` on 2026-12-05.
- Seven desktop wireframes (880 px) and one phone wireframe (400 px, 8) generated and rendered with `wire_png.py` (Firefox). Wireframe 7 and the phone wireframe were added after design approval.
- Not checked: whether `web/src/` has a folder-row component; whether the desktop API can open a file with the default app; whether browser-only mode can download at all today.

## Spec

> status: approved

### At a glance

The five decisions, with proposed values (approved only with this gate):

- **Success:** with the switch on, an item from another device is saved to the save folder and shows the eye when done. Every download (manual, Download all, automatic) writes to the same folder.
- **Failure handling:** every failure F1 to F8 has a scenario (see the traceability table); a failed save never leaves a partial file behind.
- **Budget:** at most 2 saves run at once; the rest wait as queued at 0%. Copy in 1 MiB chunks, no size limit (Q4). The progress bar updates at most every 250 ms.
- **Trust boundary:** items from this PC are never saved automatically. Received files and names are data; names go through the existing save helper, and the eye opens only a file inside the save folder, on the user's click.
- **Compatibility and rollout:** the phone page is unchanged. Browser-only mode keeps Download and hides the eye and Open folder. Existing items and sessions are unchanged; missing settings take their defaults.

Scenarios S1 to S16 are in the report, with a traceability table. Every design path maps to at least one scenario.

**Gate:** Spec approved 2026-12-06 (see Approvals). Architecture is next.

### Detailed report

#### Five decisions

1. **Success criteria (proposed).** Auto-download starts when the upload finishes. The eye appears when the save completes. Progress shows bytes and percent and updates at most every 250 ms. The same folder rule applies to all three download paths.
2. **Failure handling.** Each failure ID F1 to F8 has a scenario below. Any save that stops (F2, F5, F6, F7) removes its partial file. Retry is offered where the design says so.
3. **Performance and resource budget (proposed).** At most 2 saves run at once. Files stream in 1 MiB chunks, so memory use stays flat for any size (Q4: no size limit). A write error with no space left is reported as F2. The progress update rate is 250 ms.
4. **Trust boundary.** Files and names from other devices are untrusted LAN input. The save writes bytes only, never runs them. The name passes through the existing staging and save helper, which picks a unique name and never overwrites (S14). The eye opens only a file whose resolved path is inside the save folder (S16), and only after the user clicks.
5. **Compatibility and rollout.** Two settings: `auto_download` (boolean, default on) and `save_folder` (text, default `~/Documents/SpaceMaker`). Key names are proposed; Architecture checks the existing settings store. Missing settings take the defaults. The phone page and the session list do not change.

#### Contracts (proposed)

- **Settings:** `auto_download` and `save_folder` through the existing settings read and write path. Changing the folder changes only later saves.
- **Progress state:** each item carries `state` (queued, saving, saved, failed, cancelled), `bytes_done` and `bytes_total`, sent with the existing state updates.
- **Open saved file (desktop only):** request with the item ID. Refused with F3 when the file is missing or outside the save folder.
- **Open folder (desktop only):** opens the save folder. Shows F8 when it is missing.

#### Scenarios

- **S1** Given auto-download is on, When a phone uploads `holiday.jpg`, Then the file is saved to the save folder, a progress bar shows under it, and the Download button becomes the eye.
- **S2** Given auto-download is off, When a phone uploads a file, Then nothing is written until the user presses Download.
- **S3** Given an item from this PC, When the user presses Download, Then it is saved to the save folder; it is never saved automatically.
- **S4** Given items from other devices are waiting, When the user turns the switch on, Then the dialog asks "Download received content now?"; Yes saves them, No leaves them and the switch stays on. With nothing waiting, no dialog appears.
- **S5** Given the user chooses a new folder, When a later download runs, Then the file goes to the new folder and earlier files stay where they are. Cancelling the dialog changes nothing (F4).
- **S6 (F1)** Given the save folder is not writable, When a save starts, Then the banner shows, the item reads "Not saved: folder not writable", and Retry saves it once the folder works.
- **S7 (F2)** Given the disk fills during a save, When the write fails, Then the save stops, the partial file is removed, and the item reads "Not enough disk space" with Retry.
- **S8 (F3)** Given the eye's file was moved or deleted, When the user clicks the eye, Then a toast reads "Could not open …" with an Open folder action.
- **S9 (F5)** Given a save is running, When the session ends, Then the running save finishes and no new save starts.
- **S10 (F6)** Given a save is running, When the user presses the cancel button, Then the save stops, the partial file is removed, and the Download button returns.
- **S11 (F7)** Given items are queued, When the switch is turned off, Then queued items stop and a running save finishes.
- **S12** Given three items are queued for auto-download, When the saves start, Then two save at once and the third shows a grey bar at 0%.
- **S13 (F8)** Given the save folder is missing, When the user presses Open folder, Then a toast reads "Save folder not found" with Choose folder…. With the folder present, the file manager opens on that folder.
- **S14** Given a file with the same name is already in the save folder, When it is saved, Then the new file gets a unique name and the old one is untouched.
- **S15** Given the app runs in a browser, When the list shows, Then the Download button stays, and there is no eye and no Open folder button.
- **S16** Given an item whose name contains path parts such as `../`, When it is saved, Then it lands inside the save folder under a safe name, and the eye refuses any path outside that folder.

#### Traceability

Planned verification says what proves each row; "actual test and code" stays pending until Build.

| Design path or state | Scenario | Planned verification | Actual test and code |
|---|---|---|---|
| Auto-download on, phone sends a file | S1 | Service test with a temp folder; UI test with mocked progress | `test_given_auto_download_on_when_phone_item_received_then_saved_to_folder` (unit); `test_given_phone_upload_and_switch_on_when_received_then_saved_to_folder` (wiring). Progress bar in UI: not tested |
| Auto-download off | S2 | Service test: no write before Download | `test_given_auto_download_off_when_phone_item_received_then_nothing_written` (unit) |
| Download on a PC item | S3 | Service test | `test_given_pc_item_when_download_pressed_then_saved_to_folder` (unit); `test_given_pc_upload_when_received_then_never_auto_saved` (wiring) |
| Switch on with items waiting | S4 | UI test: dialog answered Yes and No | `test_given_waiting_items_when_switch_on_then_save_waiting_saves_them` (unit). Dialog Yes and No in UI: not tested |
| Choose folder; F4 cancel | S5 | Service test; manual check of the native folder dialog | `test_given_custom_folder_when_download_then_file_goes_to_custom_folder` (wiring); `test_given_new_folder_when_set_then_folder_changes_and_default_restores_stored_none` (folder). Native dialog: manual, not run |
| F1 folder not writable | S6 | Service test with an unwritable folder | `test_given_failed_copy_when_folder_not_writable_then_failed_f1_and_retry_saves` (unit); `test_given_destination_not_writable_when_copy_then_folder_not_writable_error` (copier). Manual Download 409 with F1: `test_given_manual_save_fails_when_download_then_409_with_failure_id` (integration) |
| F2 disk full | S7 | Service test with a write that fails as no-space | `test_given_disk_full_when_copy_then_failed_no_space` (unit); `test_given_no_space_when_copy_then_no_space_error_and_partial_removed` (copier) |
| F3 eye cannot open | S8 | Service test with a missing file; the OS app opening is manual | `test_given_file_inside_folder_when_open_saved_then_opened`, `test_given_moved_file_when_open_saved_then_open_failed` (folder); `test_given_unknown_item_when_open_file_then_409_with_f3` (integration). Toast with Open folder action: banner in code, not tested in UI |
| F5 session ends during save | S9 | Service test | `test_given_session_ended_when_save_running_then_it_finishes_and_no_new_save_starts` (unit) |
| F6 cancel | S10 | Service test: partial removed | `test_given_running_save_when_cancel_then_cancelled_state` (unit); `test_given_cancel_when_copy_then_cancelled_and_partial_removed` (copier) |
| F7 switch off with queue | S11 | Service test | `test_given_queued_items_when_switch_off_then_queued_stop_and_return_to_waiting` (unit) |
| Two-save limit (proposed) | S12 | Service test with a fake slow writer | `test_given_three_saves_when_started_then_two_run_and_third_waits` (unit). Grey bar in UI: not tested |
| F8 folder missing | S13 | Service test; UI test for the toast | `test_given_missing_folder_when_open_folder_then_missing_error` (folder); `test_given_folder_missing_when_open_folder_then_f8` (wiring). Toast in UI: banner in code, not tested |
| Name collision | S14 | Service test | `test_given_name_in_folder_when_saved_then_uses_name_from_name_for` and `test_given_name_taken_mid_save_when_copy_then_next_free_name_is_used` (unit) |
| Browser-only mode | S15 | UI test with the desktop flag off | `web/tests/transfer-save-settings.test.ts` (Open folder hidden). Eye hidden and Download kept: code only, not tested |
| Trust boundary: names and paths | S16 | Service test with `../` names | `test_given_file_outside_folder_when_open_saved_then_refused`, `test_given_parent_traversal_when_is_inside_then_false` (folder, domain). `../` in names is refused at staging (`domain/transfer_session.py:80`), not by a save test |

#### Out of scope

- Any change to the phone page or the session list.
- Deleting or moving saved files.
- Size limits (Q4: none).
- Automatic opening of files: the user always clicks.

#### Open questions

None. Q1 to Q5 are answered (Q5: the user clicks the eye, and any saved file opens).

#### Checks run on this page

- No new source checks in this tab. The design's source references stand; Architecture checks the settings store and the staging helper.
- Lint: `md_view.py --check` run on the page (see the Approvals tab for the review cycle, if any).

## Architecture

> status: approved

### At a glance

Adds a save-folder setting, an auto-save service and two outbound ports (a chunked copier and a file opener). The phone-received-files folder (`_documents_receive_root`) is not changed: the transfers save folder is a separate setting.

- **New domain types:** the auto-save rule (origin is not this PC), save states and failure codes, and the constants: 2 saves at once, 1 MiB chunks, progress every 250 ms.
- **New outbound ports:** `TransferFileCopier` (copy with progress and cancel) and `FileOpener` (open a file or folder on the desktop).
- **Changed:** the preferences port and JSON store, the transfer save service (split out a destination helper), the upload and text hooks, core wiring, the settings and open routes, and the desktop UI.
- **Proposal review:** not run. It needs a fresh-context reviewer subagent, which was not requested in this session. Skipped as a workflow choice, not approval.

**Gate:** Architecture approved 2026-12-08 (see Approvals). Build is next; after it, QA and an independent grader run once each automatically. A re-run happens only if you ask.

### Detailed report

#### Constraints found in source

- Transfer saves and phone-received files both use `_documents_receive_root`: transfer saves at `bootstrap/services/lan_sessions.py:237,241,317,321`; receiving at `:528-529,571`; default set in `bootstrap/services/core.py:207`. The new save folder must not change `_documents_receive_root`, or receiving would move too.
- `SaveTransferItemToDocuments.save` (`application/transfer_session.py:47-71`) names the file with `next_suffixed_display_name` and copies with `FileSystemPort.copy_file`. That copy has no progress or cancel, so auto-save needs a chunked copy.
- A folder dialog already exists: `adapters/inbound/desktop_api.py:66,80` (`FileDialog.FOLDER`).
- USB transfer already keeps its own destination through a get and set pair (`core.py`, `usb_transfer_destination` and `set_usb_transfer_destination`) and an open-folder route (`adapters/inbound/web/routes/usb_transfer.py:35`). The save folder follows that pattern.
- Preferences: `ports/outbound/user_preferences.py`, implemented by `adapters/outbound/preferences/json_store.py`.
- Unknown, not checked: whether `ports/outbound/external_url_opener.py` (`open(url)`, line 7) can open a local file. The new `FileOpener` port avoids depending on it.

#### Domain (new): `src/spacemaker/domain/transfer_save.py`

```python
class TransferSaveState(StrEnum):
    QUEUED = "queued"
    SAVING = "saving"
    SAVED = "saved"
    FAILED = "failed"
    CANCELLED = "cancelled"

class TransferSaveFailure(StrEnum):
    FOLDER_NOT_WRITABLE = "F1"
    NO_SPACE = "F2"
    OPEN_FAILED = "F3"
    FOLDER_MISSING = "F8"

@dataclass(frozen=True)
class TransferSaveProgress:
    file_id: str
    state: TransferSaveState
    bytes_done: int
    bytes_total: int
    failure: TransferSaveFailure | None = None

MAX_CONCURRENT_SAVES = 2
COPY_CHUNK_BYTES = 1024 * 1024
PROGRESS_MIN_INTERVAL_MS = 250

def is_auto_save_candidate(origin: TransferOrigin) -> bool:
    return origin is not TransferOrigin.PC
```

Domain errors (same file): `TransferCopyCancelled`, `NoSpaceError`, `FolderNotWritableError`, `OpenFailedError`.

#### Ports

New, `src/spacemaker/ports/outbound/transfer_file_copier.py`:

```python
class TransferFileCopier(Protocol):
    def copy(
        self,
        source: str,
        destination: str,
        *,
        chunk_bytes: int,
        on_progress: Callable[[int, int], None],
        should_cancel: Callable[[], bool],
    ) -> None: ...
```

New, `src/spacemaker/ports/outbound/file_opener.py`:

```python
class FileOpener(Protocol):
    def open_file(self, path: str) -> None: ...
    def open_folder(self, path: str) -> None: ...
```

Changed, `ports/outbound/user_preferences.py`: add `get_transfer_auto_download() -> bool | None`, `set_transfer_auto_download(enabled: bool) -> None`, `get_transfer_save_folder() -> str | None`, `set_transfer_save_folder(path: str | None) -> None`. Keys `transfer_auto_download` and `transfer_save_folder`.

#### Application

- **New** `application/transfer_save_folder.py`: `TransferSaveFolder`. Resolves the folder (stored, or the default root passed in as a string), validates that a stored path is absolute (the USB rule), checks containment (`resolved.is_relative_to(folder)`, S16), opens the folder (F8 when missing) and opens a saved file (F3 when missing or outside the folder).
- **New** `application/transfer_auto_save.py`: `TransferAutoSave`. Keeps the queue (at most `MAX_CONCURRENT_SAVES` running), `on_item_received(item)` for candidates when the switch is on, `waiting_items()` for the dialog, `save(file_id)`, `save_all_waiting()`, `cancel(file_id)`, `on_switch_off()` (drops queued, F7), `on_session_end()` (running saves finish, nothing new starts, F5). It publishes `TransferSaveProgress` through a callback.
- **Changed** `application/transfer_session.py`: add `reserve_destination(documents_root, display_name) -> str`, the naming part of `save`, so the copier can write to it. `save` keeps its behaviour for any other caller.

#### Adapters

- **New** `adapters/outbound/transfer_file_copier.py`: reads and writes in `chunk_bytes` pieces, reports progress, honours cancel. `ENOSPC` maps to `NoSpaceError`, `EACCES` and `EPERM` to `FolderNotWritableError`. Any error or cancel removes the partial file.
- **New** `adapters/outbound/file_opener.py`: `xdg-open` on Linux, `open` on macOS, `os.startfile` on Windows, each as an argument list without a shell.
- **Changed** `adapters/outbound/preferences/json_store.py`: the four new methods.
- **New** `adapters/inbound/web/routes/transfer_save.py`: `POST /api/transfer/open-folder` (no body) and `POST /api/transfer/open-file` with body `{file_id}`. Same desktop guard as `usb_transfer_open_folder` (to confirm while building).
- **Changed** `adapters/inbound/web/routes/settings.py` (around lines 96-98, next to the USB destination): accept `transfer_auto_download` and `transfer_save_folder`.
- **Changed** `adapters/inbound/web/models.py`: request bodies for the above.
- **Changed** `adapters/inbound/web/routes/__init__.py`: include the new router.

#### Web UI (source; `static/js/` is generated by `npm run build:web`, not edited)

- **New** `web/src/transfer-save-settings.ts`: the switch, the folder field, Choose folder (desktop dialog), Open folder, and the waiting-items dialog.
- **New** `web/src/transfer-save-progress.ts`: progress bar under an item, and the Download-to-eye swap, using `setIconButton` from `web/src/icon-button.ts`.
- **Changed** `web/src/lan.ts`: Download and Download all use the save folder; progress and eye come from the new module.
- **Changed** `src/spacemaker/adapters/inbound/web/static/shell-misc.css`: progress bar styles.
- **New** tests: `web/tests/` for the two new modules, and `web/e2e/` for the dialog, progress and eye.

#### Bootstrap (wiring)

- `bootstrap/services/core.py`: construct `TransferSaveFolder` and `TransferAutoSave`. `_documents_receive_root` stays as it is.
- `bootstrap/services/lan_sessions.py`: transfer saves (`save_transfer_item_to_documents` at `:223`, `save_transfer_all_to_documents` at `:308`) use the save folder. `add_transfer_text` (`:253`) and `handle_transfer_upload_file` (`:352`) call `TransferAutoSave.on_item_received` for candidates. Receiving (`:528-529`, `:571`) is unchanged.
- `bootstrap/services/snapshots.py` (`:86-88`): add `transfer_save_folder` and `transfer_auto_download` to the transfers snapshot.

#### Reuse

`next_suffixed_display_name` (naming), `default_documents_receive_root()` (default folder), `setIconButton` (icons), the desktop folder dialog, the USB destination pattern, the USB open-folder route pattern.

#### Ownership

- Domain: pure rules, no I/O.
- Application: queue state, settings rules, containment check.
- Adapters: copy, open, JSON, HTTP, desktop dialog.
- Bootstrap: wiring only.

#### Trust boundaries

- Items from other devices are untrusted LAN input. The copier writes bytes and never runs them. Names go through the existing helper.
- Open routes take a file ID only. The path comes from the server's record and must pass the containment check before `FileOpener` runs. `FileOpener` gets an argument list, never a shell string.
- The save folder path must be absolute (the USB rule) and is chosen by the desktop user.

#### Test approach

- Domain: unit tests for the rule and constants.
- Application: fakes for the copier, opener and preferences; S1–S16 each mapped to a test (the Spec traceability table gets the test names during the build).
- Adapters: copier tests in `tmp_path`, with `ENOSPC` and `EACCES` raised by monkeypatching; JSON store round trip; opener with a stub command runner.
- Web: route tests in the existing route-test style.
- UI: Vitest for the two new TS modules; Playwright for the list states (progress, eye, dialog, browser-only).
- Manual, labelled as such: the OS file manager and the default app opening a file.

#### Migration order and phases

1. Domain types and ports (Protocols and errors).
2. Outbound adapters: copier, opener, JSON store.
3. Application services, tested with fakes.
4. Bootstrap wiring and snapshot fields.
5. Web routes, models and settings.
6. Desktop UI and CSS, then Playwright.

Phase A is steps 1–5 (backend, testable without UI). Phase B is step 6. Phase A alone already saves to the save folder.

#### Differences from the design

- No behaviour change.
- Two additions the design did not name: the `reserve_destination` split (needed for the chunked copy) and the receive-folder constraint above.

#### Proposal review record

Not run: a fresh-context reviewer subagent was not requested in this session. Skipped as a workflow choice, not approval. The review budget (one review, one re-check) is unused.

#### Checks run on this page

- Source references checked on 2026-12-06: `application/transfer_session.py:47-71`; `bootstrap/services/lan_sessions.py:223,237,241,253,308,317,321,352,528,529,571`; `bootstrap/services/core.py:207`; `bootstrap/services/snapshots.py:86-88`; `adapters/inbound/desktop_api.py:66,80`; `adapters/inbound/web/routes/usb_transfer.py:35`; `adapters/inbound/web/routes/settings.py:96-98`; `ports/outbound/user_preferences.py`; `ports/outbound/external_url_opener.py:7`.
- Not checked: whether `external_url_opener` opens a local file; the exact desktop guard of `usb_transfer_open_folder`; whether the Playwright harness can set the desktop flag.
- Lint: `md_view.py --check` on the page.

## Build

> status: needs work

### At a glance

Phases A and B are built. Review found six QA defects (Q1 to Q6) and eight grader findings. Fixed in this pass, Q1 to Q4 and most grader findings: manual Download failures now return 409 with the failure ID and a plain message; waiting items no longer survive a session; a name taken mid-save retries with the next free name; Open folder and the eye are hidden in browser-only mode (S15); save problems show in a banner with an action instead of an alert; the 409 text is plain; the traceability table is filled. Still open: two open questions for you, Q5 (a deleted save folder is recreated silently; F1 is not shown) and Q6 (the eye refuses files saved to an earlier folder), plus four smaller items.

**Gate:** Build needs work. Answer Q5 and Q6 so the last fixes can be made.

### Detailed report

#### What was built

- Domain: `domain/transfer_save.py` (states, failure IDs F1, F2, F3, F8, progress, errors, `is_auto_save_candidate`, `is_inside_folder`, `is_absolute_save_folder`).
- Ports: `ports/outbound/transfer_file_copier.py`, `ports/outbound/file_opener.py`; `ports/outbound/user_preferences.py` gained four transfer preference methods.
- Adapters: `adapters/outbound/transfer_file_copier.py` (chunked copy, progress, cancel removes the partial file, ENOSPC and permission errors mapped, exclusive create), `adapters/outbound/file_opener.py` (argument lists, no shell), `adapters/outbound/preferences/json_store.py`.
- Application: `application/transfer_save_folder.py`, `application/transfer_auto_save.py` (queue of two, progress throttled to 250 ms, cancel, switch-off returns queued items to waiting, session end stops new saves and drops waiting items, copy retries the next free name), `application/transfer_session.py` (`reserve_destination`).
- Wiring: `bootstrap/services/core.py`, `lan_sessions.py`, `snapshots.py`.
- Web: `routes/transfer_save.py` (open-folder, open-file, save-waiting, cancel-save, save-settings); `routes/lan.py` (manual save maps failures to 409 with `failure`); `models.py`; `desktop_api.py` (`choose_transfer_save_folder`).
- Web UI: `types.ts` (`TransferSaveSnapshot`), `transfer-save-settings.ts` (switch, folder field, Choose, Open folder, Use default, switch-on dialog, problem banner), `transfer-save-progress.ts` (row kind, percent, failure text, progress bar), `lan.ts` (row controls; browser-only mode hides the eye), `shell-misc.css`.

#### Deviations from the design and architecture (to confirm at the gate)

- Download all is synchronous, with no progress bar and no F1 or F2 mapping. The design asks for progress on every download path. Open.
- The folder field is `readonly`, which the design does not say. The switch-on dialog text adds "(N waiting)".
- Transfer settings use `PUT /api/transfer/save-settings`, not `/api/settings`, because a settings PUT with defaults reset the connection method.
- Containment uses `FileOpener.real_path` (resolution in the adapter), not `Path.resolve` in the application layer. Same behaviour.
- `enqueue_received` stores the request for every item, so Download also works on this PC's own items; only other devices' items save automatically.
- Failures other than F1, F2 and F3 end as failed with no failure code ("Not saved").
- Problems are shown in a banner in the save block, not a toast.

#### Open decisions (QA Q5 and Q6)

- **Q5:** A deleted save folder is recreated silently and the save succeeds. The design's F1 covers "missing or not writable". Should a missing folder show F1 with Choose folder…, or be recreated?
- **Q6:** After the folder changes, the eye refuses files saved to the old folder. S5 says earlier files stay where they are. Should the eye open files from earlier folders?

#### Open items

- The grader's G3 is the same as Q5.
- `tests/unit/test_transfer_save_wiring.py` polls with real threads and `time.sleep`; fast-tests asks for a manual runner.
- No UI tests for S4 (dialog Yes and No), S8 and S13 (toasts), S12 (grey bar), S15 (eye and Download in browser mode).

#### QA and grade

- QA (independent, sandbox): `QA verdict: FAIL (6 defects)`. Defects Q1 to Q4 fixed with tests; Q5 and Q6 are the decisions above.
- Grader (read-only): `Grade: NEEDS WORK (8 findings)`. Fixed: G1 (name race, tested), G2 (409 text), G4 (deviations and traceability), G8 (type doc). Open: G3 (= Q5), G5 (tests for S4, S8, S13, S15, a manual Download 409 test added), G6 (see Open items), G7 (Download all).

#### Checks run

- `uv run task checks` and `npm run test:ui`: see the last run in this section (updated after the fixes).
- Not verified: the pywebview folder dialog, the OS default app opening files and folders, and the banner and dialog in a live desktop session.

## Verify

> status: not started

### At a glance

**Gate:** Not started: waits for the build.

### Detailed report

Not started.

## Approvals

> status: in progress

### At a glance

Design approved 2026-12-05, and re-approved 2026-12-06 with the Open folder change and the phone wireframe (Q6).

### Detailed report

| Gate | Date | Approved content | The user's words |
|---|---|---|---|
| Design | 2026-12-05 | Design tab as revised 2026-12-05 (glance, six wireframes, failure table F1–F7, proposed decisions; Q5 open) | "Approve design" |
| Design (re-approval) | 2026-12-06 | Open folder button (F8, wireframe 7); Q5 answered | "Approve design" |
| Design (phone wireframe) | 2026-12-06 | Wireframe 8; Q6 answered | "Approve design" |
| Spec | 2026-12-06 | Spec tab as drafted 2026-12-06 (five decisions, S1–S16, traceability table) | "Approve spec" |
| Architecture | 2026-12-08 | Architecture tab as drafted 2026-12-06 (domain types, two new ports, file plan, phases A and B); proposal review not run | "Approve architecture" |
