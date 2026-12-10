"""Non-operational circuit time and fleet scenarios, without invented stops.

Use the previously reviewed corrected geometry lengths, not regenerated shapes.
The speed scenarios are illustrative assumed effective speeds, NOT GraphHopper
results, measured operating times, or approved passenger schedules.
"""
import csv
import json
import math
import statistics
from pathlib import Path
import argparse

ROOT = Path(__file__).resolve().parents[1]
SPEEDS = (18, 22, 26)
ROUTES = {str(i) for i in range(1,15)}
DAYS = ("weekday","saturday","sunday")


def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as f:
        return list(csv.DictReader(f))


def scenario_seconds(length_m, speed_kmh):
    if not math.isfinite(length_m) or not math.isfinite(speed_kmh) or min(length_m,speed_kmh)<=0:
        raise ValueError("Invalid scenario inputs")
    return math.ceil(length_m*3.6/speed_kmh)


def fleet_floor(seconds, headway_min):
    if seconds<=0 or headway_min<=0:
        raise ValueError("Invalid cycle or headway")
    return math.ceil(seconds/(headway_min*60))


def summarize(values):
    return {"count":len(values),"median_min":statistics.median(values),
            "minimum_min":min(values),"maximum_min":max(values),
            "mean_min":round(statistics.mean(values),2)}


def run(out):
    geometry=read_csv(ROOT/"research/geometry-review/corrected-geometry-metrics.csv")
    service=read_csv(ROOT/"research/decreto_090_2019_service_windows.csv")
    coverage=read_csv(ROOT/"research/stop-model/stop-coverage.csv")
    if len(geometry)!=14 or {r["route_id"] for r in geometry}!=ROUTES:
        raise ValueError("Corrected route inventory mismatch")
    if len(service)!=42 or {(r["route_id"],r["day_type"]) for r in service}!={(r,d) for r in ROUTES for d in DAYS}:
        raise ValueError("Legal schedule inventory mismatch")
    if len(coverage)!=14 or {r["route_id"] for r in coverage}!=ROUTES:
        raise ValueError("Stop inventory mismatch")
    windows={(r["route_id"],r["day_type"]):r for r in service}
    stops={r["route_id"]:r for r in coverage}
    totals={d:{str(s):0 for s in SPEEDS} for d in DAYS}
    result=[]
    for route in sorted(geometry,key=lambda r:int(r["route_id"])):
        rid=route["route_id"]
        length=float(route["corrected_projected_m"])
        if route["closed"]!="true" or route["all_edges_present"]!="true" or int(route["immediate_reversals"])!=0:
            raise ValueError("Unexpected geometry review state: "+rid)
        if int(stops[rid]["verified_operational_stops"])!=0:
            raise ValueError("Stop review changed; revisit scenario assumptions")
        row={"route_id":rid,"corrected_length_m":length,"review_status":route["review_status"],
             "candidate_stop_visits":int(stops[rid]["selected_candidate_count"]),
             "verified_operational_stops":0}
        for speed in SPEEDS:
            sec=scenario_seconds(length,speed)
            row[f"scenario_{speed}kmh_seconds"]=sec
            for day in DAYS:
                headway=int(windows[rid,day]["maximum_headway_minutes"])
                row[f"{day}_legal_headway_min"]=headway
                floor=fleet_floor(sec,headway)
                row[f"{day}_scenario_{speed}kmh_fleet_floor"]=floor
                totals[day][str(speed)]+=floor
        result.append(row)
    samples=read_csv(ROOT/"research/route8-observed-travel-times.csv")
    if len(samples)!=90 or any(r["route_id"]!="8" for r in samples):
        raise ValueError("Unexpected R8 evidence")
    groups={}
    for s in samples:
        groups.setdefault(s["date_quality"],[]).append(int(s["elapsed_minutes"]))
    observed={"all":summarize([int(s["elapsed_minutes"]) for s in samples]),
              "by_date_quality":{k:summarize(v) for k,v in sorted(groups.items())},
              "historical_study_reported_km":25.5,
              "current_concept_projected_km":next(r["corrected_length_m"]/1000 for r in result if r["route_id"]=="8"),
              "source":"DEC_099_2024, printed pp.19–20",
              "calibration_applied":False,
              "limitation":"Historical reported circuit distance differs from corrected concept; do not infer a transferable speed."}
    report={"status":"illustrative_non_operational_scenarios",
            "source_geometry":"research/geometry-review/corrected-geometry-metrics.csv",
            "route_count":14,"official_window_count":42,"verified_operational_stops":0,
            "graphhopper_results":False,"speed_scenarios_kmh":list(SPEEDS),
            "fleet_floor_by_day_and_speed":totals,
            "fleet_limitation":"All 14 legally authorized routes assumed simultaneously; no observed fleet allocation, recovery or deadhead. Effective speed is assumed, not measured.",
            "route8_historical_observations":observed,
            "publishable_gtfs":False}
    out.mkdir(parents=True,exist_ok=True)
    with (out/"circuit-time-scenarios.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(result[0]),lineterminator="\n")
        w.writeheader();w.writerows(result)
    (out/"circuit-time-audit.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False))
    return result,report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=Path("build/circuit-time-audit"))
    run(p.parse_args().out)
