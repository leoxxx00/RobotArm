#!/usr/bin/env python3
"""Keep the original setup.py entry point for the Raspberry Pi tutorials."""
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    installer = Path(__file__).resolve().with_name("install.sh")
    os.execvp("bash", ["bash", str(installer), *sys.argv[1:]])
