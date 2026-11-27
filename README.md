# MultiGames Emulation Hub

A React + TypeScript frontend inspired by console-library launchers such as EmulationStation, GGbox and Infinity Play. It features a console carousel, game wheel, animated console/game titles, character artwork panels, library management, manual ROM import, and an online homebrew discovery and installation workflow.

> This project does not bundle copyrighted ROMs, BIOS files, emulator binaries or game assets. Add files you own or have permission to use. The download catalog is designed for homebrew/open-source releases.

## Stack
- React + TypeScript + Vite
- CSS animations and responsive UI
- Python Windows Companion (FastAPI) for emulator discovery, native file selection, persistent game library and local game launching

## Authentication (Google, Facebook, email/password)\n\nAuthentication UI uses Supabase Auth. Set these Vite environment variables:\n\n```env\nVITE_SUPABASE_URL=https://YOUR_PROJECT.supabase.co\nVITE_SUPABASE_ANON_KEY=YOUR_SUPABASE_ANON_OR_PUBLISHABLE_KEY\n```\n\nIn Supabase Authentication settings:\n- Enable Email/password and configure email confirmation as desired.\n- Enable Google OAuth and set its client ID/secret in Supabase.\n- Enable Facebook OAuth and configure its app ID/secret in Supabase.\n- Add the deployed launcher URL and local development URL to Supabase Site URL and allowed redirect URLs.\n- Never put service-role keys or OAuth secrets in frontend environment variables. Supabase manages provider secrets server-side.\n\nWhen environment variables are absent, the login UI displays a configuration message and auth is not active.\n\n## Run
```bash
npm install
npm run dev
```

## Roadmap
- [x] Console selection carousel
- [x] Game selection wheel with transitions
- [x] Console and game title display
- [x] Local/manual file import UI
- [x] Library search and filtering
- [ ] Local filesystem scanner companion
- [ ] Emulator profile setup and launch integration
- [x] UI sections for ports, mods/cheats, offline/online multiplayer and chat\n- [ ] Homebrew/ports catalog and secure install flow
- [ ] Metadata/artwork scraper and configurable sources\n- [ ] Mod/cheat profile manager and emulator-specific support\n- [ ] Online lobby, netplay/session services and chat backend
- [ ] Windows installer and portable package

See docs/LEGAL.md for safe-use notes.


## Windows companion (new)
The Windows companion is in `companion/`. Install Python 3.10+, then run `companion/run-windows.bat`. It starts a loopback-only API on `127.0.0.1:47831`. In the launcher, open **Configurações → Conectar / atualizar**.

Implemented now:
- Detects selected emulators in common Windows installation folders.
- Lists RetroArch, DuckStation, PCSX2, PPSSPP, Dolphin, RPCS3 and MAME; installation is initiated explicitly through Windows `winget`.
- Saves custom executable profiles in the companion when the API is connected.
- Launches a local game file through a selected profile, without shell command interpolation.
- Exposes a small homebrew discovery list; it does not mirror or redistribute game files.

Important current limitations:
- Detection is path-based and does not yet inspect every registry entry, portable folder or custom install location.
- The game launch screen currently asks for the full Windows file path. Browser file uploads do not expose the real filesystem path; native file/folder browsing is a follow-up.
- Game-to-emulator associations are currently selected at launch; per-game persistent association UI is not yet complete.
- Automatic installers use winget package IDs. Check publisher/source prompts and the emulator's own license. CLI flags can vary by release.
- Homebrew entries are discovery links only. No automatic download/installer is yet enabled because each release needs a rights and archive-integrity review.
- Android companion support remains future work.

### Homebrew and authorized downloads
There is no dependable universal repository for downloading every commercial ROM legally. The catalog must be item-by-item and include a license/permission record. Useful discovery sources:
- [PDRoms](https://pdroms.de/) — broad homebrew archive; its disclaimer says submissions may include fan games whose copyright permissions are not explicit, so filter each entry.
- [itch.io — NES ROM](https://itch.io/games/tag-nes-rom) — creator-published independent games; verify each game's license and download terms.
- [SMS Power!](https://www.smspower.org/) — Sega homebrew and demos; check individual release notes.
- [AtariAge](https://www.atariage.com/) — Atari homebrew community; distinguish original releases from hacks/reproductions.
- [MAME authorized ROMs](https://www.mamedev.org/roms/) — selected releases only, not a general commercial ROM library.

The companion currently publishes these as discovery links, not as a guarantee that every item is redistributable. Commercial ROMs, BIOS and firmware are not included. See [PDRoms' own disclaimer](https://pdroms.de/privacy-policy-and-disclaimer).


## Online homebrew and ports installer (Windows)
Run the Python companion with `companion/run-windows.bat`, connect it from Settings, then open **Downloads & Ports** and search with the currently selected console. Search currently uses GitHub repository topics and metadata.

Workflow:
1. Search public projects for the selected platform.
2. Inspect repository metadata, declared SPDX license and published GitHub release assets.
3. Select a release and ZIP asset; the companion downloads it to `%LOCALAPPDATA%\\MultiGames\\library`.
4. ZIP extraction rejects path traversal and oversized individual files. SHA-256 is calculated and recorded.
5. The Windows native file picker asks the user to select the main ROM or executable inside the extracted folder.
6. The installed entry is stored in the companion's persistent `games.json` library.
7. Associate a ROM with an emulator from its selected-game card; that association is persisted locally. Native Windows ports (`.exe`) launch directly from the card's **Iniciar jogo** button.

The top-level **Adicionar jogos** action now opens the Windows native file picker and registers the selected local file in the persistent library.

### Dependency handling
A project may publish a `multigames.json` file at the repository root with a `dependencies` array. Only package IDs in the companion's explicit allowlist can be installed through winget (currently selected Microsoft Visual C++ and .NET Desktop runtimes). Arbitrary dependency declarations are blocked. Project-specific dependencies not covered by that allowlist must be installed according to the developer's instructions; there is no safe generic dependency inference for arbitrary games.

### Important limitations
- GitHub topic search is discovery, not a guarantee that every result is a playable homebrew title or supports the selected console. Repository metadata and license identifiers are supplied by GitHub; users should review the project's terms and source.
- Automated installation is limited to repositories declaring a recognized open-source SPDX license and publishing ZIP assets in GitHub Releases. Projects without a license, releases or ZIP assets are shown for discovery but cannot be installed automatically.
- A declared open-source license does not guarantee binary safety. SHA-256 is recorded for integrity auditing but is not compared against a publisher-provided checksum yet. Use trusted projects.
- The installer does not download BIOS, firmware, copyrighted commercial ROMs, or proprietary game data.
- Native file picker and execution require Windows and the local companion. Android support remains future work.
