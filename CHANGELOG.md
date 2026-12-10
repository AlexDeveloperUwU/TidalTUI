# Changelog

All notable changes to TidalTUI are documented here.

## [0.3.0] - 2026-12-10

### Added
- Seek with `←` / `→` (±5s)
- The next track's stream URL is prefetched so skipping no longer stalls
- The last track and position are restored on launch (paused) from `resume_state.json`

### Changed
- Queue and shuffle logic moved out of `MainContainer` into `playback.queue.PlayQueue`

## [0.2.5] - 2026-12-09

### Fixed
- `audio_api.player` now guards the Windows-only `win32_devices` import, so it can't break module import on Linux/macOS; the device picker falls back to "System Default"

## [0.2.4] - 2026-12-09

### Changed
- Minimum supported Python lowered from 3.14 to 3.12; README prerequisites and `.python-version` updated to match

### Fixed
- `UserSettings.load` return annotation is now quoted so the app imports on Python < 3.14

## [0.2.3] - 2026-12-09

### Fixed
- Disk cache (`music_cache.json`) is now written atomically (fsynced temp file + `os.replace`), so a crash mid-write can no longer leave a truncated or empty cache

## [0.2.2] - 2026-12-09

### Fixed
- Pressing `N` right as a track ends no longer skips two tracks; stale end-of-track events are now ignored via a playback generation ID
- Rapid skips no longer let an older stream request start playing after a newer one

## [0.2.1] - 2026-12-09

### Changed
- Updated dependencies: textual 8.2.8, tidalapi 0.9.0, ruff 0.17.6 (plus transitive updates)
- Cleaned up lint findings (import order, nested `with`/`if`, `try/except/pass`, `logger.exception`)
- Ruff config ignores `BLE001` (blind `except`), since the TUI must survive backend failures

## [0.2.0] - 2026-06-03

### Added
- **Artists sidebar** — Library column is now split into two panels: *Library* (favorites + playlists) and *Artists* (followed artists from your Tidal account)
- **Artist track view** — Selecting an artist loads their top tracks into the track table
- **`A` shortcut** — Focus the Artists panel; auto-selects and loads the first artist if none was previously selected
- `CachedArtist` model and full disk-cache support for followed artists and their top tracks

### Changed
- **Shuffle shortcut** moved from `A` to `R` (mnemonic: *random*)

## [0.1.0] - Initial release

### Added
- **OAuth login** — Browser-based authentication via tidalapi; session token cached locally for instant re-launch
- **Favorites & playlists** — Load your liked tracks and user playlists from the library sidebar
- **Local disk cache** — Tracks, playlists, and settings persist in `app_data/` so the UI loads instantly on repeat launches; background sync keeps it fresh
- **Track table** — Scrollable track list showing title, artist, and duration with a playing-track marker
- **Playback** — Play, pause, next, previous via python-vlc; stream URL resolved on demand
- **Shuffle mode** — Randomizes next-track selection across the current list; persisted across sessions
- **Volume control** — Adjust in 5% steps; level saved to user settings
- **Audio device selection** *(Windows)* — Pick any active audio endpoint from an in-app modal; choice remembered across sessions
- **Sort order toggle** — Switch between newest-first and oldest-first for favorites and playlists
- **Username breadcrumb** — Displays your Tidal username in the track table header
- **Help modal** — `?` opens a keybindings reference overlay
- **Persistent user settings** — Volume, sort order, shuffle state, and output device saved to `app_data/user_settings.json`
- **Status bar** — Bottom footer shows current track, playback state, volume, and transient status messages
- **Keyboard-driven navigation** — `L` / `T` to switch focus between sidebar and table; `Ctrl+L` to toggle sidebar visibility
