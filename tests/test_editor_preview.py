import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from build_editor_preview import classify,select,make_pattern
from match_stop_candidates import xy

class EditorStopTests(unittest.TestCase):
    def test_evidence(self):
        p={"classification":"own_historical_nearby_review","pass_count":"1","distance_m":"24","route_id":"3"}
        self.assertEqual(classify(p,{}),"own_historical_unique_near")
        self.assertIsNone(classify({**p,"distance_m":"26"},{}))
        self.assertIsNone(classify({**p,"classification":"proximity_only"},{}))
        self.assertEqual(classify({**p,"classification":"osm_platform_unassigned"},{"osm_relation_routes":"3"}),"osm_explicit_relation_member")
        self.assertIsNone(classify({**p,"classification":"osm_platform_unassigned"},{"osm_relation_routes":"2"}))

    def test_clip_keeps_actual_stop_coordinates_and_offset(self):
        line=[[-72.4,5.32],[-72.39,5.32],[-72.39,5.33],[-72.4,5.33],[-72.4,5.32]]
        a=xy(line[0]);b=xy(line[1]);length=b[0]-a[0]
        cat={"a":{"lon":-72.398,"lat":5.32005,"name_hint":"Calle 1","stop_candidate_id":"a"},
             "b":{"lon":-72.392,"lat":5.32005,"name_hint":"Calle 1","stop_candidate_id":"b"}}
        visits=[{"stop_candidate_id":"a","chainage_m":str(length*.2),"basis":"own_historical_same_way"},{"stop_candidate_id":"b","chainage_m":str(length*.8),"basis":"own_historical_same_way"}]
        pat,reason=make_pattern(line,visits,cat,None)
        self.assertIsNone(reason)
        self.assertGreater(pat["dispatch_offset_seconds"],0)
        self.assertEqual(pat["stops"][0]["lat"],5.32005)
        self.assertEqual(pat["stops"][0]["offset"],0)
        self.assertEqual(pat["stops"][-1]["index"],len(pat["shape"])-1)
        self.assertIsNone(make_pattern(line,visits[:1],cat,None)[0])
