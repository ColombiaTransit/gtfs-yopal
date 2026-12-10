"""Time the freshly recovered research candidates, not approved GTFS shapes."""
import argparse
import json
import hashlib
from pathlib import Path
from shapely.geometry import LineString
from probe_circuit_drive_times import LON_SCALE,LAT_SCALE,run_circuits


def run(shapes,report,out):
    raw=shapes.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    audit=json.loads(report.read_text())
    if audit["candidate_geojson_sha256"]!=digest or audit["approved_routes"]!=0:
        raise ValueError("Recovery report does not match candidate file")
    features=json.loads(raw)["features"]
    if len(features)!=audit["route_count"]:
        raise ValueError("Recovery inventory mismatch")
    circuits={}
    for f in features:
        rid=str(f["properties"]["route_id"])
        points=f["geometry"]["coordinates"]
        if rid in circuits or not 1<=int(rid)<=14 or points[0]!=points[-1] or f["properties"]["approved"] is not False:
            raise ValueError("Invalid unapproved candidate")
        if not all(-72.7<float(lon)<-72.1 and 5<float(lat)<5.6 for lon,lat in points):
            raise ValueError("Point outside Yopal")
        circuits[rid]=LineString([(x*LON_SCALE,y*LAT_SCALE) for x,y in points])
    result=run_circuits(circuits,out,digest,"recovered_candidate_not_exact_prior_geometry")
    for r in result:
        r["recovery_status"]=next(f["properties"]["status"] for f in features if str(f["properties"]["route_id"])==r["route_id"])
    report=json.loads(out.read_text());report["results"]=result
    out.write_text(json.dumps(report,indent=2)+"\n")
    print("DRIVE_TIMES",json.dumps({k:v for k,v in report.items() if k!="results"}))


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--shapes",type=Path,required=True)
    p.add_argument("--recovery-report",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();run(a.shapes,a.recovery_report,a.out)
