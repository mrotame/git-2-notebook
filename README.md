# Repo Notebook Sync

An **Antigravity** plugin and Python CLI tool that bundles entire repositories in memory and syncs source code and documents to **Gemini Notebook** via [`gemini-notebook-mcp-cli`](https://github.com/jacob-bd/gemini-notebook-mcp-cli).

Designed for architectural research, implementation planning, and agent-assisted development workflows without cluttering your repository with temporary files.

---

## Prerequisites

- **Python 3.10+**
- **Git** (used to install `nlm` and evaluate `.gitignore` rules)
- **Antigravity** *(optional, if using as a plugin/skill)*

---

## Installation

### As an Antigravity Plugin

Directly from GitHub:

```bash
agy plugin install [https://github.com/](https://github.com/)<your-username>/<your-repo>
```

Or from a local clone:

```bash
git clone [https://github.com/](https://github.com/)<your-username>/<your-repo>.git
cd <your-repo>
agy plugin install .
```

### Standalone CLI (without Antigravity)

Clone the repository and run `skills/sync-notebook/scripts/main.py` with Python 3 from the root of the project you want to sync.

---

## Usage

### 1. Via Antigravity (Skill)

Open any project in Antigravity and ask:

> Sync this repository with Gemini Notebook

To target a specific notebook (and save the setting in the project):

> Sync this repository to the "Backend Architecture" notebook

To include supported images or audio files:

> Sync this repository with Gemini Notebook including images

### 2. Via Terminal (CLI)

Run from the root of the project you want to sync:

```bash
python3 /path/to/skills/sync-notebook/scripts/main.py
```

#### Available Options

| Flag | Description | Default |
| :--- | :--- | :--- |
| `--repo-dir <path>` | Path to the repository to sync | Current working directory (`os.getcwd()`) |
| `--notebook <name>` | Gemini Notebook name (automatically saved to `AGENTS.md` or `CLAUDE.md`) | Saved config or folder name |
| `--include-images` | Include supported image files (`.png`, `.jpg`, `.webp`, etc.) | Disabled |
| `--include-audio` | Include supported audio files (`.mp3`, `.wav`, `.m4a`, etc.) | Disabled |
| `--no-gitignore` | Disable `.gitignore` filtering during scanning | `.gitignore` enabled |
| `--auto-login` | Automatically open the browser via `nlm login` if no active session is found | Disabled |

The output is always a **structured JSON** payload on `stdout` containing the operation status, file/word counts, and details of deleted and uploaded sources.

---

## Notebook Name Resolution

The script determines which Gemini Notebook to use in the following priority order:

1. **`--notebook "<name>"` flag:** Uses the provided name and writes `NotebookLM: <name>` to `AGENTS.md` (if it exists), otherwise `CLAUDE.md` (if it exists), or creates `AGENTS.md`.
2. **Existing configuration file:** Reads the `NotebookLM: <name>` line from `AGENTS.md` or `CLAUDE.md`.
3. **Repository folder name:** Automatic fallback if no notebook name has been configured.

If no notebook with the resolved name exists in your account, the script creates one automatically.

---

## Authentication

This plugin shares local credentials with the `gemini-notebook-mcp-cli` MCP server (stored in `~/.notebooklm-mcp-cli/profiles/`).

- If you already use the authenticated MCP server on your machine, no extra login is required.
- If there is no active session (or cookies have expired), the script returns `"status": "auth_required"` before scanning the repository.
- To authenticate once from the terminal:

```bash
nlm login --storage protected
```

Or run the script with `--auto-login` to open the browser and automatically continue syncing after login completes.

---

## Key Features

- **Smart in-memory bundling:** Concatenates text files into structured Markdown with a full repository tree at the top and automatic syntax highlighting detection (dynamically adjusting code fences when files contain backticks).
- **Balanced splitting with zero context loss:** Enforces conservative per-source limits (**300,000 words** and **50 MB**), avoiding both oversized sources and excessive fragmentation. Individual files are only split if a single file exceeds the limit on its own.
- **Built-in safety filters:** Automatically ignores environment, dependency, and build directories (`venv`, `.venv`, `node_modules`, `.git`, `dist`, `build`, `target`, `vendor`, etc.), secret files (`.env`, `*.pem`, `*.key`, `id_rsa` — while preserving `.env.example`), lockfiles (`package-lock.json`, `uv.lock`, `Cargo.lock`, etc.), and `.gitignore` rules.
- **Native Gemini Notebook file support:** Automatically uploads supported documents (`.pdf`, `.docx`, `.pptx`, `.epub`). Images and audio files are disabled by default to preserve source slots and can be enabled on demand.
- **Safe resync:** Every uploaded source is prefixed with `[repo-sync] <repo-name>-`. On subsequent syncs, only previously managed sources for that repository are removed — your manual research, articles, and other repositories in the same notebook remain untouched.
- **Zero external Python dependencies:** Uses only the Python 3.10+ standard library and automatically installs the `nlm` CLI (`uv` → `pipx` → `pip`) if it is not already available.
- **Zero disk clutter:** Uploaded files are written to an ephemeral temporary directory and deleted automatically once execution finishes.

---

## Project Structure

```text
.
├── plugin.json
├── README.md
├── .gitignore
├── skills/
│   └── sync-notebook/
│       ├── SKILL.md
│       └── scripts/
│           ├── main.py              # Main orchestrator and CLI entry point
│           ├── nlm_installer.py     # Checks and installs gemini-notebook-mcp-cli
│           ├── nlm_auth.py          # Session verification and login handling
│           ├── repo_scanner.py      # Scans repo while filtering secrets, lockfiles, and .gitignore
│           ├── markdown_bundler.py  # Bundles text files into balanced Markdown sources
│           └── nlm_sync.py          # Finds/creates notebook, cleans managed prefix, and uploads sources
└── tests/
    ├── test_nlm_installer.py
    ├── test_nlm_auth.py
    ├── test_repo_scanner.py
    ├── test_markdown_bundler.py
    └── test_nlm_sync.py
```

---

## Tests

The project relies solely on Python's built-in `unittest` module. Run the full test suite with:

```bash
python3 -m unittest discover -s tests -v
```
