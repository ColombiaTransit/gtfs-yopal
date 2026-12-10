import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from recover_route_references import locate_patch,apply_patches
from rebuild_graphhopper_candidates import ordered_passage
from shapely.geometry import LineString,Point

class RecoveryTests(unittest.TestCase):
    def test_exact_and_rebase(self):
        old=[1,2,3,4,5,6]
        patch={"start_index":1,"end_index":3,"nodes":[2,9,4]}
        self.assertEqual(locate_patch(old,patch,False),(1,3))
        self.assertEqual(locate_patch([0]+old,patch,True),(2,4))
        with self.assertRaises(ValueError):
            locate_patch([0]+old,patch,False)

    def test_reject_ambiguous_rebase(self):
        patch={"start_index":1,"end_index":3,"nodes":[2,9,4]}
        with self.assertRaises(ValueError):
            locate_patch([1,2,3,4,2,3,4,5],patch,True)

    def test_ordered_passage(self):
        line=LineString([(0,0),(100,0),(200,0)])
        self.assertTrue(ordered_passage(line,[Point(10,0),Point(100,0),Point(190,0)],1))
        self.assertFalse(ordered_passage(line,[Point(190,0),Point(10,0)],1))
