# Changelog

All notable changes to TidalTUI are documented here.

## [0.6.0] - 2026-12-11

### Added
- Two hidden extras, undocumented on purpose
- Track tempo (BPM) is read from Tidal and kept with each track; cached tracks gain it on the next refresh (`Ctrl+R`)
- New setting `kaomoji` in `user_settings.json` (default off)
- GitHub Actions release workflow: builds Windows, Linux and macOS executables and publishes a GitHub Release when the version changes

## [0.5.0] - 2026-12-10

### Added
- Album and Year columns in the track table, and the year in the Albums sidebar and search results; the year is when the item was added to Tidal. Cached entries gain it on the next refresh (`Ctrl+R`)
- Sidebar titles show their focus key, e.g. `Library (L)`
- `Ctrl+R` shows a full-screen "Refreshing your library..." notice until the refresh finishes

### Changed
- Search opens with `F` or `Ctrl+S` instead of `/`; results appear while typing, `↓` or Enter moves from the input to the results, `↑` from the first result goes back, and the popup's bottom border says which box has the keyboard
- The sidebar is capped at 50 cells; a long highlighted title scrolls slowly
- The sidebar row marks are hidden while a search view is showing
- Modal dialogs use plain line borders
- When Tidal refuses a stream with 401 on a valid session, the quality steps down (HiRes → Lossless → High → Low) until it plays; the footer shows the quality in use

### Removed
- Now-playing cover art, its `textual-image` dependency and the `app_data/covers/` cache; the footer is 3 rows tall again
- Restoring the last track and position on launch (`resume_state.json` is no longer used and can be deleted); volume, quality, output device, shuffle and sort order are still remembered
- Seek with `←` / `→`; the arrow keys now scroll the track table sideways when its columns do not fit

### Fixed
- A 401 on the stream URL was treated as an expired session, sending the app into a login loop on launch
- The search results list hid its first section header after scrolling back up

## [0.4.0] - 2026-12-10

### Added
- `/` opens a Tidal search for tracks, artists, albums and playlists; Enter on a result plays it or opens it
- Favorite albums in a new Albums sidebar section (focus with `B`)
- `Q` opens a quality picker (Low / High / Lossless / HiRes); the choice is saved and the active quality is shown in the footer. It applies from the next track
- Toast notifications for network drops, expired sessions and failed loads; unavailable tracks (and VLC stream errors) are skipped automatically, up to 5 in a row
- Cache entries carry a fetch time; entries older than 6 hours are revalidated in the background on launch, and `Ctrl+R` forces a full refresh
- Now-playing cover art in the footer (kitty graphics, sixel or half-blocks via `textual-image`); covers are cached in `app_data/covers/`

### Changed
- The output device picker now works on macOS and Linux using VLC's own device list (untested there); Windows still uses MMDevice
- The footer is 5 rows tall to fit the cover
- `TidalDataProvider.get_track_stream_url` raises `TidalError` subclasses instead of returning `None`

### Fixed
- README documented `TIDALTUI_QUALITY=high`, which is not a valid value and silently fell back to lossless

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
