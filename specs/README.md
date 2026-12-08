---
id: DOC-012
title: "Feature specifications"
summary: "Table of every specs/<feature>/SPEC.md with its scope; specs are the source of truth for behaviour"
type: reference
status: deprecated
updated: 2026-10-19
verified:
covers: [specs/**]
related: [DOC-009, DOC-013]
supersedes:
superseded_by:
---

> **Legacy workflow:** This document describes features using the older Markdown-spec process. New features use `sdd-html-feature` and `sdd/<feature>.html`; see `AGENTS.md`.

# Feature specifications

Source of truth for behavior. Wireframes: [wireframes/app.html](../wireframes/app.html).

| Spec | Scope |
|------|--------|
| [home-modules/SPEC.md](home-modules/SPEC.md) | Home hub tiles, module routing, Photo/USB photo/USB file/receive/send/transfer entry (receive and send removed 2026-12) |
| [easy-mode/SPEC.md](easy-mode/SPEC.md) | Photo backup UI, Compress media preference, auto Wi‑Fi receive, convert or promote-as-received, gallery QR |
| [usb-file-transfer/SPEC.md](usb-file-transfer/SPEC.md) | USB ADB/AFC → Documents/SpaceMaker; any files; no convert |
| [lan-access/SPEC.md](lan-access/SPEC.md) | Which routes other LAN devices may reach (gallery + QR pages) vs desktop-only (draft) |
| [receive-files/SPEC.md](receive-files/SPEC.md) | Phone → PC uploads to Documents/SpaceMaker (removed 2026-12) |
| [send-files/SPEC.md](send-files/SPEC.md) | PC → phone share via QR `/share` (removed 2026-12) |
| [transfer-files/SPEC.md](transfer-files/SPEC.md) | Multi-device temporary upload+download session via QR `/transfer` |
| [main-wizard/SPEC.md](main-wizard/SPEC.md) | USB photo backup three-step wizard, progress, error/invalid warnings |
| [extract-media/SPEC.md](extract-media/SPEC.md) | Device detection, source folders, pause/stop, copy/move, idempotent transfer |
| [convert-media/SPEC.md](convert-media/SPEC.md) | Folder routing, encode policy, retries, user recovery actions |
| [gallery/SPEC.md](gallery/SPEC.md) | Timeline/calendar, `processed/` only, LAN + QR |
| [gallery-batch/SPEC.md](gallery-batch/SPEC.md) | Gallery Select mode: batch move to Trash, batch convert to JPEG/MP4 (.zip) |
| [url-field/SPEC.md](url-field/SPEC.md) | Shared URL field + Copy button, working ⓘ info panels, USB Visualize / gallery popup URL |
| [packaging/SPEC.md](packaging/SPEC.md) | AppImage (Linux), managed CLI downloads per OS/arch |
| [legal/SPEC.md](legal/SPEC.md) | Privacy, disclaimer, third-party notice in release + UI |
| [network-passcode/SPEC.md](network-passcode/SPEC.md) | Optional LAN passcode, phone unlock page, QR token sign-in, lockout |
| [ui-motion/SPEC.md](ui-motion/SPEC.md) | Shared motion vocabulary, screen/hover/press/list transitions, reduced-motion |

**Design decisions:** new/changed specs carry a `## Design decisions` section (success criteria, failure handling, performance & resource budget, trust boundary) agreed with the user first — see [spec-driven-development.md](../docs/playbooks/spec-driven-development.md). Existing specs adopt it when next touched.

**Phase gate:** Spec approval required before domain/ports (Phase 2).

**Test mapping:** Each BDD scenario → one or more `tests/unit/` functions named `test_given_…_when_…_then_…`. Integration tests cover outbound adapters with mocked subprocesses unless marked `@pytest.mark.integration`.
