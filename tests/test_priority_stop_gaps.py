import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from review_priority_stop_gaps import gaps,gap_geometry
from shapely.geometry import LineString

class StopGapTests(unittest.TestCase):
    def test_empty_and_single(self):
        self.assertEqual(gaps(1000,[]),[(0.,1000,False)])
        self.assertEqual(gaps(1000,[100]),[(100,1100,True)])
    def test_circular_gap(self):
        self.assertEqual(gaps(1000,[800,100,300]),[(100,300,False),(300,800,False),(800,1100,True)])
    def test_wrap_geometry(self):
        line=LineString([(0,0),(100,0),(100,100),(0,100),(0,0)])
        self.assertEqual(len(gap_geometry(line,350,450,True)),3)
        self.assertGreaterEqual(len(gap_geometry(line,100,500,True)),5)
        self.assertGreaterEqual(len(gap_geometry(line,0,400,False)),5)
