import unittest, tempfile, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from server import parse_sample, tcp_delta, Monitor
from publish import publish


class NetworkTests(unittest.TestCase):
    def test_counters(self):
        s = parse_sample(
            "CPU cpu 10 0 10 80 0 0 0 0\nMEM 1048576 524288\nLOAD 1\nNET 0 0\nTCP 42 5000 102"
        )
        self.assertEqual(s["connections"], 42)
        self.assertEqual(
            tcp_delta(s["tcp_ticks"], (4900, 100)), dict(sent=100, resent=2, ratio=2)
        )

    def test_reset(self):
        self.assertEqual(tcp_delta((2, 0), (50, 1)), {})
        self.assertEqual(tcp_delta((1, 1), None), {})

    def test_idle(self):
        self.assertIsNone(tcp_delta((50, 1), (50, 1))["ratio"])

    def test_public_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            m = Monitor(
                dict(
                    interval=5,
                    servers=[
                        dict(id="edge", mode="demo", enabled=True, name="private")
                    ],
                ),
                base / "db",
            )
            m.cycle()
            publish(m, base)
            row = json.loads((base / "latest.json").read_text())[0]
            self.assertEqual(
                set(row),
                set(
                    "ts cpu rx tx connections sent resent ratio latency online memory".split()
                ),
            )
            self.assertNotIn("private", str(row))


if __name__ == "__main__":
    unittest.main(verbosity=2)

