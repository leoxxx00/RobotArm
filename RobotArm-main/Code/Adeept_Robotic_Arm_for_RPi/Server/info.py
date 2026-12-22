#!/usr/bin/env python3
"""System metrics for the bundled controller."""
from pathlib import Path

import psutil


def get_cpu_tempfunc():
    try:
        temperature = Path("/sys/class/thermal/thermal_zone0/temp").read_text()
        return str(round(float(temperature) / 1000, 1))
    except (OSError, ValueError):
        return "N/A"


def get_cpu_use():
    return str(psutil.cpu_percent())


def get_ram_info():
    return str(psutil.virtual_memory().percent)
