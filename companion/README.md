# MultiGames Windows Companion
Python 3.10+ on Windows. Run `run-windows.bat`; API binds only to loopback at `127.0.0.1:47831`.

## API
- Native file picker: `GET /api/files/pick?kind=game|executable|folder`
- Emulator discovery/catalog/profiles: `/api/emulators/*`
- Persistent game library: `GET /api/games`
- Per-game emulator association: `POST /api/games/associate`
- Launch installed library entry: `POST /api/games/launch`
- Search online projects by console: `GET /api/homebrew/search?console=nes`
- Inspect GitHub release assets and declared license: `GET /api/homebrew/releases?repo=owner/name`
- Download/install ZIP release: `POST /api/homebrew/install-asset`
- Select the main ROM/executable after extraction: `POST /api/games/configure`

## Safety and current scope
Search is based on GitHub repository metadata and declared SPDX license. Only a conservative allowlist of open-source licenses is accepted for automated installation. A license declaration is not legal advice and does not establish that a particular binary is safe. The download endpoint only accepts release assets from the inspected repository and HTTPS github.com URLs. SHA-256 is calculated and stored for audit; it is not compared against a publisher-provided checksum yet. ZIP extraction rejects path traversal. No silent dependency installation is performed: there is no reliable generic way to infer project-specific runtimes/dependencies from arbitrary archives. Curated dependency manifests and publisher checksums are the next hardening step. User must choose the main ROM or executable after extraction. BIOS, proprietary firmware and commercial ROMs are never downloaded.
