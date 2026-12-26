# CreatorStudio Jarvis — Phase 1 Foundation

This is a local-first, bilingual voice + dashboard foundation for the existing
`C:\CreatorStudioAI` project. It is intentionally conservative: it can inspect
the project, search/read text files, create task records, and queue risky work
for approval. It does not provide unrestricted shell access or autonomous
destructive operations.

## Important compatibility note

The inspected PC is Windows 10 build 18362 (1903). Current official Ollama
Windows documentation requires Windows 10 22H2 or newer. Therefore this
package does NOT install Ollama or download an LLM. First update Windows to a
supported version (preferably Windows 11 if the hardware supports it, otherwise
Windows 10 22H2 where legitimately available), then select and benchmark a
local model. Do not bypass this requirement.

## Install

1. Extract this ZIP.
2. Open PowerShell as your normal user (not Administrator).
3. Run:
   `Set-ExecutionPolicy -Scope Process Bypass`
   `& "<extracted-folder>\install.ps1"`
4. Start:
   `& "C:\CreatorStudioAI\agent\start.ps1"`
5. Open `http://127.0.0.1:8765`.

The installer creates `C:\CreatorStudioAI\agent` only if it does not already
exist. It refuses to overwrite an existing agent folder. Existing CreatorStudio
modules and Python environments are not modified.

## Voice

- Browser microphone recording uploads audio to the local server.
- Speech recognition uses the existing `video_env` Faster-Whisper install and
  the multilingual `small` model (downloaded on first use if not cached).
- `small.en` is intentionally not used because it is English-only.
- Urdu, English, and mixed Urdu-English recognition should be tested with
  real samples; accuracy depends on microphone/noise/model.
- Browser speech output uses installed Windows/browser voices. The inspected PC
  only showed English SAPI voices, so Urdu text will be displayed, but Urdu
  spoken output is not promised until a suitable local Urdu voice is installed
  and tested.

## AI brain status

The dashboard is usable for local tasks without an LLM. The LLM adapter is
disabled until Windows/model compatibility is resolved. No paid API is used.
This foundation does not secretly connect to cloud AI.

## Safety model

- Project root is fixed to `C:\CreatorStudioAI`.
- File reads are restricted to that root.
- Search skips virtual environments, caches, archives and media.
- There is no arbitrary PowerShell/CMD endpoint.
- Proposed code changes and shell actions are recorded as approval requests;
  this phase does not execute arbitrary approved commands.
- The local server binds only to 127.0.0.1.
- Do not expose port 8765 to your network.

## Stop

Close the PowerShell window running the server, or run `stop.ps1` to terminate
the process started by `start.ps1`.
