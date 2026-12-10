import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from audit_circuit_times import run,scenario_seconds,fleet_floor
from probe_circuit_drive_times import checked_geometry,qa,via
from shapely.geometry import LineString

class CircuitAuditTests(unittest.TestCase):
    def test_scenario(self):
        self.assertEqual(scenario_seconds(22000,22),3600)
        self.assertEqual(fleet_floor(3600,8),8)
        with self.assertRaises(ValueError):
            scenario_seconds(0,22)

    def test_exact_inventory(self):
        with tempfile.TemporaryDirectory() as d:
            rows,report=run(Path(d))
            self.assertEqual(len(rows),14)
            self.assertEqual(report["route8_historical_observations"]["all"]["median_min"],68)
            self.assertEqual(report["route8_historical_observations"]["all"]["count"],90)
            self.assertEqual(report["route8_historical_observations"]["by_date_quality"]["date_consistent"]["count"],32)
            self.assertFalse(report["publishable_gtfs"])
            self.assertFalse(report["graphhopper_results"])
            self.assertEqual(report["verified_operational_stops"],0)

    def test_reject_wrong_snapshot(self):
        with self.assertRaises(ValueError):
            checked_geometry(b'{}')

    def test_geometry_guards(self):
        g=LineString([(0,0),(100,0),(100,100)])
        self.assertTrue(qa(g,g)["accepted"])
        self.assertFalse(qa(g,LineString([(0,0),(100,100)]))["accepted"])
        self.assertFalse(qa(g,LineString([(100,100),(100,0),(0,0)]))["accepted"])

    def test_direction(self):
        _,north=via(LineString([(0,0),(0,100)]))
        _,east=via(LineString([(0,0),(100,0)]))
        self.assertEqual(north,[0,0])
        self.assertEqual(east,[90,90])
