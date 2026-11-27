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
- Inspect GitHub release assets and declared license: `GET /api/homebrew/releases?repo=owner/name`
- Download/install approved GitHub ZIP release: `POST /api/homebrew/install-asset`
- Select the main ROM/executable after extraction: `POST /api/games/configure`

## Source adapters
- **GitHub**: repository search plus release inspection. Automated ZIP installation is limited to inspected releases with an SPDX license on the allowlist.
- **PDRoms**: search adapter returns official project pages; no direct download automation.
- **itch.io**: search adapter returns official game/project pages; creators control downloads and distribution terms, so installation remains manual.
- **SMS Power!**: search adapter returns official pages; download automation is not assumed.
- **Additional sources** can be added as isolated adapters in `homebrew_sources.py`. An adapter must return a canonical HTTPS page URL and must not fabricate a direct asset URL.

Third-party HTML layouts can change or block automated search. A source returning no results is not proof that it has no compatible projects; open its official website and search manually.

## Console manifests
`console_manifests.json` defines console IDs, content types, accepted extensions, archive formats, emulator profile IDs, launch modes and installation notes. The API returns the manifest to the frontend/installer. The user must select the launch file after extraction; the manifest never guesses an executable or ROM.

## Safety and current scope
Search results are discovery metadata, not a safety or licensing certification. Only GitHub release ZIP assets from an inspected repository can currently be installed automatically, subject to the existing SPDX allowlist. A license declaration does not prove binary safety or that every asset is redistributable. SHA-256 is calculated for audit but is not compared with a publisher checksum. ZIP extraction rejects path traversal and enforces per-file limits. No BIOS, proprietary firmware, commercial ROMs or license keys are downloaded. No third-party source is scraped for hidden/direct download links.
