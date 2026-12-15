"""Thin CLI entry point: add this folder to sys.path, call the runner."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from evalkit.runner import main

if __name__ == "__main__":
    sys.exit(main())
