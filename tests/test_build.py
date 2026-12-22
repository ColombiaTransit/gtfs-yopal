import csv
import math
import sys
import unittest
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_gtfs as b


def dist(a, c):
    return math.hypot((a[0] - c[0]) * 110580, (a[1] - c[1]) * 110840)

LINES, PATTERNS = 7, 7


class FeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.t = b.build(date(2026, 12, 22))
        cls.stops = {s["stop_id"]: (float(s["stop_lat"]), float(s["stop_lon"])) for s in cls.t["stops"]}
        cls.lines, cls.patterns = defaultdict(list), defaultdict(list)
        for p in cls.t["shapes"]:
            cls.lines[p["shape_id"]].append((float(p["shape_dist_traveled"]), float(p["shape_pt_lat"]), float(p["shape_pt_lon"])))
        for r in b.read("patterns"):
            cls.patterns[r["pattern_id"]].append((r["stop_id"], float(r["shape_dist_traveled"])))

    def test_counts(self):
        self.assertEqual((len(self.t["routes"]), len(self.patterns), len(self.lines)), (LINES, PATTERNS, PATTERNS))
        self.assertEqual({s["stop_id"] for s in self.t["stop_times"]}, set(self.stops))
        for pid, stops in self.patterns.items():
            self.assertGreaterEqual(len(stops), 40, pid)

    def test_stops_lie_on_their_line(self):
        for pid, stops in self.patterns.items():
            line = self.lines[pid]
            for sid, s in stops:
                i = max(1, next((i for i, p in enumerate(line) if p[0] >= s), len(line) - 1))
                p, q = line[i - 1], line[i]
                f = (s - p[0]) / ((q[0] - p[0]) or 1)
                self.assertLess(dist((p[1] + f * (q[1] - p[1]), p[2] + f * (q[2] - p[2])), self.stops[sid]), 61, (pid, sid))

    def test_distances_match_the_line(self):
        for pid, line in self.lines.items():
            for p, q in zip(line, line[1:]):
                self.assertLess(abs(dist(p[1:], q[1:]) - (q[0] - p[0])), 3, pid)
            for (_, x), (_, y) in zip(self.patterns[pid], self.patterns[pid][1:]):
                self.assertGreater(y, x, pid)

    def test_every_route_is_a_closed_loop(self):
        self.assertEqual(set(self.patterns), {"2", "3", "6", "8", "9", "10", "13"})
        for pid, stops in self.patterns.items():
            self.assertLess(dist(self.stops[stops[0][0]], self.stops[stops[-1][0]]), 200, pid)
            self.assertTrue(all(x[0] != y[0] for x, y in zip(stops, stops[1:])), pid)

    def test_hospital_is_on_the_routes_that_go_there(self):
        name = {s["stop_id"]: s["stop_name"] for s in self.t["stops"]}
        found = {pid for pid, stops in self.patterns.items() if any(name[s] == "Nuevo Hospital" for s, _ in stops)}
        self.assertEqual(found, {"2", "8", "9", "13"})

    def test_buses_follow_the_one_way_streets_in_the_centre(self):
        streets = [
            # Carrera 19 runs south, Carrera 20 north and Calle 19 east.
            ((5.35020, -72.40271), (5.32153, -72.38735)), ((5.32228, -72.38672), (5.34961, -72.40132)),
            ((5.33871, -72.39791), (5.34084, -72.39396))]
        seen = 0
        for pid, line in self.lines.items():
            for p, q in zip(line, line[1:]):
                m = ((p[1] + q[1]) / 2, (p[2] + q[2]) / 2)
                for a, c in streets:
                    d = ((c[0] - a[0]) / dist(a, c), (c[1] - a[1]) / dist(a, c))
                    along = (m[0] - a[0]) * 110580 * d[0] * 110580 + (m[1] - a[1]) * 110840 * d[1] * 110840
                    across = abs((m[0] - a[0]) * 110580 * d[1] * 110840 - (m[1] - a[1]) * 110840 * d[0] * 110580)
                    move = (q[1] - p[1]) * 110580 * d[0] * 110580 + (q[2] - p[2]) * 110840 * d[1] * 110840
                    if 30 < along < dist(a, c) - 30 and across < 15 and abs(move) > max(25, 0.9 * dist(p[1:], q[1:])):
                        seen += 1
                        self.assertGreater(move, 0, (pid, m))
        self.assertGreater(seen, 40)

    def test_stops_are_on_the_right_hand_side(self):
        right = total = 0
        for pid, stops in self.patterns.items():
            line = self.lines[pid]
            for sid, s in stops[1:-1]:
                i = max(1, next((i for i, p in enumerate(line) if p[0] >= s), len(line) - 1))
                p, q, x = line[i - 1], line[i], self.stops[sid]
                cross = ((q[2] - p[2]) * (x[0] - p[1]) - (q[1] - p[1]) * (x[1] - p[2]))
                right += cross < 0
                total += 1
        self.assertGreater(right / total, 0.9)

    def test_route_2_goes_north_through_carrera_18(self):
        name = {s["stop_id"]: s["stop_name"] for s in self.t["stops"]}
        names = [name[s] for s, _ in self.patterns["2"]]
        self.assertTrue(any(n.startswith("Carrera 18 ") for n in names[:names.index("Nuevo Hospital")]))

    def test_service_matches_the_published_hours(self):
        with open(b.ROOT / "research/service-2026-12.csv", encoding="utf-8") as f:
            published = {(r["route"], r["service_id"]): (r["start_time"] + ":00", r["end_time"] + ":00", int(r["headway_min"]) * 60) for r in csv.DictReader(f)}
        found = {(r["pattern_id"], r["service_id"]): (r["start_time"], r["end_time"], int(r["headway_secs"])) for r in b.read("service")}
        self.assertEqual(found, published)
        self.assertEqual({r for r, _ in published} - {r for r, d in published if d == "sunday"}, {"6", "10"})

    def test_public_names(self):
        for s in self.t["stops"]:
            self.assertNotRegex(s["stop_name"].lower(), r"^$|paradero|estimada|rural$|t[eé]cnico")

    def test_no_gaps_or_detours_between_stops(self):
        for pid, stops in self.patterns.items():
            for (a, x), (c, y) in zip(stops, stops[1:]):
                self.assertLess(y - x, 900, (pid, a, c))

    def test_headsign_changes_once_on_loops(self):
        signs = defaultdict(list)
        for r in b.read("patterns"):
            signs[r["pattern_id"]].append(r["headsign"])
        for pid, s in signs.items():
            self.assertEqual(sum(x != y for x, y in zip(s, s[1:])), 1 if pid in {r["route_id"] for r in b.read("routes")} else 0, pid)

    def test_speeds_are_plausible(self):
        last = {}
        for r in b.read("patterns"):
            last[r["pattern_id"]] = float(r["shape_dist_traveled"]) / max(1, int(r["run_seconds"])) * 3.6
        for pid, speed in last.items():
            self.assertTrue(11 < speed < 22, (pid, speed))

    def test_frequencies_and_calendar(self):
        last = {}
        for f in self.t["frequencies"]:
            self.assertLess(f["start_time"], f["end_time"])
            self.assertGreaterEqual(f["start_time"], last.get(f["trip_id"], ""))
            last[f["trip_id"]] = f["end_time"]
        added = {r["date"] for r in self.t["calendar_dates"] if r["exception_type"] == 1}
        self.assertEqual(added, {"20261225", "20270101", "20270111"})


if __name__ == "__main__":
    unittest.main()
