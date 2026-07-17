import os
import sys
import argparse

# Bootstrap path configuration to support both package and script execution styles (like PyInstaller)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydm.cli import run_cli_download
from pydm.gui import run_gui

def parallel_downloader(url, output=None, connections=8, speed_limit_kb=None):
    """Programmatic API interface for starting parallel downloads from Python scripts or CLI."""
    run_cli_download(url, output_filename=output, connections=connections, speed_limit_kb=speed_limit_kb)

def main():
    parser = argparse.ArgumentParser(description="PyDM - Python Multi-threaded Download Manager.")
    parser.add_argument("url", nargs="?", help="Direct download link/URL to download via CLI", default=None)
    parser.add_argument("-o", "--output", help="Output filename override", default=None)
    parser.add_argument("-c", "--connections", help="Number of parallel download connections", type=int, default=8)
    parser.add_argument("-s", "--speed-limit", help="Speed limit in KB/s (0 for unlimited)", type=int, default=None)
    
    args = parser.parse_args()

    if args.url:
        parallel_downloader(args.url, args.output, args.connections, args.speed_limit)
    else:
        # Launch modern CustomTkinter GUI Dashboard
        run_gui()

if __name__ == "__main__":
    main()