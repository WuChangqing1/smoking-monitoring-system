"""Publish bounded, read-only telemetry. No HTTP listener or SSH credentials."""

import json
import os
import time
from pathlib import Path
from server import Monitor

FIELDS = "ts cpu rx tx connections sent resent ratio latency online".split()


def publish(monitor, folder):
    rows = []
    for r in monitor.history("edge", 60):
        row = {k: r.get(k) for k in FIELDS}
        if r.get("mem_total"):
            row["memory"] = round(100 * r["mem_used"] / r["mem_total"], 1)
        rows.append(row)
    tmp = folder / ".latest.tmp"
    tmp.write_text(json.dumps(rows, separators=(",", ":"), allow_nan=False))
    tmp.replace(folder / "latest.json")


if __name__ == "__main__":
    target = Path(os.environ["PULSE_DIR"])
    server = dict(id="edge", name="Fengz", mode="local", enabled=True)
    monitor = Monitor(dict(interval=5, servers=[server]), "private.sqlite3")
    while True:
        start = time.monotonic()
        monitor.cycle()
        publish(monitor, target)
        time.sleep(max(1, 5 - (time.monotonic() - start)))
