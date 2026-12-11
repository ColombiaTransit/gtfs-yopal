"""Build a strictly labeled, partial editor GTFS using actual stop evidence.

No new stop locations are invented. Historical map positions remain unverified
and may not represent present-day boarding. The production generator is not
changed; this preview must not be used by a public journey planner.
"""
import argparse,csv,datetime as dt,hashlib,json,math,re
from collections import defaultdict,Counter
from pathlib import Path
from shapely.geometry import LineString,Point
from shapely.ops import substring
from generate_gtfs import base, FIELDS, clock, sec, distance, zip_feed
from match_stop_candidates import xy
from probe_circuit_drive_times import LON_SCALE,LAT_SCALE

ROOT=Path(__file__).resolve().parents[1]
REFERENCE_SHA="1ed58b4e14d5b61c024f6d3fd4b6b4ca8e9793c0124b95ed0ff7bb558cb8355a"
RANK={"osm_explicit_relation_member":0,"own_historical_same_way":1,
      "own_historical_road_preferred_hypothesis":2,"own_historical_unique_near":3,
      "shared_directed_edge_hypothesis":4}
# Historical unique near: at most 25m, one passage, own route only. Keep
# weaker cross-route evidence restricted to exactly shared directed edges.
def csvrows(p):
    with p.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def classify(p,c):
    kind=p["classification"]
    if kind in ("own_historical_same_way","own_historical_road_preferred_hypothesis","shared_directed_edge_hypothesis"):
        return kind
    if kind=="own_historical_nearby_review" and p["pass_count"]=="1" and float(p["distance_m"])<=25:
        return "own_historical_unique_near"
    if kind=="osm_platform_unassigned" and p["route_id"] in c.get("osm_relation_routes","").split(";") and p["pass_count"]=="1" and float(p["distance_m"])<=25:
        return "osm_explicit_relation_member"
    return None

def select(passes,catalog):
    picked=defaultdict(list)
    rejected=Counter()
    for p in passes:
        c=catalog[p["stop_candidate_id"]]
        kind=classify(p,c)
        if kind is None:
            rejected[p["classification"]]+=1
            continue
        picked[p["route_id"]].append({**p,"basis":kind})
    decisions=[];out={}
    for rid,rows in picked.items():
        # Two map symbols with nearly equal chainage cannot support distinct
        # visits. Keep the stronger source association, not a new merged ID.
        chosen=[]
        for p in sorted(rows,key=lambda x:(RANK[x["basis"]],float(x["distance_m"]),x["stop_candidate_id"])):
            if any(q["stop_candidate_id"]==p["stop_candidate_id"] or abs(float(q["chainage_m"])-float(p["chainage_m"]))<20 for q in chosen):
                decisions.append({**p,"decision":"excluded_close_or_repeated_pass"})
            else:
                chosen.append(p);decisions.append({**p,"decision":"selected_provisional"})
        out[rid]=sorted(chosen,key=lambda x:float(x["chainage_m"]))
    return out,decisions,rejected

def stop_label(c):
    name=c["name_hint"].strip()
    if name:
        return "Paradero de referencia - "+name
    return "Paradero de referencia "+c["stop_candidate_id"]

def metric(q):
    return xy(q)

def lonlat(p):
    return [p[0]/(111319.49*math.cos(math.radians(5.32)))-72.4,p[1]/110574.+5.32]

def make_pattern(line,visits,catalog,drive_seconds):
    ref=LineString([metric(q) for q in line])
    full=ref.length
    if len(visits)<2:return None,"fewer_than_two_supported_stops"
    # Preserve the selected occurrence (not nearest global projection of a
    # repeated road). Insert the selected projected points into the shape.
    positions=[float(p["chainage_m"]) for p in visits]
    if positions[-1]>full+.1 or positions[0]<0 or any(b-a<19.9 for a,b in zip(positions,positions[1:])):
        raise ValueError("Invalid selected chainage")
    positions=[min(full,x) for x in positions]
    first,last=positions[0],positions[-1]
    if last-first<100:return None,"supported_stop_span_under_100m"
    # Travel-time scenarios remain estimates. Do not equate bare driving
    # time with passenger circuit time. Apply the 22 km/h effective-speed
    # floor plus a dwell-aware lower bound from GraphHopper where available.
    effective=max(math.ceil(full*3.6/22),math.ceil(drive_seconds+15*len(visits)) if drive_seconds else 0)
    # All times reference original dispatch, not a fictional terminal.
    offset=round(effective*first/full)
    shape=[];indices=[]
    for i,(a,b) in enumerate(zip(positions,positions[1:])):
        part=substring(ref,a,b)
        c=[lonlat(p) for p in part.coords]
        if i==0:shape.extend(c);indices.append(0)
        else:
            if distance(shape[-1],c[0])>.1:raise ValueError("Disconnected clipped shape")
            shape.extend(c[1:])
        if i==0:
            pass
        # The first branch includes the entire first interval.
        indices.append(len(shape)-1)
    if len(indices)!=len(visits):raise ValueError("Shape index mismatch")
    # Remove sub-centimetre repeated vertices, tracking visit indices.
    clean=[];mapping={}
    for i,q in enumerate(shape):
        if not clean or distance(clean[-1],q)>.01:clean.append(q)
        mapping[i]=len(clean)-1
    stops=[]
    for p,pos,index in zip(visits,positions,indices):
        c=catalog[p["stop_candidate_id"]]
        q=[float(c["lon"]),float(c["lat"])]
        index=mapping[index]
        if distance(q,clean[index])>50.2:
            raise ValueError("Selected stop off clipped shape")
        stops.append({"stop_id":p["stop_candidate_id"],"name":stop_label(c),"lon":q[0],"lat":q[1],
                      "index":index,"offset":round(effective*pos/full)-offset,"basis":p["basis"]})
    if any(b["index"]<=a["index"] or b["offset"]<=a["offset"] for a,b in zip(stops,stops[1:])):
        raise ValueError("Nonmonotonic selected stops")
    gaps=[first,full-last]+[b-a for a,b in zip(positions,positions[1:])]
    return {"shape":clean,"stops":stops,"dispatch_offset_seconds":offset,
            "estimated_circuit_seconds":effective,"full_length_m":round(full,1),
            "stop_span_m":round(last-first,1),"largest_gap_m":round(max(gaps),1),
            "timing_basis":"max_22kmh_effective_and_graphhopper_plus_selected_dwell" if drive_seconds else "22kmh_effective_scenario",
            "first_chainage_m":round(first,1),"last_chainage_m":round(last,1)},None

def build(folder,source,start,end):
    raw=(source/"recovered-reference.geojson").read_bytes()
    if hashlib.sha256(raw).hexdigest()!=REFERENCE_SHA:raise ValueError("Pinned reference changed")
    shapes={str(f["properties"]["route_id"]):f["geometry"]["coordinates"] for f in json.loads(raw)["features"]}
    report=json.loads((source/"graphhopper-rebuild-report.json").read_text())
    if report["reference_sha256"]!=REFERENCE_SHA:raise ValueError("Timing reference mismatch")
    times={r["route_id"]:r["drive_seconds"] for r in report["routes"] if r["accepted"]}
    cat={r["stop_candidate_id"]:r for r in csvrows(folder/"stop-catalog.csv")}
    selected,decisions,rejected=select(csvrows(folder/"stop-passage-candidates.csv"),cat)
    out,routes,wins,_=base(start,end)
    summary=[];patterns={};all_stops={}
    for r in routes:
        rid=r["route_id"]
        visits=selected.get(rid,[])
        pat,reason=make_pattern(shapes[rid],visits,cat,times.get(rid))
        row={"route_id":rid,"selected_visits":len(visits),"included_in_editor_gtfs":pat is not None,
             "reason":reason or "partial_stop_pattern_unverified",
             "current_operation_verified":False,"verified_operational_stops":0}
        if pat:
            patterns[rid]=pat
            row.update({k:v for k,v in pat.items() if k not in ("stops","shape")})
        summary.append(row)
    included=set(patterns)
    if not included:raise ValueError("No supported provisional stop patterns")
    out["routes.txt"]=[r for r in out["routes.txt"] if r[0] in included]
    for r in out["routes.txt"]:
        r[3]="Tramo provisional - "+r[3].removeprefix("Circuito desde ")
    out["trips.txt"]=[r for r in out["trips.txt"] if r[0] in included]
    for r in out["trips.txt"]:
        r[3]=patterns[r[0]]["stops"][-1]["name"]
    trip_route={r[2]:r[0] for r in out["trips.txt"]}
    out["frequencies.txt"]=[r for r in out["frequencies.txt"] if r[0] in trip_route]
    for row in out["frequencies.txt"]:
        offset=patterns[trip_route[row[0]]]["dispatch_offset_seconds"]
        row[1]=clock(sec(row[1])+offset);row[2]=clock(sec(row[2])+offset)
    out["attributions.txt"]=[r for r in out["attributions.txt"] if r[1] in included]
    # The 2027 tariff and transfer terms are unverified. Keep the fare out of
    # this 90-day editor feed, retain 2026 fare in source docs instead.
    out.pop("fare_attributes.txt");out.pop("fare_rules.txt")
    used={r[1] for r in out["routes.txt"]}
    out["agency.txt"]=[r for r in out["agency.txt"] if r[0] in used]
    for r in out["agency.txt"]:r[1]="Preliminar - "+r[1]
    out["feed_info.txt"][0][0]="ColombiaTransit - Yopal editor preview"
    out["feed_info.txt"][0][-1]="editor-alpha.2"
    for rid,p in patterns.items():
        geom=p["shape"];dist=[0.]
        for a,b in zip(geom,geom[1:]):dist.append(dist[-1]+distance(a,b))
        for i,(lon,lat) in enumerate(geom):
            out["shapes.txt"].append(["shape-"+rid,lat,lon,i+1,round(dist[i],3)])
        for i,s in enumerate(p["stops"]):
            row=[s["stop_id"],s["name"],s["lat"],s["lon"],0]
            if s["stop_id"] in all_stops and all_stops[s["stop_id"]]!=row:raise ValueError("Stop identity conflict")
            all_stops[s["stop_id"]]=row
            for day in ("weekday","saturday","sunday"):
                out["stop_times.txt"].append([rid+"-"+day,clock(s["offset"]),clock(s["offset"]),s["stop_id"],i+1,1 if i==len(p["stops"])-1 else 0,1 if i==0 else 0,round(dist[s["index"]],3),1 if i in (0,len(p["stops"])-1) else 0])
    out["stops.txt"]=list(all_stops.values())
    zip_feed(folder/"gtfs-yopal-editor-preview.zip",out)
    result={"status":"partial_editor_preview_not_for_public_journey_planning",
            "reference_sha256":REFERENCE_SHA,"routes_included":len(included),
            "routes_excluded":sorted(set(shapes)-included,key=int),"stops":len(all_stops),
            "stop_visits":sum(len(p["stops"]) for p in patterns.values()),
            "frequency_rows":len(out["frequencies.txt"]),"verified_operational_stops":0,
            "stop_evidence_counts":dict(Counter(s["basis"] for p in patterns.values() for s in p["stops"])),
            "rejected_passages_by_class":dict(rejected),"routes":summary,
            "fare_policy":"not included; 2027 unknown","calendar_assumption":"Sunday service on Colombian holidays",
            "not_public_traveler_feed":True}
    (folder/"editor-preview-report.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n")
    with (folder/"stop-preview-decisions.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(decisions[0]));w.writeheader();w.writerows(decisions)
    print("EDITOR_PREVIEW",json.dumps(result,ensure_ascii=False))
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--folder",type=Path,required=True);p.add_argument("--source",type=Path,required=True)
    p.add_argument("--start",type=dt.date.fromisoformat,default=dt.date(2026,12,11));p.add_argument("--end",type=dt.date.fromisoformat,default=dt.date(2027,3,10))
    a=p.parse_args();build(a.folder,a.source,a.start,a.end)
