import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from recover_circuit_candidates import locate

class RecoveryTests(unittest.TestCase):
    def test_exact_seam(self):
        self.assertEqual(locate([10,20,30,40,50],{"start_index":1,"end_index":3,"nodes":[20,99,40]}),(1,3))
    def test_unique_shift(self):
        self.assertEqual(locate([10,11,20,30,40,50],{"start_index":1,"end_index":3,"nodes":[20,99,40]}),(2,4))
    def test_no_seam(self):
        with self.assertRaises(ValueError):
            locate([10,20,30,40,50],{"start_index":1,"end_index":3,"nodes":[22,99,40]})
    def test_ambiguous_shift(self):
        with self.assertRaises(ValueError):
            locate([10,20,40,20,40,50],{"start_index":0,"end_index":3,"nodes":[20,40]})
