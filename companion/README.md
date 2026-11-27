# MultiGames Windows Companion

Local-only FastAPI service used by the React launcher. Python 3.10+ and Windows are required for automatic emulator installation.

## Start
Double-click `run-windows.bat`. It creates a virtual environment, installs requirements and starts the API at `http://127.0.0.1:47831`.

## Implemented endpoints
- `GET /api/health`
- `GET /api/emulators/detect` — checks common install locations.
- `GET /api/emulators/catalog` — catalog with installed state.
- `GET/POST /api/emulators/profiles`, `DELETE /api/emulators/profiles/{id}`
- `POST /api/emulators/install` — invokes winget after an explicit UI action.
- `POST /api/games/launch` — starts the configured executable without shell interpolation.
- `GET /api/catalog/homebrew` — discovery links; no files are mirrored by this API.

Profiles and game metadata are stored under `%LOCALAPPDATA%\\MultiGames`. The service binds only to loopback. It does not download commercial ROMs, BIOS files, firmware, or copyrighted assets. Emulator package identifiers and CLI flags can change; verify the package source and arguments before production release.

## Current limitations
Detection covers common paths, not every portable/custom installation or every registry layout. The catalog uses winget package IDs. Installers may show their own prompts and licensing screens. Homebrew links are discovery-only and each item needs an individual rights review. Android companion support is future work.
