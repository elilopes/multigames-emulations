# MultiGames Windows Companion

Python 3.10+ on Windows. Run `run-windows.bat`; API binds only to loopback at `127.0.0.1:47831`.

## API
- Native file picker: `GET /api/files/pick?kind=game|executable|folder`
- Emulator discovery/catalog/profiles: `/api/emulators/*`
- Persistent game library: `GET /api/games`
- Per-game emulator association: `POST /api/games/associate`
- Launch installed library entry: `POST /api/games/launch`
- Unified discovery across GitHub, PDRoms, itch.io and SMS Power: `GET /api/homebrew/search?console=nes&q=...`
- Console installation manifest: `GET /api/homebrew/manifest?console=nes` or `console=all`
- Download a direct user-supplied HTTPS file URL: `POST /api/homebrew/download-url` with `url`, `console`, optional `title` and `emulator_id`
- Inspect GitHub releases and declared license: `GET /api/homebrew/releases?repo=owner/name`
- Download/install a selected GitHub release ZIP: `POST /api/homebrew/install-asset`
- Select/configure the main ROM or executable: `POST /api/games/configure`

## User-provided ROM/download links
The Downloads & Ports screen accepts a direct HTTPS file URL. The Companion downloads the file into the local MultiGames library, calculates SHA-256, extracts ZIP archives safely, reads the selected console manifest, and registers the game. If a ZIP contains one recognizable launch file, it is selected automatically; if it contains multiple candidates, the native file picker asks the user to choose. Associate an emulator profile with the imported ROM before launching it.

The URL downloader supports direct files and ZIP archives up to 1.5 GB. It follows HTTPS redirects only after validating each target as a public host, rejects localhost/private-network destinations, and uses bounded streaming downloads. This network validation is a local-service security measure against SSRF; it is not a copyright/license filter. Other archive formats may be stored but are not automatically extracted.

## Legal notice and user responsibility
The UI displays a notice that console/game trademarks and content, ROMs, BIOS/firmware and emulator software may be subject to copyright, trademark, license terms and local law. The launcher does not make a legal determination for the user. The user chooses what to download, install and use and is responsible for verifying rights and applicable law. License metadata is displayed as information only: **it does not block a user-selected download or installation**. This does not grant rights to any content.

## Source adapters
- **GitHub**: repository search plus release inspection.
- **PDRoms**: search adapter returns official project pages.
- **itch.io**: search adapter returns official game/project pages.
- **SMS Power!**: search adapter returns official pages.
Third-party HTML layouts can change or block automated search. Search results are discovery metadata, not a safety or licensing certification.

## Console manifests
`console_manifests.json` defines console IDs, content types, accepted extensions, archive formats, emulator profile IDs, launch modes and installation notes. The API returns the manifest to the frontend/installer.

## Technical safeguards and scope
- Direct URL downloads require HTTPS and a publicly routable destination; redirects are checked too. This prevents the local Companion from being used to fetch localhost/private-network resources.
- Downloads are streamed and capped at 1.5 GB. ZIP extraction rejects path traversal and limits each extracted file to 1 GB.
- SHA-256 is calculated for audit; it is not proof of publisher authenticity.
- The launcher does not supply commercial ROMs, BIOS, proprietary firmware or license keys.
- Automatic third-party source-page downloads are not inferred. Use a direct file URL when the publisher provides one.


## Universal Runner system (initial foundation)

Runner means a managed execution engine or workflow tool. The registry can describe emulator engines, native ports, homebrew packages, compatibility layers, translation/patch tools and utility tools. The initial API stores user-defined Runner profiles in `%LOCALAPPDATA%\\MultiGames\\runners.json`.

- `GET /api/runners`: list custom Runner records and detected emulator profiles.
- `POST /api/runners`: add/update a Runner (`id`, `name`, `runner_type`, `platforms`, `executable`, `args`, optional `source_url`, `notes`, `enabled`, `install_dir`).
- `DELETE /api/runners/{runner_id}`: remove a custom Runner record.\n- `GET /api/runners/catalog`: runner type/catalog metadata.\n- `POST /api/runners/dispatch`: launch a configured executable Runner with a content path and platform.\n- `POST /api/games/runner-associate`: persist Runner association for a game (`game_id`, `runner_id`).\n- `POST /api/games/launch-runner`: launch a game through its assigned Runner or platform default.\n- `GET /api/runners/options`: custom Runners plus detected/profile emulators and console defaults.\n- `POST /api/runners/default`: configure a Runner default for a platform.
- Supported categories: `emulator`, `port`, `homebrew`, `compatibility`, `translation`, `utility`.
- The frontend includes a Runner management page for CRUD and direct dispatch. Per-game Runner association and `launch-runner` endpoints are available, the library's launch action uses the Runner-aware endpoint for imported game entries; the Runner manager also exposes per-platform default mapping. Lifecycle monitoring and automated fallback/compatibility scoring remain future integration work. Dispatch supports `{rom}`, `{game}`, `{platform}`, and `{runner_dir}`. It uses subprocess argument arrays and `shell=False`.

`runner_catalog.json` is a starter catalog/schema guide, not an automatic downloader. The next implementation layer should add UI CRUD, per-game Runner selection, launch dispatch and lifecycle/status monitoring.

## Compatibility scoring and fallback (expanded)
- `GET /api/runners/compatibility` retrieves per-platform Runner scores and notes.
- `POST /api/runners/compatibility` saves a rule: `platform`, `runner_id`, integer `score` (0–100), optional `notes`.
- Launch selection ranks eligible options: game-specific association takes precedence, platform default is boosted, detected engines receive a small preference, and configured compatibility scores influence the remaining order.
- `POST /api/games/launch-runner` attempts the ranked choices sequentially when a launch attempt raises an error. It reports which choice succeeded and whether fallback was used.
- Game associations can be cleared by posting an empty `runner_id`.
- Fallback is limited to launch-time failures (such as missing executable or process creation errors). A process that launches but later crashes or fails to load a game cannot yet be monitored/retried automatically.


## Runtime process lifecycle
- `GET /api/runners/processes` returns recent Companion-launched process records and updates statuses for tracked child processes.
- `POST /api/runners/processes/{pid}/stop` requests termination for a process tracked by the current Companion session.
- Process history is stored locally in `runner_processes.json`; records from prior Companion sessions are marked `unknown`, since the process handles are not persisted.
- The Runner Manager UI refreshes the lifecycle list periodically and exposes stop controls for tracked active processes.
- This monitors process creation/exit, not whether the emulator successfully loaded the game or its internal crash state. Automatic retry after an observed post-launch crash is not yet implemented.


## Integrations Hub
The React application includes an Integrations page with official web entry points for Discord, Google Meet, Microsoft Teams, Zoom, Steam, Parsec, Moonlight, Sunshine, OBS Studio, Twitch, YouTube Live, RetroAchievements, GitHub and itch.io. Users can also save custom HTTPS shortcuts in browser local storage.

This first phase is a platform launcher/discovery hub, not a claim of authenticated API integration. OAuth account linking, Discord Rich Presence/voice channel automation, Meet meeting creation, OBS control, Steam presence/invites and cross-platform friend/session synchronization require official APIs, app registrations, scopes, user consent and (for privileged secrets) a secure backend. Do not place client secrets or bot tokens in the React frontend. Recommended next integrations: Discord Rich Presence via a small local Companion bridge; Steamworks/Steam networking only where supported by the game and SDK terms; OBS WebSocket with explicit local opt-in; then OAuth-based account linking for providers that expose suitable APIs.


## Native platform integrations (v0.5)

The Integration Hub now talks to the Windows Companion at `127.0.0.1:47831/api/integrations`.

- Discord Rich Presence: configure a Discord Developer Application ID, connect to the running Discord desktop client, publish custom details/state, and automatically update presence when a MultiGames Runner starts a game. The Discord application ID is public; the Companion does not require a bot token.
- OBS Studio: configure OBS WebSocket v5 host/port/password, connect, list scenes, switch the program scene, start/stop recording, and start/stop streaming. Enable the WebSocket server in OBS first. The password is stored through the OS credential vault using Python keyring, not in React/localStorage.
- Steam, Parsec, Sunshine and Moonlight: optionally register local executable paths in the Integration Hub and launch those applications. Without a configured executable, the official website is opened.
- Google Meet, Twitch and YouTube Studio: official web destinations are available. Automated account actions and stream creation are not enabled; those require provider OAuth, scopes and account-specific API setup.
- RetroAchievements: save username/API key and query the account summary. The API key is stored using keyring. In-emulator achievement unlocking still depends on a supported emulator/core and is not implemented by this account-profile endpoint.

### Integration API endpoints

- `GET /api/integrations/catalog`, `GET /api/integrations/status`
- `POST /api/integrations/discord/configure`, `/discord/connect`, `/discord/presence`, `/discord/disconnect`
- `POST /api/integrations/obs/configure`, `/obs/connect`, `/obs/action/{start-recording|stop-recording|start-stream|stop-stream}`, `/obs/scene`; `GET /obs/scenes`
- `POST /api/integrations/{steam|parsec|sunshine|moonlight}/configure` and `POST /api/integrations/launch`
- `POST /api/integrations/retroachievements/configure`, `GET /api/integrations/retroachievements/profile`

### Local setup

Run `companion/run-windows.bat` again after updating. It installs `pypresence`, `obsws-python` and `keyring` from `requirements.txt`. Use Windows Credential Manager for secret storage. If keyring has no usable OS backend, saving API keys/passwords fails closed rather than writing them in plaintext to the integration JSON file.

The Companion binds to loopback only. Do not expose this local API to the public internet. The UI reports the state of the local Discord/OBS connections; web services are marked available rather than falsely reported as authenticated.


## OAuth 2.0: Google Meet, YouTube Live and Twitch

The Companion exposes a local OAuth callback on `http://127.0.0.1:47831/api/integrations/oauth/{google|twitch}/callback`. Register the exact callback URI shown by the Integration Hub in each provider's developer console. Use a Google OAuth **Web application** client (not a browser-embedded client) and enable Google Meet API + YouTube Data API v3. For Twitch, register the same redirect URL in the Twitch Developer Console.

Client secrets and access/refresh tokens are stored in Windows Credential Manager through `keyring`; only public client IDs are stored in `integrations.json`. OAuth state is random, short-lived and single-use. The callback is bound to loopback only. Reconnect if a provider revokes access or no refresh token was issued.

- Google OAuth scopes include OpenID/profile, Meet created-space + conference read access, and YouTube account management. This is a broad consent because one Google account powers both Meet and YouTube features.
- Meet: `POST /api/integrations/meet/spaces`, `GET /meet/conferences`, `GET /meet/spaces/{space_id}`, and `POST /meet/spaces/{space_id}/end`.
- YouTube Live: `GET/POST /youtube/broadcasts`, `GET /youtube/streams`, `POST /youtube/bind`, `POST /youtube/transition`, and `DELETE /youtube/broadcasts/{id}`. Creating/transitioning broadcasts is subject to channel eligibility, API quota and Google project verification.
- Twitch: `GET /twitch/me`, `GET /twitch/channel`, `PATCH /twitch/channel`, `GET /twitch/streams`, `POST /twitch/markers`, and `POST /twitch/commercial`. Twitch API changes channel metadata and broadcaster features; it does not encode or start sending video. Use OBS to start/stop the actual stream.
- YouTube stream keys are not exposed by this UI. Configure the stream destination securely in OBS/YouTube Studio. OBS WebSocket remains the encoder control plane.


## Runner supervision, diagnostics and automatic recovery (v0.6)

The Windows Companion now supervises Runner launches through `runner_supervisor.py`:

- Captures stdout and stderr in separate tagged lines in `%LOCALAPPDATA%\\MultiGames\\runner-logs\\`; the process record stores the log path.
- Samples aggregate CPU percentage and resident memory for the Runner and tracked descendants using `psutil`.
- Tracks descendant PIDs, including children that remain alive after the original launcher process exits; stop requests terminate the tracked process tree.
- Detects early process termination and non-zero exit codes, and scans captured output for common fatal/load-failure signatures.
- Arms the next compatible Runner candidates when launching through `POST /api/games/launch-runner`. If the selected Runner fails after process creation, the supervisor starts the next candidate and records the recovery attempt.
- Exposes `GET /api/runners/processes/{pid}/log` for recent log output and the process list exposes status, CPU, memory, descendant PIDs, load signal, health and fallback details.

### Interpreting game-load state

The supervisor distinguishes `starting`, `running_unverified`, `game_loaded`, `failed`, `failed_fallback_started`, `failed_no_fallback` and normal `exited` states. A generic emulator cannot be queried for a definitive loaded-game state through a universal API. `game_loaded` is therefore set only when stdout/stderr contains a recognized load/ready message; a stable process without that signal is explicitly shown as `running_unverified`. Emulator-specific adapters can later add stronger signals (window title, IPC, known log files, core callbacks or emulator APIs).

### Operational boundaries

- Log capture covers stdout/stderr inherited by the launched process. Emulators that write only to their own rotating log files need a per-emulator log adapter.
- Crash detection is based on process exit codes and common textual signatures; it cannot inspect arbitrary internal memory faults or infer every vendor-specific error dialog.
- CPU and memory figures are sampled every two seconds and represent the visible process tree; Windows may re-parent descendants, and protected processes can deny inspection.
- Automatic post-launch fallback is armed for `/api/games/launch-runner`. Direct `/api/runners/dispatch` launches have no ranked alternative list unless one is explicitly supplied.
- Install/update the Companion requirements after pulling the changes; `psutil` is now required.
