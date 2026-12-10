"""Package the final research data without mislabeling a passenger feed."""
import argparse,csv,hashlib,json,math,zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
IDS={str(i) for i in range(1,15)}


def run(folder):
    recovery=json.loads((folder/"recovery-report.json").read_text())
    reference=(folder/"recovered-reference.geojson").read_bytes()
    digest=hashlib.sha256(reference).hexdigest()
    assert recovery["reference_sha256"]==digest
    assert recovery["recovered_count"]==14
    r=json.loads((folder/"graphhopper-rebuild-report.json").read_text())
    assert r["reference_sha256"]==digest
    assert r["attempted_count"]==14, "Incomplete online routing audit"
    assert {x["route_id"] for x in r["routes"]}==IDS
    assert not r["publishable_gtfs"]
    scenarios={}
    with (folder/"circuit-time-scenarios.csv").open(newline="") as f:
        scenarios={x["route_id"]:x for x in csv.DictReader(f)}
    readiness=json.loads((folder/"readiness.json").read_text())
    assert readiness["route_candidates"]==14 and readiness["service_windows"]==42
    assert not readiness["feed_created"] and readiness["approved_patterns"]==0
    results=[]
    for x in r["routes"]:
        rid=x["route_id"];accepted=x["accepted"]
        results.append({"route_id":rid,"reference_geometry":"recovered-reference.geojson",
                        "graphhopper_drive_seconds":x["drive_seconds"] if accepted else "",
                        "illustrative_22kmh_seconds":scenarios[rid]["scenario_22kmh_seconds"],
                        "routing_status":"accepted_driving_candidate" if accepted else "reference_only",
                        "verified_operational_stops":0,"publishable_gtfs":False,
                        "reason":x.get("reason","") or ("" if accepted else "rejected_chunk")})
    with (folder/"route-timing-summary.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(results[0]));w.writeheader();w.writerows(results)
    summary={"route_candidates":14,"official_windows":42,"verified_operational_stops":0,
             "accepted_graphhopper_driving_candidates":r["accepted_count"],
             "reference_only_routes":[x["route_id"] for x in results if x["routing_status"]=="reference_only"],
             "reference_sha256":digest,"feed_created":False,
             "release_status":"research_only_no_passenger_gtfs"}
    (folder/"release-summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    (folder/"README.txt").write_text(
        "Yopal research prerelease — NOT a GTFS feed.\n"
        "14 legal route candidates, 42 historical legal maximum-headway windows.\n"
        "No verified operational stops; do not import schedule-plan as passenger GTFS.\n"
        "GraphHopper values are driving estimates, not measured passenger journey times.\n"
        "Illustrative 22 km/h scenarios are kept separate, never filled into GraphHopper results.\n"
        "Reference and routing candidate geometry derived from OpenStreetMap, ODbL: https://www.openstreetmap.org/copyright\n"
        "Official route/service evidence: Decreto 090/2019, and research documentation in the source repository.\n"
        "The synthetic fixture report tests generator structure only. No synthetic GTFS is distributed.\n")
    out=Path("build/release");out.mkdir(parents=True,exist_ok=True)
    names=["README.txt","release-summary.json","recovered-reference.geojson","recovery-report.json",
           "graphhopper-candidates.geojson","graphhopper-rebuild-report.json","route-timing-summary.csv",
           "circuit-time-audit.json","circuit-time-scenarios.csv","readiness.json","SYNTHETIC-fixture-validation-report.json"]
    with zipfile.ZipFile(out/"yopal-research.zip","w",zipfile.ZIP_DEFLATED) as z:
        for name in names:
            z.write(folder/name,name)
        for f in sorted((folder/"schedule-plan").glob("*.csv")):
            z.write(f,"legal-schedule-plan/"+f.name)
        for name in ("research/decreto_090_2019_service_windows.csv","research/decreto_090_2019_routes.csv",
                     "research/stop-model/stop-catalog.csv","research/stop-model/stop-coverage.csv",
                     "research/stop-model/stop-pattern-review.csv","research/stop-model/README.md",
                     "research/research-closure.md","research/geometry-review/route-review.csv"):
            z.write(ROOT/name,name)
    (out/"release-summary.json").write_text(json.dumps(summary,indent=2)+"\n")
    (out/"yopal-research.zip.sha256").write_text(hashlib.sha256((out/"yopal-research.zip").read_bytes()).hexdigest()+"  yopal-research.zip\n")
    print("RELEASE_SUMMARY",json.dumps(summary))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--folder",type=Path,required=True)
    run(p.parse_args().folder)
