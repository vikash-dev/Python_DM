# PyDM - Python Download Manager

PyDM is a high-performance, multi-threaded download manager written in Python. It mimics IDM's (Internet Download Manager) dynamic segmented delivery by splitting file downloads into multiple parallel connections using HTTP Range Requests, and provides a gorgeous dark-themed desktop dashboard using CustomTkinter as well as a robust CLI interface using `tqdm`.

---

## Key Features

- **🚀 Segmented Threaded Downloads**: Parallel multi-threaded downloading with custom thread count configurations (up to 32 connections).
- **🎨 Modern Dark Dashboard GUI**: Sleek desktop application built with `customtkinter`, featuring:
  - Add download modals with auto-extracting filenames.
  - Active and history download table (Size, Status, Progress, Transfer Speed, ETA, Date Added).
  - Real-time **Thread Progress Visualizer** displaying individual segment downloads.
  - Interactive settings panel.
- **🔄 Session & System-Wide Persistence**: State is stored in `~/.pydm_state.json`, allowing downloads to be paused, the app or CLI terminated, and resumed later without losing progress.
- **⏳ Fine-Grained Speed Limiter**: Limit download speed globally in KB/s via a token-bucket rate limiter.
- **💻 CLI Mode**: Lightweight command-line interface with a clean `tqdm` progress bar and graceful interrupt/resume support.
- **📦 Programmatic Python API**: Integrate PyDM's download engine directly into your Python scripts.

---

## Project Structure

```
pydm_project/
├── .gitignore             # Ignored venv, cache, builds, and partial downloads
├── PyDM.spec              # PyInstaller configuration for packaging
├── README.md              # Documentation and guide
├── requirements.txt       # Project dependencies
└── pydm/
    ├── __init__.py        # Package exports
    ├── core.py            # Core engine, workers, rate limiting & state database
    ├── cli.py             # CLI application & progress bar visualizer
    ├── gui.py             # CustomTkinter dashboard panel & dialogs
    └── downloader.py      # Entrypoint parser and router
```

---

## Installation & Setup

### Prerequisites
- Python 3.8 or higher is recommended.

### 1. Setup Virtual Environment (Optional but Recommended)
```bash
python -m venv venv
# On Windows
venv\Scripts\activate
# On macOS/Linux
source venv/bin/activate
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

---

## Usage Guide

### 1. Graphical User Interface (GUI)
Launch the desktop dashboard:
```bash
python -m pydm.downloader
```
*   **Add URL**: Click `➕ Add URL`, paste the link, choose the destination directory and thread count.
*   **Resume/Pause/Remove**: Select any download from the table and use the toolbar buttons.
*   **Speed Limiter & Options**: Adjust default save paths, connection limits, and speed limits inside `⚙️ Settings`.

### 2. Command Line Interface (CLI)
Download a file directly from your terminal:
```bash
python -m pydm.downloader <URL> [options]
```

#### CLI Options:
*   `-o`, `--output` : Override the output filename.
*   `-c`, `--connections` : Set number of parallel threads (default: 8).
*   `-s`, `--speed-limit` : Limit download speed in KB/s (default: unlimited).

#### Examples:
*   **Basic Download**:
    ```bash
    python -m pydm.downloader https://speed.hetzner.de/100MB.bin
    ```
*   **Custom Connections & Speed Limit (2MB/s = 2048 KB/s)**:
    ```bash
    python -m pydm.downloader https://speed.hetzner.de/100MB.bin -o test.bin -c 16 -s 2048
    ```
*   **Pausing & Resuming**:
    Press `Ctrl+C` in the terminal to pause. Running the same command again will automatically detect the partial progress and resume.

### 3. Programmatic Python API
Use PyDM inside other Python programs:
```python
from pydm import parallel_downloader

# Starts parallel download in the current thread
parallel_downloader(
    url="https://speed.hetzner.de/100MB.bin",
    output="my_file.bin",
    connections=8,
    speed_limit_kb=1024  # Limit to 1 MB/s
)
```

---

## Packaging as Standalone Executable
You can package the application into a standalone `.exe` using PyInstaller:
```bash
pyinstaller PyDM.spec
```
The compiled executable will be located in the `dist/` directory.