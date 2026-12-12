# Pending Backlog

Items intentionally deferred — complex, platform-specific, or requires external infrastructure.

---

## Windows Shell Extension (Phase 2.2)

**What:** True right-click "Ask Nexus" context menu for selected text anywhere in Windows.

**Why deferred:** Requires a COM in-process shell extension (`.dll`), which must be written in C++ or C# (Python cannot register a COM server that Windows Explorer loads). The simpler hotkey-based workaround (`Ctrl+Shift+N`) is already implemented and covers the same use case without admin rights or DLL registration.

**Effort:** Medium-High — requires a separate C++/C# project, code signing, and admin install.

**Future approach:**
1. Write a small C# project (`NexusShellExt.dll`) targeting `IContextMenu` via `SharpShell`.
2. Register via `regsvr32` during install (requires admin — Inno Setup handles this).
3. On right-click → "Ask Nexus" → launch `Nexus.exe --ask-selection "%selection%"`.
4. Wire `--ask-selection` argv to `quick_bar.show_with_selection()`.

---

## LAN Sync (Phase 3.5.2)

**What:** mDNS device discovery on local network, direct peer-to-peer sync over HTTPS without a git remote.

**Why deferred:** Requires:
- `zeroconf` library for mDNS (`_nexus._tcp.local`).
- A lightweight HTTPS server on each device (self-signed cert or mTLS).
- A sync protocol (conflict detection, delta transfer, auth).
- NAT traversal is not guaranteed on all networks.

**Effort:** High — essentially building a mini distributed sync protocol.

**Future approach:**
1. `backend/lan_discovery.py` — Zeroconf `ServiceBrowser` to find other Nexus instances.
2. `backend/lan_sync_server.py` — `aiohttp` HTTPS server exposing `/sync` endpoint.
3. Each device has a self-signed cert derived from its device ID.
4. Sync algorithm: vector-clock per conversation, merge-on-pull.

---

## Selective Sync (Phase 3.5.3)

**What:** Per-conversation / per-memory-category toggle: "keep this only on this device".

**Why deferred:** Requires a metadata layer on top of git (a `sync_config.json` per file saying whether to sync it) and a custom `git add` filter that respects it.

**Effort:** Medium — well-scoped but needs careful UX to avoid confusing users.

**Future approach:**
1. Add `sync_exclude: list[str]` to settings (paths relative to `~/.nexus/`).
2. In `GitSync.sync()`, call `git update-index --assume-unchanged` on excluded paths.
3. `SyncSettingsPanel` gets a file browser to manage exclusions.

---

## Record & Replay / Computer Use (Phase 5.4)

**What:** Watch user perform a task once, then replay it. Requires pixel-level screen capture and UI automation.

**Why deferred:** Requires `pyautogui` or `uiautomation` (Windows Accessibility API) for reliable cross-app interaction. Recording state is complex. High risk of breaking on Windows version changes.

**Effort:** Very High.

**Future approach:**
1. Use Windows UIAutomation API via `comtypes` or the `uiautomation` Python package.
2. Record a sequence of `{element_type, name, action}` tuples, not pixel coordinates.
3. Replay by finding the same elements by accessibility name rather than by position.

---

## Calendar Integration (Phase 5.1)

**What:** Read Windows Calendar / Outlook calendar to answer "What's on my schedule?"

**Why deferred:** Requires either MAPI (Outlook COM automation) or the Windows.ApplicationModel.Appointments API (WinRT), both Windows-only and version-sensitive.

**Effort:** Medium.

---

## ~~Packaged exe — WinError 3 on model load~~ (RESOLVED 2026-12-12)

**What:** The PyInstaller onefile exe fails to load a model with
`[WinError 3] The system cannot find the path specified: 'C:\Users\...\AppData\Local\Temp\...'`.
Loading the same model from source (`python main.py` with full `requirements.txt`)
works, and `tools/bench.py` loads it too — so the model and llama_cpp are fine.
The failure is exe-only: a file the onefile references under its `_MEI` unpack dir
was not bundled.

**Why open:** Needs the full (untruncated) error path from the exe to name the exact
missing file; the windowed exe truncates it in the status label.

**Effort:** Low once the path is known — a one-line `--add-binary`/`--collect-*` spec
entry + a cached rebuild (~15 min).

**Blocks:** distribution of the packaged app. From-source run is the interim path.

## Code signing (2026-12-12)

See `docs/CODE_SIGNING.md`. Exes are unsigned → SmartScreen warning. Post-2023
OV/EV keys are non-exportable; recommended CI route is Azure Trusted Signing
(~$10/mo, HSM-backed, six GitHub secrets). Workflow signing step needs a one-line
swap to `azure/trusted-signing-action`.

## CUDA path-gate only applies post-merge (2026-12-12)

`dorny/paths-filter` on a PR diffs against the base branch, so on a long-lived
feature branch the workflow file always looks "changed" and CUDA always builds.
The wheel cache keeps those builds cheap. The gate's skip behavior starts working
once the branch merges to main.
