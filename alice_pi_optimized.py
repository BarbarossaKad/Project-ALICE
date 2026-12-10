#!/usr/bin/env python3
"""
ALICE - Raspberry Pi launcher

The Pi no longer needs a separate copy of ALICE: the main code detects a
Raspberry Pi and switches to the "pi" hardware profile by itself (shorter
prompts and replies, fewer remembered exchanges, low-memory model loading),
so `python start_console.py` and `python start_web.py` work on a Pi as is.

This launcher is kept for anyone used to running it. It always uses the pi
profile, and keeps using the Pi edition's own files so nothing is lost:
  alice_config_pi.yaml   settings
  alice_memory_pi.db     conversations and remembered facts
  alice_pi.log           log
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from alice_core import console_interface

PI_FILES = {
    "config_path": "alice_config_pi.yaml",
    "db_path": "alice_memory_pi.db",
    "log_path": "alice_pi.log",
}

if __name__ == "__main__":
    print("Starting ALICE on Raspberry Pi...")
    console_interface(hardware_profile="pi", **PI_FILES)
