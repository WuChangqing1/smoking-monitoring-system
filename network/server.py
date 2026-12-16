from contextlib import contextmanager
import argparse, csv, json, math, re, sqlite3, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

ROOT = Path(__file__).resolve().parent
SCRIPT = (ROOT / "sample.sh").read_text()


def parse_sample(text):
    result = {"gpus": []}
    for line in text.splitlines():
        key, _, value = line.partition(" ")
        if key == "CPU":
            fields = list(map(int, value.split()[1:9]))
            result["cpu_ticks"] = [sum(fields), fields[3] + fields[4]]
        elif key == "MEM":
            total, available = map(int, value.split())
            result.update(
                mem_total=round(total / 1048576, 2),
                mem_used=round((total - available) / 1048576, 2),
            )
        elif key == "LOAD":
            result["load"] = float(value.split()[0])
        elif key == "NET":
            result["net_ticks"] = list(map(int, value.split()))
        elif key == "TCP":
            result["connections"], sent, resent = map(int, value.split())
            result["tcp_ticks"] = (sent, resent)
        elif key == "GPU":
            try:
                i, name, util, used, total, temp = next(
                    csv.reader([value], skipinitialspace=True)
                )
                num = lambda v: (
                    None if not re.fullmatch(r"\d+(\.\d+)?", v.strip()) else float(v)
                )
                used, total = num(used), num(total)
                result["gpus"].append(
                    dict(
                        index=int(i),
                        name=name,
                        util=num(util),
                        used=None if used is None else round(used / 1024, 2),
                        total=None if total is None else round(total / 1024, 2),
                        temp=num(temp),
                    )
                )
            except (ValueError, IndexError):
                continue
    if not all(
        k in result for k in ("cpu_ticks", "mem_total", "mem_used", "load", "net_ticks")
    ):
        raise ValueError("Incomplete Linux sample")
    return result


def tcp_delta(current, previous):
    """Use segment counters from the same network namespace."""
    if not current or not previous:
        return {}
    sent, resent = [a - b for a, b in zip(current, previous)]
    if min(sent, resent) < 0:
        return {}
    return dict(
        sent=sent, resent=resent, ratio=round(100 * resent / sent, 3) if sent else None
    )


class Monitor:
    def __init__(self, config, db):
        self.config = config
        self.db = db
        self.lock = threading.RLock()
        self.previous = {}
        self.latest = {}
        self.stop = threading.Event()
        ids = [s["id"] for s in config["servers"]]
        if len(set(ids)) != len(ids) or not all(
            re.fullmatch(r"[A-Za-z0-9_-]+", i) for i in ids
        ):
            raise ValueError("Invalid or duplicate server id")
        for s in config["servers"]:
            if s["mode"] not in ("demo", "local", "ssh"):
                raise ValueError("Invalid mode")
            if s["mode"] == "ssh" and not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9_.-]*", s["alias"]
            ):
                raise ValueError("Use an SSH config alias")
        with self.connect() as c:
            c.execute(
                "CREATE TABLE IF NOT EXISTS samples(id TEXT, ts INTEGER, data TEXT, PRIMARY KEY(id,ts))"
            )
            c.execute("CREATE INDEX IF NOT EXISTS by_time ON samples(ts)")

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    def sample(self, s):
        t = time.time()
        mode = s["mode"]
        ident = s["id"]
        base = dict(id=ident, name=s["name"], mode=mode, ts=int(t), online=True)
        if not s["enabled"]:
            self.previous.pop(ident, None)
            return dict(base, online=False, paused=True, gpus=[])
        try:
            if mode == "demo":
                count = s.get("cards", 4)
                big = count > 4
                total = 48 if big else 24
                vals = (
                    [24.5, 1.6, 1.2, 38.1, 43.9, 17.6, 44.7, 42.1]
                    if big
                    else [0.014, 15.2, 4.1, 3.2]
                )
                gpus = [
                    dict(
                        index=i,
                        name="NVIDIA " + s["name"],
                        util=round(
                            max(
                                0,
                                min(
                                    100,
                                    [0, 56, 0, 58, 0, 16, 69, 1][i % 8]
                                    + 13 * math.sin(t / 8 + i),
                                ),
                            )
                        ),
                        used=vals[i % len(vals)],
                        total=total,
                        temp=round(38 + i * 3 + 7 * math.sin(t / 30 + i)),
                    )
                    for i in range(count)
                ]
                sent = 1200 + int(300 * math.sin(t / 4))
                resent = 55 if t % 90 < 15 else int(3 + 2 * math.sin(t / 5))
                return dict(
                    base,
                    connections=int(65 + 15 * math.sin(t / 10)),
                    sent=sent,
                    resent=resent,
                    ratio=round(100 * resent / sent, 3),
                    cpu=round(39 + 9 * math.sin(t / 9 + count)),
                    mem_total=440.7 if big else 125.5,
                    mem_used=153.3 if big else 42.1,
                    load=round(25 + count * 3 + math.sin(t / 15), 2),
                    latency=round(12 + 3 * math.sin(t / 5)),
                    rx=round(140 + 80 * math.sin(t / 11), 1),
                    tx=round(60 + 20 * math.cos(t / 6), 1),
                    gpus=gpus,
                )
            cmd = (
                ["sh", "-s"]
                if mode == "local"
                else [
                    "ssh",
                    "-o",
                    "BatchMode=yes",
                    "-o",
                    "StrictHostKeyChecking=yes",
                    "-o",
                    "ConnectTimeout=4",
                    s["alias"],
                    "sh",
                    "-s",
                ]
            )
            start = time.monotonic()
            p = subprocess.run(
                cmd, input=SCRIPT, text=True, capture_output=True, timeout=8, check=True
            )
            elapsed = round((time.monotonic() - start) * 1000)
            data = parse_sample(p.stdout)
            now = time.monotonic()
            old = self.previous.get(ident)
            self.previous[ident] = (
                now,
                data["cpu_ticks"],
                data["net_ticks"],
                data.get("tcp_ticks"),
            )
            cpu = rx = tx = None
            if old:
                dt = now - old[0]
                total = data["cpu_ticks"][0] - old[1][0]
                idle = data["cpu_ticks"][1] - old[1][1]
                if total > 0 and 0 <= idle <= total:
                    cpu = round(100 * (total - idle) / total, 1)
                if dt > 0:
                    rx, tx = [
                        round((a - b) / dt / 1024, 2) if a >= b else None
                        for a, b in zip(data["net_ticks"], old[2])
                    ]
            return dict(
                base,
                connections=data.get("connections"),
                **tcp_delta(data.get("tcp_ticks"), old[3] if old else None),
                cpu=cpu,
                mem_total=data["mem_total"],
                mem_used=data["mem_used"],
                load=data["load"],
                latency=elapsed,
                rx=rx,
                tx=tx,
                gpus=data["gpus"],
            )
        except (IndexError, OSError, subprocess.SubprocessError, ValueError) as e:
            self.previous.pop(ident, None)
            return dict(base, online=False, error=type(e).__name__, gpus=[])

    def cycle(self):
        with self.lock:
            servers = [dict(s) for s in self.config["servers"]]
        with ThreadPoolExecutor(max_workers=8) as pool:
            rows = list(pool.map(self.sample, servers))
        with self.lock:
            enabled = {s["id"]: s["enabled"] for s in self.config["servers"]}
            rows = [
                r if enabled[r["id"]] else dict(r, online=False, paused=True, gpus=[])
                for r in rows
            ]
            self.latest = {r["id"]: r for r in rows}
            with self.connect() as c:
                for r in rows:
                    if not r.get("paused"):
                        c.execute(
                            "INSERT OR REPLACE INTO samples VALUES(?,?,?)",
                            (r["id"], r["ts"], json.dumps(r)),
                        )
                c.execute(
                    "DELETE FROM samples WHERE ts < ?", (int(time.time()) - 7 * 86400,)
                )

    def run(self):
        while not self.stop.is_set():
            self.cycle()
            self.stop.wait(max(1, self.config["interval"]))

    def snapshot(self):
        with self.lock:
            return {
                "interval": self.config["interval"],
                "servers": [
                    self.latest.get(
                        s["id"],
                        dict(
                            id=s["id"],
                            name=s["name"],
                            mode=s["mode"],
                            online=False,
                            paused=not s["enabled"],
                            gpus=[],
                        ),
                    )
                    for s in self.config["servers"]
                ],
            }

    def history(self, ident, minutes):
        with self.connect() as c:
            rows = c.execute(
                "SELECT data FROM (SELECT ts,data FROM samples WHERE id=? AND ts>=? ORDER BY ts DESC LIMIT 86401) ORDER BY ts",
                (ident, int(time.time()) - minutes * 60),
            ).fetchall()
        return [json.loads(x[0]) for x in rows]

    def toggle(self, ident, enabled):
        with self.lock:
            for s in self.config["servers"]:
                if s["id"] == ident:
                    s["enabled"] = enabled
                    if not enabled:
                        self.latest[ident] = dict(
                            id=ident,
                            name=s["name"],
                            mode=s["mode"],
                            online=False,
                            paused=True,
                            gpus=[],
                        )
                    return True
        return False


def handler(monitor):
    class Handler(BaseHTTPRequestHandler):
        def reply(self, status, body, ctype="application/json; charset=utf-8"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            p = urlsplit(self.path)
            q = parse_qs(p.query)
            if p.path == "/api/status":
                return self.reply(200, monitor.snapshot())
            if p.path == "/api/config":
                with monitor.lock:
                    return self.reply(200, monitor.snapshot())
            if p.path == "/api/history":
                try:
                    minutes = max(1, min(1440, int(q.get("minutes", ["60"])[0])))
                except ValueError:
                    return self.reply(400, {"error": "Invalid minutes"})
                ident = q.get("id", [""])[0]
                return self.reply(200, monitor.history(ident, minutes))
            files = {
                "/": ("index.html", "text/html; charset=utf-8"),
                "/style.css": ("style.css", "text/css; charset=utf-8"),
                "/app.js": ("app.js", "text/javascript; charset=utf-8"),
            }
            if p.path in files:
                fn, ct = files[p.path]
                return self.reply(200, (ROOT / "web" / fn).read_bytes(), ct)
            return self.reply(404, {"error": "Not found"})

        def do_POST(self):
            if self.path != "/api/toggle":
                return self.reply(404, {"error": "Not found"})
            origin = self.headers.get("Origin")
            host = self.headers.get("Host")
            if origin and origin not in ("http://" + str(host),):
                return self.reply(403, {"error": "Origin denied"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if (
                    not 0 < n <= 4096
                    or self.headers.get_content_type() != "application/json"
                ):
                    raise ValueError()
                data = json.loads(self.rfile.read(n))
                ident = data["id"]
                enabled = data["enabled"]
                if not isinstance(ident, str) or type(enabled) is not bool:
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                return self.reply(400, {"error": "Invalid body"})
            return self.reply(
                200 if monitor.toggle(ident, enabled) else 404,
                {"ok": ident in [s["id"] for s in monitor.config["servers"]]},
            )

        def log_message(self, *args):
            pass

    return Handler


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--config", type=Path, default=ROOT / "config.json")
    p.add_argument("--db", type=Path, default=ROOT / "history.sqlite3")
    a = p.parse_args()
    config = json.loads(a.config.read_text(encoding="utf-8"))
    m = Monitor(config, a.db)
    worker = threading.Thread(target=m.run, daemon=True)
    worker.start()
    server = ThreadingHTTPServer(("127.0.0.1", a.port), handler(m))
    print(f"Server Pulse Web: http://127.0.0.1:{a.port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        m.stop.set()
        server.server_close()


if __name__ == "__main__":
    main()
