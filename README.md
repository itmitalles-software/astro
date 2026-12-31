<p align="center">
  <img src="docs/media/banner.svg" alt="Astro — quiet company, sharp tools" width="100%">
</p>

<p align="center">
  <a href="https://github.com/itmitalles-software/astro/actions/workflows/checks.yml"><img src="https://img.shields.io/github/actions/workflow/status/itmitalles-software/astro/checks.yml?branch=main&amp;label=checks&amp;style=flat-square" alt="CI Checks"></a>
  <a href="https://github.com/itmitalles-software/astro/actions/workflows/kitty-canary.yml"><img src="https://img.shields.io/github/actions/workflow/status/itmitalles-software/astro/kitty-canary.yml?branch=main&amp;label=kitty%20canary&amp;style=flat-square" alt="Kitty Canary"></a>
  <a href="https://astro.wutz.io/"><img src="https://img.shields.io/badge/website-astro.wutz.io-fabd2f?style=flat-square" alt="Website"></a>
  <img src="https://img.shields.io/badge/kitty-0.49.2-2a7bde?style=flat-square" alt="Tested with kitty 0.49.2">
  <img src="https://img.shields.io/badge/platform-Linux%20%C2%B7%20X11%20%2F%20Xwayland-2fb56b?style=flat-square" alt="Linux X11/Xwayland">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-a76fc1?style=flat-square" alt="License GPL-3.0-or-later"></a>
</p>

<p align="center">
  <strong>Astro turns unmodified <a href="https://sw.kovidgoyal.net/kitty/">kitty</a> into a calm, persistent workspace for AI agent CLIs such as Claude Code, Codex, Hermes, and agy.</strong><br>
  No terminal fork, no background account, and no shell lock-in — just a clean configuration layer, a custom pane title bar, persistent <code>shpool</code> sessions, SSH screenshot uploads, and a one-eyed tabby cat named Astro.
</p>

<p align="center">
  <img src="docs/media/screenshot-workspace.png" alt="Real unmodified kitty 0.49.2 capture of Astro running a three-pane example workspace with title-bar buttons, the purple/grey/gold Bash prompt, and the Zoomies cat greeting" width="96%">
</p>

<p align="center">
  <a href="https://astro.wutz.io/">Live Website</a> ·
  <a href="#visual-showcase">Visual Showcase</a> ·
  <a href="#architecture--how-it-works">Architecture</a> ·
  <a href="#getting-started">Getting Started</a> ·
  <a href="#persistent-sessions">Persistent Sessions</a> ·
  <a href="#testing--development">Testing</a>
</p>

---

## Table of Contents

- [Overview & What It Does](#overview--what-it-does)
- [Visual Showcase](#visual-showcase)
- [Features in Detail](#features-in-detail)
  - [Per-Pane Title Bar Controls & Groups](#per-pane-title-bar-controls--groups)
  - [Agent-Aware Titles & Host Prefixes](#agent-aware-titles--host-prefixes)
  - [Clipboard Screenshots & SSH File Uploads](#clipboard-screenshots--ssh-file-uploads)
  - [Animated Cat Greetings & Bash Prompt](#animated-cat-greetings--bash-prompt)
  - [GNOME Soft Theme & Workspace Layout](#gnome-soft-theme--workspace-layout)
- [Architecture & How It Works](#architecture--how-it-works)
  - [Runtime Topology](#runtime-topology)
  - [Agent Launch, Session Reconnect & Title Flow](#agent-launch-session-reconnect--title-flow)
  - [Installer Safety & Health Pipeline](#installer-safety--health-pipeline)
  - [Repository Structure](#repository-structure)
- [Getting Started](#getting-started)
  - [Requirements](#requirements)
  - [Installation & Upgrades](#installation--upgrades)
  - [Keyboard & Mouse Reference](#keyboard--mouse-reference)
  - [Configuration & Environment Variables](#configuration--environment-variables)
- [Persistent Sessions](#persistent-sessions)
- [CLI Tools Reference](#cli-tools-reference)
- [Testing & Development](#testing--development)
- [Brand Assets & Icon Font](#brand-assets--icon-font)
- [Project Status, Limitations & Security Notes](#project-status-limitations--security-notes)
- [License](#license)

---

## Overview & What It Does

Running several command-line coding agents side by side — **Claude Code**, **Codex**, **Hermes**, or **agy** (Antigravity CLI) — quickly exposes friction in a plain terminal emulator: panes lose track of which machine or session they belong to, closing a window or dropping Wi-Fi kills a long-running task, pasting a screenshot into a remote SSH agent requires manual `scp` juggling, and reorganizing split layouts takes awkward key combos.

**Astro** solves those everyday workflows *without* forking kitty's C or Python source code. Everything installs cleanly into your user account (`~/.config/kitty`, `~/.local/bin`, `~/.local/share`) as a set of readable configuration files, Python kittens/watchers, shell scripts, and one custom outline icon font (`fonts/AstroPaneControls.ttf`).

| Capability | Status | What It Does |
| --- | --- | --- |
| Per-pane title-bar controls | Implemented | Split right/below, Shift full-span column/row, groups 1–4, equalize widths/heights, copy selection, copy last command+output, shortcuts tab, zoom, fold (`‹`), close |
| Host-first pane titles | Implemented | Leads every title with the active machine: local host, session host, or active `ssh` destination (PR #25) |
| Agent-aware badges & live titles | Implemented | Recognizes `claude`, `codex`, `hermes` (`hermes-hybrid`), and `agy`; resolves live session titles safely from local metadata or OSC 1337 user vars |
| Persistent sessions (`shpool`) | Implemented | Shells survive closing a pane, kitty, or SSH connection; auto-reconnect on drop; interactive picker (`Ctrl+Alt+Shift+S`), labels, filtering, idle pruning |
| Clipboard image & SSH upload | Implemented | Right-click pastes clipboard PNG/JPEG/WebP as a private file path; inside `ssh`, uploads images or copied local files (`text/uri-list`) over a second key-auth connection |
| Workspace save/restore & export | Implemented | Saves/restores split trees, session names, working directories, and groups (up to 32 panes); exports native kitty session syntax |
| Animated cat greeting & prompt | Implemented | 10 articulated CPU-only ASCII actions at 12 fps with a persistent shuffle bag; dismisses cleanly on first keystroke; optional custom Bash prompt |
| Diagnostics & canary CI | Implemented | Read-only `astro-doctor` health checks (`--json`), backup/restore/uninstall in `install.sh`, and weekly upstream kitty canary workflow |
| Static bilingual website | Implemented | Self-hosted HTML/CSS/JS site at [astro.wutz.io](https://astro.wutz.io/) with interactive Orbit ASCII art and split-layout diagram (EN/DE, light/dark) |
| Native Wayland hover hints | Not supported | Basic controls passed headless Sway testing ([issue #1](https://github.com/itmitalles-software/astro/issues/1)); hover tooltips remain X11/Xwayland-only via checked XCB queries |

---

## Visual Showcase

Every screenshot and recording below is captured directly from the real Astro terminal, the real `site/` website running locally, or real read-only CLI executions.

### Live Website & Interactive Playground Demo

![Animated preview of the live Astro project website showing the Orbit ASCII portrait, star burst interaction, real terminal capture, and interactive split-layout diagram](docs/media/demo-preview.webp)

**Watch the full video:** [docs/media/demo.mp4](docs/media/demo.mp4) (H.264 `yuv420p`, `1280×720`, 1.1 MB)

### Screenshot Gallery

| Native Terminal Workspace | Live Site Hero (Orbit ASCII Canvas) |
| :---: | :---: |
| ![Real unmodified kitty 0.49.2 capture of Astro running a three-pane example workspace with the Zoomies cat greeting](docs/media/screenshot-workspace.png) | ![Live Astro website hero in dark mode showing the Orbit animated ASCII portrait with Astro's single open green eye on the viewer's right](docs/media/screenshot-site-hero.png) |
| Verified `tools/capture_site.py` capture in kitty `0.49.2` on private Xvfb (`site/assets/workspace.png`). Shows proportional splits, title-bar buttons, GNOME Soft colors, the purple/grey/gold prompt, and the Zoomies preview (`ASTRO / 06`). *Captured prior to PR #25, which added the leading host prefix to pane titles.* | Bilingual project showcase served from `site/` ([astro.wutz.io](https://astro.wutz.io/)). Features the self-hosted **Orbit** Canvas ASCII portrait with orbital stardust streams and Astro's canonical eye orientation. |

| Interactive Split Layout Playground | Light Theme Install Section |
| :---: | :---: |
| ![Live Astro website interactive split layout playground showing 5 panes after splitting right and below](docs/media/screenshot-site-playground.png) | ![Live Astro website install section rendered in light theme with source installation commands](docs/media/screenshot-site-install-light.png) |
| Client-side explanation of Astro's ordinary vs. full-span (`Shift`) split logic — verified against installed kitty layout behavior by `tests/test_site_native_parity.py`. | Theme switching (`System` / `Dark` / `Light`) and language toggle (`EN` / `DE`) without recoloring the terminal capture itself. |

| Real CLI Diagnostics, Greetings & Session Help |
| :---: |
| ![Real terminal output of astro-doctor against a staged install, astro_intro.py --list, and astro-session --help](docs/media/screenshot-cli-doctor.png) |
| Unmodified output from `astro-doctor` run against a temporary staged `./install.sh` directory (English locale, kitty `0.49.2`, all 7 checks passing), followed by `config/astro_intro.py --list` and `bin/astro-session --help`. |

### System Topology Infographic

![Astro Runtime Topology diagram showing launch wrapper, kitty 0.49.2, pane controls, persistent shpool sessions, live agent title sources, SSH input hooks, and verification tooling](docs/media/architecture.svg)

---

## Features in Detail

### Per-Pane Title Bar Controls & Groups

Every pane displays a compact top control bar rendered by `config/window_title_bar.py` using `fonts/AstroPaneControls.ttf` (private-use code points `U+E900`–`U+E90E`):

| Button | Shortcut | Behavior |
| --- | --- | --- |
| `+→` / `+↓` | `Ctrl+Alt+R` / `Ctrl+Alt+D` | Split the clicked pane right or below, inheriting its working directory |
| `Shift` + `+→` / `+↓` | `Ctrl+Alt+Shift+R` / `Ctrl+Alt+Shift+D` | Append a **full-height column** (right) or **full-width row** (bottom), scaling the existing layout proportionally |
| `▦` | `Ctrl+Alt+P` | Cycle the pane's color group: `none → 1 → 2 → 3 → 4 → none` (Gruvbox-inspired accent colors for grouping, independent of agent badges) |
| `\|↔\|` | `Ctrl+Alt+=` | Give every pane in the clicked pane's group equal width (or equalize the whole tab along X if ungrouped) |
| `⇕` | `Ctrl+Alt+Shift+=` | Give every pane in the clicked pane's group equal height (or equalize the whole tab along Y if ungrouped) |
| Copy | `Ctrl+Shift+C` | Copy the active selection to the clipboard |
| `>_` | `Ctrl+Alt+O` (`+Shift`: output only) | Copy the last shell command with its output (requires kitty shell integration), or output only with Shift |
| Keyboard | `Ctrl+Alt+/` | Open kitty's keyboard shortcut reference in a separate tab |
| Zoom | `Alt+Space` / `Ctrl+Shift+Z` | Temporarily zoom the active pane (kitty `stack` layout) and toggle back |
| `✕` | `Ctrl+Shift+W` | Close the pane (asks when a job is still running) |

- **Safe equalization:** If equalizing a nested or mixed-size group cannot succeed without resizing unrelated panes or shrinking a pane below one terminal cell, Astro leaves the layout untouched and prints an explanation.
- **Automatic folding:** Narrow panes fold all buttons except Close behind `‹`. Clicking `‹` toggles the controls open and keeps them open until you click again.
- **Hover hints (X11/Xwayland):** Tooltips describe the button under the pointer in English or German following the system locale (pin with `en` or `de` in `~/.config/kitty/pane_controls_lang`). Checked XCB queries ensure stale X11 window IDs cannot crash kitty.
- **GNOME `Alt+Space` note:** GNOME binds `<Alt>space` to the window menu by default. Release it so kitty receives `Alt+Space`:
  ```sh
  gsettings set org.gnome.desktop.wm.keybindings activate-window-menu "[]"
  ```

### Agent-Aware Titles & Host Prefixes

Every pane title starts with the **host** the pane operates on — the local hostname, the configured `shpool` session host, or the destination of an active `ssh` command inside the pane or session. Status markers appear cleanly in the title:

- **Red dot (`●`)**: bell rung (an agent finished a turn or is waiting for input). Jump across tabs/windows with `Ctrl+Alt+B`.
- **Activity dot (`•`)**: background output arrived since the pane last had focus.
- **Session glyph (`↻`)**: pane is attached to a persistent `shpool` session (auto-generated IDs like `home-0bd9` are hidden in favor of explicit custom labels or directory names).
- **Upload arrow (`↑`)**: an SSH screenshot or file upload is currently in progress.
- **Ellipsis (`…`)**: title truncated safely by Unicode terminal cell width.

| Foreground CLI | Badge | Live Session Title Source |
| --- | --- | --- |
| `claude` | `✻ Claude` | `~/.claude/sessions/<pid>.json` (`name` field), also resolved inside local `shpool` sessions |
| `codex` | `›_ Codex` | `~/.codex/session_index.jsonl` (`thread_name`), matched strictly by exact open session UUID (never guessing from recents) |
| `agy` | `›_ agy` | Regular `antigravity-cli/annotations/<uuid>.pbtxt` file matching the process's open presence lock (`/rename` refreshes within 2 seconds) |
| `hermes` (`hermes-hybrid`) | `☤ Hermes` | Foreground process `comm` and `astro.bash` `preexec` hook inside persistent sessions |

All external metadata files are read with `O_NOFOLLOW` and `O_NONBLOCK` (`astro_meta.py:read_regular_file`) so symlinks and FIFOs are never followed or blocked on. Over SSH, `astro-session attach` and `config/astro.bash` propagate `astro_session`, `astro_host`, `astro_agent`, `astro_label`, and `astro_title` via `OSC 1337 SetUserVar` escape sequences.

### Clipboard Screenshots & SSH File Uploads

Standalone configuration in `config/ssh_input.conf` (reusable in any kitty setup alongside `astro_clipboard.py` and `astro_remote.py`) bridges GUI screenshots and CLI agents:

- **Right click (local pane):** Extracts a `PNG`, `JPEG`, or `WebP` image from the clipboard (via `wl-paste` on Wayland or `xclip` on pure X11), saves it privately (`0700` dir / `0600` file) under `${XDG_CACHE_HOME:-~/.cache}/astro/clipboard/`, and pastes the quoted file path without replacing the clipboard. Falls back cleanly to normal text paste if no valid image exists.
- **Middle click:** Pastes the primary X11/Wayland text selection even inside mouse-aware full-screen TUIs.
- **Over SSH (`ssh` in foreground):** Right click, `Ctrl+Shift+V`, and `Ctrl+V` detect an active clipboard image or a single local file copied as `text/uri-list`, open a **second SSH connection** inheriting only connection options (with `BatchMode=yes`, `ConnectTimeout=5`, `ClearAllForwardings=yes`, `PermitLocalCommand=no`, `RemoteCommand=none`, `RequestTTY=no`), upload the file to the remote private cache, and paste the remote path. A left click on a link opens it on the local desktop even when a remote TUI grabs the mouse.
- **Bounded safety:** Streaming reads are capped at **64 MiB** with a 5-second timeout; invalid signatures fail closed; clipboard producer process groups are terminated after reading. Local and remote caches retain up to **50 recent files** from the last **7 days**.

### Animated Cat Greetings & Bash Prompt

The mascot is based on **Astro**, a real long-haired brown/grey tabby with tall ears, a dark forehead `M`, a pink nose, and a cream ruff. Astro's closed eye is always on the **viewer's left**, and the single open pale-green eye is always on the **viewer's right** — preserved consistently across the icon, the website Orbit canvas, and every ASCII pose. (Reference photos are personal and not distributed in this repository.)

Opening a new interactive Bash pane plays one of **10 CPU-only articulated cat actions** at 12 fps (`config/astro_intro.py`), coordinated across simultaneous panes with a best-effort persistent shuffle bag (locks waited on for at most 200 ms; symlinks rejected):

`01 First contact` · `02 Cursor hunt` · `03 Star jump` · `04 Tail chase` · `05 Cat nap` · `06 Zoomies` · `07 Grooming` · `08 Yarn physics` · `09 Box inspector` · `10 Window watch`

The greeting adds no scrollback, exits immediately on your first keypress without consuming it, and skips `bash -ic` command panes, descendant shells, tiny panes, redirected stdout, and `TERM=dumb`.

The Bash prompt (`config/astro_prompt.bash`) preserves `user@host:path$` with targeted RGB roles (scoped solely to interactive kitty / session Bash shells): purple username (`#a76fc1`), grey `@` and `:` (`#9a968f`), golden host (`#fabd2f`), neutral path (`#bebdba`), and soft gold `$` (`#caaa68`). Each prompt also emits escape sequences to reset stray mouse, focus, or kitty keyboard protocol modes left behind if an SSH TUI crashes. `config/astro.bash` loads kitty's native shell integration for `astro-shell` and `shpool` shells and wraps `nvtop` with `TERM=xterm-256color` when `xterm-kitty` is absent from system terminfo (so `cap_perfmon`-enabled binaries still run).

```sh
# List or preview a specific greeting animation (1–10)
python3 ~/.config/kitty/astro_intro.py --list
python3 ~/.config/kitty/astro_intro.py --effect 6 --duration 3

# Reload prompt styling inside an already open Bash shell
source ~/.config/kitty/astro_prompt.bash
```

### GNOME Soft Theme & Workspace Layout

- **GNOME Soft palette** (`config/kitty.conf`): Keeps GNOME Terminal 3.58.0's neutral `#191919` background and `#bebdba` foreground while softening bright highlights by up to 15% and default text by 10% (preserving at least 4.5:1 contrast). Exact baseline and softened hex tables live in `tests/fixtures/gnome-palette.json` and `tests/fixtures/gnome-soft-palette.json`.
- **Default startup workspace** (`config/sessions/default.conf`): Launches three equal columns — **Claude Code** (top), **Hermes** (middle), and **Codex** (bottom) — plus a narrow monitor column (`htop` + shell) on the right. Every command falls back to a login shell on exit if a CLI is not installed. Upgrades never overwrite your edited `sessions/default.conf` unless you set `ASTRO_REPLACE_SESSION=1`.
- **Workspaces & export** (`config/astro_layout.py`): `Ctrl+Alt+W` / `Ctrl+Alt+Shift+W` save and restore the current `splits` layout (tree, session names, working directories, and pane groups; up to 32 panes / 256 KiB) to `${XDG_CACHE_HOME:-~/.cache}/astro/workspace.json` (`0600`). The script also supports named profiles, multi-tab snapshots, and native kitty session export via `--list` and `--export [NAME]`.

---

## Architecture & How It Works

### Runtime Topology

```mermaid
flowchart LR
    Launcher["bin/astro (launcher wrapper)"] --> Kitty["kitty 0.49.2 (unmodified, X11/Xwayland)"]
    Kitty --> Config["config/kitty.conf (GNOME Soft, splits, keymaps)"]
    Kitty --> TitleBar["config/window_title_bar.py (top bar + watcher)"]
    Kitty --> Shell["bin/astro-shell (default shell entry)"]
    Kitty --> Input["config/ssh_input.conf (clipboard + SSH)"]

    TitleBar --> Meta["config/astro_meta.py (host, labels, widths)"]
    TitleBar --> Proc["config/astro_proc.py (/proc + 2s cache)"]
    TitleBar --> Layout["config/astro_layout.py (splits + workspaces)"]
    TitleBar --> Font["fonts/AstroPaneControls.ttf (U+E900-U+E90E)"]

    Shell --> Session["bin/astro-session (local or SSH)"]
    Session --> Shpool["shpool daemon (persistent PTYs)"]
    Shpool --> Bash["config/astro.bash (prompt + intro + integration)"]

    Proc --> Agents["Agent metadata (claude, codex, agy, hermes)"]
    Input --> Clip["config/astro_clipboard.py & astro_remote.py"]
```

### Agent Launch, Session Reconnect & Title Flow

```mermaid
sequenceDiagram
    participant User as User / Desktop
    participant Launch as bin/astro
    participant Shell as bin/astro-shell
    participant Sess as bin/astro-session (shpool)
    participant Hook as config/astro.bash
    participant Bar as window_title_bar.py

    User->>Launch: Open Astro (or press Ctrl+Alt+S)
    Launch->>Launch: Seed /resume (timeout-guarded; skipped for info flags)
    Launch->>Shell: Start pane inside kitty 0.49.2
    alt astro_session_host configured or local shpool available
        Shell->>Sess: new --dir PWD --name dir-xxxx (auto-reconnects on SSH exit 255)
        Sess-->>Bar: Emit OSC 1337 astro_session, astro_host, astro_agent, astro_title
    else no shpool / host or ASTRO_SESSIONS=off
        Shell->>User: exec /bin/bash --login
    end
    User->>Hook: Run claude / codex / agy / hermes / ssh
    Hook-->>Bar: Report agent or ssh destination via OSC 1337 SetUserVar
    Bar->>Bar: Resolve live session title (2s cache, O_NOFOLLOW) and render top bar
```

### Installer Safety & Health Pipeline

```mermaid
flowchart TD
    Start["./install.sh"] --> Lock["tools/install_bash_hook.py (private lock)"]
    Lock --> Preflight["Validate sources, targets, symlinks & bashrc markers"]
    Preflight --> Backup["Create private 0700 backup dir next to kitty.conf"]
    Backup --> Copy["Copy config/, bin/*, icons, desktop entry & icon font"]
    Copy --> Hook["Atomic update of managed Bash hook block"]
    Hook --> Refresh["Refresh desktop DB, icon cache & font cache"]
    Refresh --> Verify["Run astro-doctor (--json) to verify 7 health checks"]
    Verify --> Upgrade["Preserve sessions/default.conf & reload via Ctrl+Shift+F5"]
```

### Repository Structure

```text
astro/
├── assets/                   # Canonical app icon (astro.svg, 32-512 px PNG), astro-logo.svg, astro.desktop
├── bin/
│   ├── astro                 # Desktop launcher (seeds /resume safely, sets --class=astro)
│   ├── astro-doctor          # Read-only health check (version, APIs, files, hook, PATH, clipboard, shpool)
│   ├── astro-session         # Persistent session manager CLI wrapping shpool
│   └── astro-shell           # Default pane shell (local/SSH shpool with reconnect & plain-shell fallback)
├── config/
│   ├── kitty.conf            # Main kitty config (splits, GNOME Soft, tabs, bells, shortcuts)
│   ├── window_title_bar.py   # Custom top title bar, buttons, folding, groups & XCB hover hints
│   ├── reload_pane_controls.py # Reload helper invoked by Ctrl+Shift+F5
│   ├── astro_meta.py         # Shared host/SSH parsing, labels JSON, Unicode width & agent title readers
│   ├── astro_proc.py         # /proc scanning and local shpool PID / foreground agent cache
│   ├── astro_layout.py       # Full-span Shift splits, group equalize, attention jump & workspace CLI
│   ├── astro_clipboard.py    # Local image paste & SSH upload kitten (64 MiB cap, cache pruning)
│   ├── astro_remote.py       # SSH-only link click, Ctrl+V & Ctrl+Shift+V interceptors
│   ├── ssh_input.conf        # Standalone include for clipboard/SSH bindings
│   ├── astro_sessions.py     # Ctrl+Alt+S / Ctrl+Alt+Shift+S session kittens
│   ├── astro_sessions.conf   # Standalone include for session keybindings
│   ├── astro_intro.py        # 10 articulated CPU-only ASCII cat greetings
│   ├── astro.bash            # Managed Bash hook (prompt, greeting, shell integration, nvtop, preexec)
│   ├── astro_prompt.bash     # Scoped RGB PS1 prompt + TUI mode reset
│   └── sessions/default.conf # Default 3x3 agent workspace + monitor column
├── docs/
│   ├── media/                # README SVG banner, topology diagram, screenshots & demo video/WebP
│   └── website.md            # Website QA, artifact rules, capture & Pages deployment guide
├── fonts/
│   └── AstroPaneControls.ttf # Reproducible outline icon font (U+E900-U+E90E)
├── site/                     # Static bilingual website served at https://astro.wutz.io/
├── tests/                    # Unit, safety, concurrency, layout, native parity & Node site tests
├── tools/
│   ├── check.py              # Unified check runner (compile, shell, unit, Node, assets, Xvfb)
│   ├── capture_site.py       # Private kitty/Xvfb capture script for site/assets/workspace.png
│   ├── smoke_test.py         # Real mouse-click integration test on private Xvfb
│   ├── install_bash_hook.py  # Lock-owning installer body & atomic managed .bashrc hook tool
│   ├── build_brand.py        # Rebuild brand SVG/PNG icons via PyGObject/Rsvg/Cairo
│   ├── build_pane_icons.py   # Rebuild fonts/AstroPaneControls.ttf via fontTools
│   ├── check_assets.py       # Reproducible byte-for-byte font & asset validator
│   └── check_site_browser.mjs # Headless Chromium QA harness (themes, viewports, a11y, ASCII perf)
├── .github/workflows/        # checks.yml, kitty-canary.yml (weekly), pages.yml
├── install.sh                # Installer with --restore, --uninstall & staging env vars
└── LICENSE                   # GNU General Public License v3.0 or later
```

---

## Getting Started

### Requirements

- **Linux** with kitty running on **X11 / Xwayland** (`linux_display_server x11`).
- **kitty `0.49.2`** (installed separately). Because `window_title_bar.py` relies on internal APIs (`Boss.handle_window_title_bar_mouse`, `Window._title_bar_screen`, `Pair.serialize`/`unserialize`, `WindowTitleData`), verify with `astro-doctor` after every kitty upgrade.
- **Bash** and **Python 3.10+** (standard library only at runtime; no GPU used for greetings).
- **Clipboard helpers (for image paste):** `wl-clipboard` (`wl-paste` / `wl-copy`) on Wayland or `xclip` on pure X11, plus GNU `timeout` (`coreutils`).
- **Optional:** [`shpool`](https://github.com/shell-pool/shpool) for persistent sessions; `fontTools` to rebuild `AstroPaneControls.ttf`; PyGObject + Rsvg + Cairo to rebuild brand PNGs; `shellcheck`, `Xvfb`, and `libXtst` for full local CI checks.

### Installation & Upgrades

```sh
git clone https://github.com/itmitalles-software/astro.git
cd astro
./install.sh
```

Open **Astro** from your desktop application launcher, or run:

```sh
"$HOME/.local/bin/astro"
```

Add `~/.local/bin` to your `PATH` if you want to invoke `astro`, `astro-session`, and `astro-doctor` directly.

**What `./install.sh` does (no `sudo` required):**

- Takes private install locks via `tools/install_bash_hook.py` and validates every source, target, and `.bashrc` hook marker before modifying user files.
- Moves replaced files into a private (`0700`) timestamped backup directory next to `kitty.conf` (`astro-backup-YYYYMMDD-HHMMSS-PID`).
- Copies `config/` into `~/.config/kitty` (`$KITTY_CONFIG_DIRECTORY`), installs `AstroPaneControls.ttf`, icons (`32`–`512 px` + scalable SVG), `astro.desktop`, and `bin/{astro,astro-session,astro-shell,astro-doctor}` into `~/.local/bin`.
- Adds one managed, kitty-scoped source block (`# >>> Astro greeting >>>`) to `~/.bashrc`, preserving existing symlinks, permissions, and line endings.
- **Preserves `sessions/default.conf` on upgrades** and never closes running panes.

**Reloading, restoring, staging, and uninstalling:**

```sh
# Reload open kitty windows without restarting (press twice when upgrading from an older default binding)
# Keybinding: Ctrl+Shift+F5

# Reset sessions/default.conf to the bundled 3x3 sample (backs up previous file first)
ASTRO_REPLACE_SESSION=1 ./install.sh

# Restore everything from a backup directory printed by the installer
./install.sh --restore ~/.config/kitty/astro-backup-YYYYMMDD-HHMMSS-PID

# Uninstall Astro files and the managed .bashrc hook (keeps sessions/default.conf)
./install.sh --uninstall

# Remove only the managed .bashrc hook block
python3 tools/install_bash_hook.py --remove ~/.bashrc

# Staged install into temporary directories (leaves $HOME untouched)
KITTY_CONFIG_DIRECTORY=/tmp/stage/config \
XDG_DATA_HOME=/tmp/stage/data \
ASTRO_BIN_DIRECTORY=/tmp/stage/bin \
ASTRO_BASHRC=/tmp/stage/bashrc \
./install.sh
```

> [!NOTE]
> At app startup, `bin/astro` seeds `/resume` (no newline) into both clipboard and primary selections with a 2-second deadline (`ASTRO_SEED_CLIPBOARD=off` disables this). Informational kitty flags (`--help`, `--version`, `--debug-*`), `+`/`@` utility modes, and value-less `-c`/`-o` short-option cluster prefixes (which crash kitty `0.49.2`) bypass seeding and are passed straight through.

### Keyboard & Mouse Reference

| Shortcut / Gesture | Action |
| --- | --- |
| `Ctrl+Shift+Enter` / `Ctrl+Alt+A` | Open a new persistent session pane in the current directory |
| `Ctrl+Alt+N` | Open a plain login shell (`/bin/bash --login`) without a session |
| `Ctrl+Alt+S` | Open a pane on a new persistent session (`astro_sessions.conf`) |
| `Ctrl+Alt+Shift+S` | Open the interactive session picker (`astro-session pick`) |
| `Ctrl+Shift+T` | Open a new tab in the current directory |
| `Ctrl+Alt+R` / `Ctrl+Alt+D` | Split right / below in the current directory |
| `Ctrl+Alt+Shift+R` / `Ctrl+Alt+Shift+D` | Add a full-height right column / full-width bottom row |
| `Ctrl+Alt+P` | Cycle pane group (`none → 1 → 2 → 3 → 4 → none`) |
| `Ctrl+Alt+=` / `Ctrl+Alt+Shift+=` | Equalize group widths / heights (or whole tab when ungrouped) |
| `Ctrl+Alt+O` / `Ctrl+Alt+Shift+O` | Copy last command + output / output only |
| `Ctrl+Alt+B` | Jump to the next pane needing attention or with unseen activity |
| `Ctrl+Alt+W` / `Ctrl+Alt+Shift+W` | Save / restore splits workspace (`workspace.json`) |
| `Ctrl+Alt+G` / `Ctrl+Shift+L` | Switch to `grid` layout / cycle layouts |
| `Alt+Space` / `Ctrl+Shift+Z` | Zoom active pane (`stack` layout) and back |
| `Ctrl+Home` | Reset window size and equalize layout |
| `Alt+Arrows` / `Alt+Shift+Arrows` | Move focus to neighboring pane |
| `Alt+1` … `Alt+9` | Jump directly to pane 1–9 |
| `Ctrl+Shift+Space` | Label every visible pane for quick selection |
| `Ctrl+Alt+/` | Open kitty keyboard shortcuts in a new tab |
| `Ctrl+Shift+F5` | Reload `kitty.conf` and refresh cached pane controls |
| `Ctrl+Shift+C` / `Ctrl+Shift+V` | Copy selection / paste clipboard (or upload image/file inside `ssh`) |
| `Ctrl+V` (inside `ssh`) | Upload clipboard image or local file (`text/uri-list`) over SSH |
| Right click | Paste clipboard image as private file path; otherwise paste text (uploads over `ssh`) |
| Middle click | Paste primary text selection even in mouse-aware TUIs |
| Left click on link (inside `ssh`) | Open link on the local desktop even when a remote TUI grabs the mouse |
| `F11` | Toggle fullscreen |

### Configuration & Environment Variables

| Variable / File | Scope | Effect |
| --- | --- | --- |
| `ASTRO_ANIMATION=off` | Shell / `kitty.conf` | Disable startup cat greetings (`off`, `0`, `false`) |
| `REDUCE_MOTION=1` | Shell / `kitty.conf` | Disable startup cat greetings and website motion |
| `NO_COLOR` | Shell | Disable colors in greetings, prompt, and `astro-doctor` (cleared by default in `kitty.conf`) |
| `ASTRO_PROMPT=off` | Shell | Keep your existing `PS1` instead of Astro's prompt colors |
| `ASTRO_SHELL_INTEGRATION=off` | Shell | Skip loading kitty shell integration in `astro-shell` / `shpool` shells |
| `ASTRO_SESSIONS=off` | Shell / `kitty.conf` | Always open plain login shells instead of `shpool` sessions |
| `ASTRO_SEED_CLIPBOARD=off` | `bin/astro` | Skip copying `/resume` into the clipboard on app launch |
| `ASTRO_CLIPBOARD_TIMEOUT` | `bin/astro` | Deadline in positive decimal seconds (max `30`, optional `s`) for seeding (default `2`) |
| `ASTRO_REPLACE_SESSION=1` | `install.sh` | Replace existing `sessions/default.conf` with bundled sample (after backup) |
| `KITTY_CONFIG_DIRECTORY` | Installer / runtime | Override `~/.config/kitty` |
| `XDG_DATA_HOME` | Installer | Override `~/.local/share` |
| `ASTRO_BIN_DIRECTORY` | Installer / `astro-doctor` | Override `~/.local/bin` |
| `ASTRO_BASHRC` | Installer / `astro-doctor` | Override `~/.bashrc` |
| `~/.config/kitty/pane_controls_lang` | Runtime | Pin hover hints and CLI messages to `en` or `de` |
| `~/.config/kitty/astro_session_host` | Runtime | SSH destination hosting shared persistent `shpool` sessions |

---

## Persistent Sessions

Astro uses [`shpool`](https://github.com/shell-pool/shpool) to keep shells alive across pane closes, kitty restarts, and laptop suspends — without replacing kitty's scrollback, splits, mouse handling, or pane headers.

### One-Time Setup on the Session Host

```sh
cargo install shpool
mkdir -p ~/.config/shpool
printf '%s\n' \
  'prompt_prefix = ""' \
  'forward_env = ["TERM", "COLORTERM", "DISPLAY", "WAYLAND_DISPLAY", "LANG", "SSH_AUTH_SOCK"]' \
  > ~/.config/shpool/config.toml
```

- `prompt_prefix = ""` keeps session labels in the pane title bar rather than mutating your shell prompt.
- To keep the daemon independent of the first terminal window, run it as a `systemd --user` unit with socket activation (`ExecStart=%h/.cargo/bin/shpool daemon`), enable linger (`loginctl enable-linger "$USER"`), and add `nodaemonize = true` to `config.toml`.
- **Important systemd setting:** Put `OOMPolicy=continue` under `[Service]` in `shpool.service`! Because every session shares that unit, systemd's default (`stop`) kills *all* sessions if the kernel OOM killer terminates a single process. Run `systemctl --user daemon-reload` to apply it without restarting the daemon.
- If `infocmp xterm-kitty` fails on the session host, copy the terminfo from a kitty pane:
  ```sh
  infocmp -a xterm-kitty | tic -x -o ~/.terminfo /dev/stdin
  ```
- **Connecting from another machine:** Put the SSH destination (key/agent auth without prompt) in `~/.config/kitty/astro_session_host`. The remote host needs `astro-session` in `~/.local/bin` and `astro_meta.py` in `~/.config/kitty` (installed automatically by `./install.sh`). When SSH exits with status `255` after connecting, `bin/astro-shell` retries automatically with `ServerAliveInterval=15` and `ServerAliveCountMax=3`.

---

## CLI Tools Reference

### `astro-doctor`

Read-only installation diagnostic checking `kitty_version`, `kitty_apis`, `installed_files`, `bashrc_hook`, `path`, `clipboard_tools`, and `shpool` (daemon reachability, `OOMPolicy`, `fs.inotify.max_user_instances`, `xterm-kitty` terminfo, and a warning when `>= 10` detached sessions have been prompt-idle for `>= 6h`):

```sh
astro-doctor          # Human-readable summary (EN/DE via pane_controls_lang or locale)
astro-doctor --json   # Machine-readable JSON output
```

### `astro-session`

```sh
astro-session new [--dir DIR] [--name NAME]        # Start (or reattach to) a session
astro-session attach NAME                          # Attach by ID or unique display name (takes over)
astro-session list [--tsv] [--agents] [--detached] [--idle [HOURS]] [--sort {started,activity}]
astro-session label NAME [TEXT] [--clear]          # Set or clear custom label (session-labels.json)
astro-session kill NAME                            # End a session by ID or unique display name
astro-session pick                                 # Interactive picker: Nr, Enter/n [name], /filter, r Nr [label], d Nr, c/q
astro-session prune [--hours 6] [--dry-run]        # End detached prompt-idle sessions (never kills running jobs/agents)
astro-session install-prune-timer [--hours 6] [--remove] [--systemd-dir DIR]
```

### `config/astro_layout.py`

```sh
python3 ~/.config/kitty/astro_layout.py --list          # List saved workspace profiles
python3 ~/.config/kitty/astro_layout.py --export [NAME] # Export saved workspace to native kitty session config
```

### Standalone Kitty Includes

Already have your own kitty config? Include only the parts you want:

- `config/ssh_input.conf` + `config/astro_clipboard.py` + `config/astro_remote.py` for clipboard image paste, SSH uploads, and SSH link clicks.
- `config/astro_sessions.conf` + `config/astro_sessions.py` for `Ctrl+Alt+S` / `Ctrl+Alt+Shift+S` persistent sessions.

---

## Testing & Development

### Standard Checks & Full Private Integration

```sh
# Syntax compile, shell syntax + ShellCheck (when installed), kitty unit tests, Node site tests & whitespace
python3 tools/check.py

# Full CI-equivalent suite: mandatory ShellCheck, reproducible asset rebuild, private Xvfb mouse-click tests
python3 tools/check.py --require-shellcheck --assets --integration

# Unit tests only via kitty's Python runtime
kitty +runpy 'import unittest; r = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover("tests")); raise SystemExit(not r.wasSuccessful())'
```

GitHub Actions (`.github/workflows/checks.yml`) pins kitty `0.49.2` by SHA-256 and runs `python3 tools/check.py --require-shellcheck --assets --integration` on every push and pull request. `.github/workflows/kitty-canary.yml` runs weekly (Mondays 06:00 UTC) against the latest upstream kitty release so internal API changes surface early.

### Website Preview & Checks

See [docs/website.md](docs/website.md) for full browser QA, accessibility, and deployment notes.

```sh
python3 -m http.server 8080 --bind 127.0.0.1 --directory site
python3 .github/check-site.py
python3 -m unittest discover -s tests -p 'test_site*.py' -v
node --test tests/site/*.test.mjs
```

`tools/capture_site.py` recreates `site/assets/workspace.png` inside a completely isolated temporary `HOME`, `XDG_*`, and private Xvfb display without touching the desktop or launching real agents.

---

## Brand Assets & Icon Font

- Canonical brand artwork lives in `assets/`: [`assets/astro.svg`](assets/astro.svg) (app icon, head centered at 448 of 512 canvas units on a transparent background), [`assets/astro-logo.svg`](assets/astro-logo.svg) (self-contained wordmark), and PNG exports at `32`, `64`, `128`, `256`, and `512` pixels.
- Copies under `site/assets/` are verified unchanged by `tests/test_asset_copies.py`.
- Rebuild brand PNGs (requires system Python with PyGObject, Rsvg, and Cairo):
  ```sh
  /usr/bin/python3 tools/build_brand.py
  ```
- Rebuild the reproducible outline icon font `fonts/AstroPaneControls.ttf` (`U+E900`–`U+E90E`, requires `fontTools`):
  ```sh
  python3 tools/build_pane_icons.py fonts/AstroPaneControls.ttf
  ```

---

## Project Status, Limitations & Security Notes

- **Supported kitty version:** Tested and CI-pinned on **kitty `0.49.2`**. Internal kitty APIs can change across minor/major releases; run `astro-doctor` after upgrading kitty and watch the weekly Kitty Canary workflow.
- **Wayland vs. X11:** Default config uses `linux_display_server x11` (works under Xwayland). Headless Sway testing passed core controls, splits, reload, clipboard, and dummy-agent badges ([issue #1](https://github.com/itmitalles-software/astro/issues/1)), but hover hints remain X11-only and real GNOME/KDE native Wayland desktops are not yet verified.
- **Clipboard read policy:** `config/kitty.conf` sets `clipboard_control write-clipboard write-primary read-clipboard read-primary-ask`. Programs inside Astro — **including remote programs running over SSH** — can read the normal system clipboard without a confirmation prompt. Only run trusted software when sensitive data is on the clipboard. Primary-selection reads remain ask-first, and paste-safety confirmations remain enabled.
- **Nested SSH:** Only the outermost `ssh` client is visible to the pane, so an SSH screenshot upload targets the first hop host.
- **Installer restore scope:** Backup/restore covers files replaced during `./install.sh`, not full filesystem CAS or power-loss transactions.

---

## License

Copyright (C) 2026 itmitalles.de

Astro is free software: you can redistribute it and/or modify it under the terms of the **GNU General Public License** as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version. See [LICENSE](LICENSE).

Self-hosted website fonts (`Chivo` and `IBM Plex Mono`) are licensed under the SIL Open Font License; provenance and license files are included in `site/assets/fonts/`.
