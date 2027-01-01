# `.trelbyz` Project Container Specification (v1.2.0)

## 1. Overview
`.trelbyz` is a modular, ZIP-based project container designed for **Trelby-Z** to extend the legacy plaintext `.trelby` format with:
- Immutable scene identifiers (`scene_id` UUID v4) for safe reordering and cross-referencing.
- Granular per-scene JSON files (`scenes/<scene_uuid>.json`) for multi-user collaboration (e.g., WordPress *Trelby Hoster* REST API with SQL backend or FTP with `.lock` files).
- Optional sidecar modules for Beat Board (`board.json`), Storyboard (`storyboard.json`), Script Supervisor logs (`continuity.json`), Narrative/Character Arcs (`arcs.json`), Props (`props.json`), Alternative Dialogue (`alternatives.json`), and verified binary assets (`assets/`).
- Strict forward/backward compatibility through unknown-data preservation and downgrade-edit detection.
- Full legacy fallback via `script.trelby`.

---

## 2. Container Layout

### 2.1 Canonical Layout
A `.trelbyz` archive is a standard ZIP file with the following layout:

```text
<project>.trelbyz (ZIP)
├── manifest.json             # REQUIRED. Entry point, schema version, scene_order, sync_state.
├── script.trelby             # REQUIRED. Standard plaintext Trelby fallback script.
├── scenes/                   # OPTIONAL. Per-scene JSON files for atomic multi-user sync.
│   └── <scene_uuid>.json
├── metadata.json             # OPTIONAL. Characters, scene notes, global notes.
├── board.json                # OPTIONAL. 2D Beat Board canvas cards and links.
├── alternatives.json         # OPTIONAL. Alternate dialogue/action blocks.
├── storyboard.json           # OPTIONAL. Ordered storyboard panels linked to assets.
├── assets.json               # OPTIONAL. Authoritative index for binary files in assets/.
├── assets/                   # OPTIONAL. Binary assets (images, audio, PDFs).
│   └── <asset_uuid>.<ext>
├── continuity.json           # OPTIONAL. Script Supervisor logs, lined script, and take notes.
├── arcs.json                 # OPTIONAL. Narrative storylines, subplots, themes, character arcs.
├── props.json                # OPTIONAL. Props catalog and scene-linked occurrences.
└── extensions/               # OPTIONAL. Third-party or future plugin data (preserved verbatim).