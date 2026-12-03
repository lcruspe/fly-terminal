import sys
from pathlib import Path
import threading
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "macos"))
import gateway_metrics as gm


TOP = """Processes: 10 total
CPU usage: 10.0% user, 10.0% sys, 80.0% idle
PID COMMAND %CPU
1 old 999.0
Processes: 10 total
CPU usage: 15.0% user, 5.0% sys, 80.0% idle
PID COMMAND %CPU
20 top 90.0
100 Window Server 280.0
101 qemu 180.0
102 Chrome 120.0
103 python3 80.0
104 caddy 30.0
105 other 29.0
0 kernel_task 10.0
"""


class GatewayMetricsTests(unittest.TestCase):
    def test_second_sample_sorted_and_normalized(self):
        cpu, rows = gm.parse_top(TOP, 10, 20)
        self.assertEqual(cpu, 20)
        self.assertEqual([r["name"] for r in rows], ["Window Server", "qemu", "Chrome", "python3", "caddy"])
        self.assertEqual([r["cpu"] for r in rows], [28, 18, 12, 8, 3])
        self.assertNotIn(20, [r["pid"] for r in rows])
        self.assertNotIn(1, [r["pid"] for r in rows])

    def test_incomplete_sample_fails(self):
        for output in ("", TOP.split("Processes: 10 total", 2)[1], TOP.rsplit("PID COMMAND", 1)[0]):
            with self.assertRaises(ValueError):
                gm.parse_top(output, 10, 20)

    def test_executable_basename_only(self):
        class Result:
            stdout = "  123 /Applications/Google Chrome.app/Contents/MacOS/Google Chrome\n  456 python3\n"
        with patch.object(gm.subprocess, "run", return_value=Result()) as run:
            self.assertEqual(gm.process_names([123, 456]), {123: "Google Chrome", 456: "python3"})
            self.assertEqual(run.call_args.args[0][-1], "pid=,comm=")

    def test_shared_cache_and_failed_collection(self):
        sample = {"ok": True, "cpu": 20.1, "processes": []}
        with patch.object(gm, "_cached", None), patch.object(gm, "_cached_at", 0), patch.object(gm, "collect_cpu", return_value=sample) as collect:
            results = []
            threads = [threading.Thread(target=lambda: results.append(gm.cpu_snapshot())) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
            self.assertEqual(results, [sample] * 4)
            collect.assert_called_once()
            with patch.object(gm, "_cached_at", -100), patch.object(gm, "collect_cpu", side_effect=ValueError):
                with self.assertRaises(ValueError):
                    gm.cpu_snapshot()


if __name__ == "__main__":
    unittest.main()
