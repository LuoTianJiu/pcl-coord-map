#!/usr/bin/env python3
"""Trigger sync_map.py every 30 seconds from 20:00 to 21:00 (server local time).

Started by cron at 20:00. Each trigger is non-blocking; sync_map.py's own
sync.lock ensures overlapping runs are skipped instead of queued.
"""
from __future__ import annotations

import datetime
import os
import subprocess
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PYTHON = os.path.join(BASE_DIR, "venv", "bin", "python")
SYNC_MAP = os.path.join(BASE_DIR, "sync_map.py")


def log(msg: str) -> None:
    print(time.strftime("%Y-%m-%d %H:%M:%S"), msg, flush=True)


def main() -> int:
    now = datetime.datetime.now()
    end = now.replace(hour=21, minute=0, second=0, microsecond=0)
    if now >= end:
        end += datetime.timedelta(days=1)
    if now < now.replace(hour=20, minute=0, second=0, microsecond=0):
        log("sync_burst started before 20:00, exiting")
        return 0

    log("sync_burst start: every 30s until 21:00")
    while True:
        now_dt = datetime.datetime.now()
        if now_dt >= end:
            break
        if PYTHON and os.path.exists(PYTHON):
            subprocess.Popen([PYTHON, SYNC_MAP])
        else:
            subprocess.Popen([sys.executable, SYNC_MAP])
        now = time.time()
        next_tick = (int(now) // 30 + 1) * 30
        time.sleep(max(0.05, next_tick - now))
    log("sync_burst done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
