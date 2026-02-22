#!/usr/bin/env python3
"""Entry point for running the Heartbeat Task Manager MCP server."""

import sys
from pathlib import Path

# Add src directory to path
src_dir = Path(__file__).parent / "src"
sys.path.insert(0, str(src_dir))

from src.server import main

if __name__ == "__main__":
    main()
