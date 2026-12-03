#!/usr/bin/env python3
"""Entry point for Influencer Radar.

Usage:
    python3 scripts/radar.py <command> [options]
    python3 scripts/radar.py --help

Run from the repository root (or pass --config / --db paths).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from radar.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
