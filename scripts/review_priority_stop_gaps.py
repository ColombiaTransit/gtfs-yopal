"""Export targeted stop evidence review layers, never GTFS boarding claims."""
import argparse,csv,json
from collections import Counter,defaultdict
from pathlib import Path
from shapely.geometry import LineString
from shapely.ops import substring
from build_editor_preview import select,csvrows,lonlat
from match_stop_candidates import xy

PRIORITY=("1","9","11","12")

def gaps(length,positions):
    # Include the circular gap across the dispatch seam; do not treat the
    # dispatch point as a stop. A single stop leaves a full-circuit gap.
    ds=sorted(set(positions))
    if not ds:return [(0.,length,False)]
    return [(a,b,False) for a,b in zip(ds,ds[1:])]+[(ds[-1],ds[0]+length,True)]

def gap_geometry(line,a,b,wrap):
    length=line.length
    if not wrap:return [lonlat(p) for p in substring(line,a,b).coords]
    pieces=[]
    if a<length:pieces.extend(substring(line,a,length).coords)
    if b-length>0:
        second=list(substring(line,0,b-length).coords)
        pieces.extend(second[1:] if pieces else second)
    return [lonlat(p) for p in pieces]

def write_csv(path,rows,fields):
    with path.open("w",encoding="utf-8",newline="") as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)

def feature(geom,props):
    return {"type":"Feature","geometry":geom,"properties":props}

def build(folder,source,out):
    cat={r["stop_candidate_id"]:r for r in csvrows(folder/"stop-catalog.csv")}
    passes=csvrows(folder/"stop-passage-candidates.csv")
    selected,_,_=select(passes,cat)
    shapes={str(f["properties"]["route_id"]):f["geometry"]["coordinates"] for f in json.loads((source/"recovered-reference.geojson").read_text())["features"]}
    out.mkdir(parents=True,exist_ok=True)
    by_route=defaultdict(list)
    for p in passes:by_route[p["route_id"]].append(p)
    summary=[];gaprows=[];candidate_rows=[];features=[]
    for rid in PRIORITY:
        line=LineString([xy(q) for q in shapes[rid]])
        if not line.is_ring and not line.is_closed:raise ValueError("Expected circuit "+rid)
        visits=selected.get(rid,[])
        chosen={(v["stop_candidate_id"],v["chainage_m"]) for v in visits}
        ds=[min(line.length,float(v["chainage_m"])) for v in visits]
        gs=gaps(line.length,ds)
        rows=by_route[rid]
        counts=Counter(p["classification"] for p in rows)
        summary.append({"route_id":rid,"reference_length_m":round(line.length,1),"selected_visits":len(visits),"unique_nearby_locations":len({p["stop_candidate_id"] for p in rows}),"largest_circular_gap_m":round(max(b-a for a,b,_ in gs),1),"classification_counts":json.dumps(counts,sort_keys=True),"verified_operational_stops":0})
        features.append(feature({"type":"LineString","coordinates":shapes[rid]},{"route_id":rid,"layer":"reference_circuit","verified":False}))
        for i,(a,b,wrap) in enumerate(gs,1):
            if b-a<500:continue
            props={"route_id":rid,"gap_id":f"R{rid}-G{i}","start_m":round(a,1),"end_unwrapped_m":round(b,1),"gap_m":round(b-a,1),"wraps_dispatch_seam":wrap}
            gaprows.append(props)
            features.append(feature({"type":"LineString","coordinates":gap_geometry(line,a,b,wrap)},{**props,"layer":"coverage_gap","verified":False}))
        for p in rows:
            c=cat[p["stop_candidate_id"]]
            props={"route_id":rid,"stop_candidate_id":p["stop_candidate_id"],"name":c["name_hint"],"source_ids":c["source_ids"],"historical_routes":c["historical_routes"],"osm_relation_routes":c.get("osm_relation_routes",""),"classification":p["classification"],"pass_count":p["pass_count"],"distance_m":p["distance_m"],"chainage_m":p["chainage_m"],"source_lat":c["lat"],"source_lon":c["lon"],"projected_lat":p["projected_lat"],"projected_lon":p["projected_lon"],"selected_provisional":(p["stop_candidate_id"],p["chainage_m"]) in chosen,"verified":False}
            candidate_rows.append(props)
            features.append(feature({"type":"Point","coordinates":[float(c["lon"]),float(c["lat"])]},{**props,"layer":"candidate_source"}))
            features.append(feature({"type":"Point","coordinates":[float(p["projected_lon"]),float(p["projected_lat"])]},{**props,"layer":"candidate_projection"}))
    write_csv(out/"priority-route-coverage.csv",summary,list(summary[0]))
    write_csv(out/"priority-route-gaps.csv",gaprows,["route_id","gap_id","start_m","end_unwrapped_m","gap_m","wraps_dispatch_seam"])
    write_csv(out/"priority-route-candidates.csv",candidate_rows,["route_id","stop_candidate_id","name","source_ids","historical_routes","osm_relation_routes","classification","pass_count","distance_m","chainage_m","source_lat","source_lon","projected_lat","projected_lon","selected_provisional","verified"])
    (out/"priority-route-review.geojson").write_text(json.dumps({"type":"FeatureCollection","features":features},ensure_ascii=False),encoding="utf-8")
    print("PRIORITY_STOP_REVIEW",json.dumps(summary,ensure_ascii=False))
    return summary

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--folder",type=Path,required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args();build(a.folder,a.source,a.out)
