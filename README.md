# TidalTUI

A lightweight terminal UI for Tidal, built with [Textual](https://textual.textualize.io/) and VLC.

## Prerequisites

- Python 3.14+
- [uv](https://docs.astral.sh/uv/) package manager
- VLC media player installed on your system

## Install & Run

```bash
uv sync
uv run python main.py
```

## First Run

On first launch, TidalTUI starts an OAuth device login flow. A browser authentication URL is displayed — either press **Enter** to open it automatically or copy it manually. After logging in through your browser, the session is saved locally and all future launches skip this step.

## Keybindings

| Key      | Action                          |
|----------|---------------------------------|
| `?`      | Show this help                  |
| `L`      | Focus library sidebar           |
| `T`      | Focus tracks table              |
| `Ctrl+L` | Toggle sidebar visibility       |
| `Enter`  | Select playlist / play track    |
| `Space`  | Toggle play/pause               |
| `N`      | Next track                      |
| `P`      | Previous track                  |
| `S`      | Toggle sort (newest/oldest)     |
| `Ctrl+C` | Quit                            |

## Data Directory

Session and cache files are stored in `app_data/` by default. Override with:

```bash
TIDALTUI_DATA_DIR=/path/to/dir uv run python main.py
```

## Environment Variables

| Variable             | Default         | Description                                     |
|----------------------|-----------------|-------------------------------------------------|
| `TIDALTUI_DATA_DIR`  | `app_data`      | Directory for session file, cache, and logs     |
| `TIDALTUI_LOG_LEVEL` | `INFO`          | Logging verbosity (`DEBUG`, `INFO`, `WARNING`)  |
| `TIDALTUI_QUALITY`   | `high_lossless` | Tidal audio quality (see tidalapi `Quality`)    |

## Dev Setup

```bash
uv sync --group dev
uv run ruff check .
```
