# MultiGames Emulation Hub

A React + TypeScript frontend inspired by console-library launchers such as EmulationStation, GGbox and Infinity Play. It features a console carousel, game wheel, animated console/game titles, character artwork panels, library management, manual ROM import, and a legal homebrew catalog placeholder.

> This project does not bundle copyrighted ROMs, BIOS files, emulator binaries or game assets. Add files you own or have permission to use. The download catalog is designed for homebrew/open-source releases.

## Stack
- React + TypeScript + Vite
- CSS animations and responsive UI
- Optional Python local companion API (library scanning and emulator launching planned; disabled by default)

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
