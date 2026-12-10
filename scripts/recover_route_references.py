"""Recover route-specific reviewed candidates from the available pinned baseline.

Only exact-coordinate directed OSM node chains and unambiguous registered
patch seams are accepted. Never silently substitute the unpatched baseline.
A rebase is a new candidate, not the previously pinned corrected GeoJSON.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict, Counter
from pathlib import Path
from reconstruct_circuits import Graph

ROOT=Path(__file__).resolve().parents[1]
BASE_SHA="662b30a21f5ca6e4e15d7b78ef7925392c434968a773a40ee45647f5a221f3db"
REPORT_SHA="ec1ff4160be7afef4d326c72895ed293687d2495728c60259a9191a75046996d"
IDS={str(i) for i in range(1,15)}


def checked_json(path,sha):
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=sha:
        raise ValueError("Pinned baseline digest mismatch: "+path.name)
    return json.loads(raw)


def chain_for(coords,graph,index):
    # Reject ambiguous complete chains. No snapping or replacement of old vertices.
    states={n:[(n,)] for n in index.get(tuple(coords[0]),[])}
    for c in coords[1:]:
        nxt=defaultdict(list)
        for m in index.get(tuple(c),[]):
            for n,paths in states.items():
                if m in graph.adj.get(n,{}):
                    for path in paths:
                        if len(nxt[m])<2:
                            nxt[m].append(path+(m,))
        states=nxt
        if not states:
            raise ValueError("Baseline vertex or directed edge absent in current OSM")
    closed=[p for paths in states.values() for p in paths if p[0]==p[-1]]
    if len(closed)!=1:
        raise ValueError("Baseline closed node chain missing or ambiguous")
    return list(closed[0])


def locate_patch(old,patch,allow_rebase):
    start,end=patch["start_index"],patch["end_index"]
    new=patch["nodes"]
    if not new or not 0<=start<end:
        raise ValueError("Invalid patch register")
    if not allow_rebase:
        if end>=len(old) or old[start]!=new[0] or old[end]!=new[-1]:
            raise ValueError("Original patch index/seam mismatch")
        return start,end
    # Only R2/R12 changed in the available baseline. Locate exact seam IDs
    # near their old indices and require the old span size within 12 vertices.
    choices=[(i,j) for i in range(max(0,start-12),min(len(old),start+13))
             if old[i]==new[0]
             for j in range(max(i+1,end-12),min(len(old),end+13))
             if old[j]==new[-1] and abs((j-i)-(end-start))<=12]
    if len(choices)!=1:
        raise ValueError("Rebased patch seam missing or ambiguous")
    return choices[0]


def apply_patches(old,patches,graph,allow_rebase):
    located=[]
    for p in patches:
        a,b=locate_patch(old,p,allow_rebase)
        new=p["nodes"]
        if any(n not in graph.nodes for n in new) or not all(y in graph.adj.get(x,{}) for x,y in zip(new,new[1:])):
            raise ValueError("Patch node or directed edge missing")
        located.append((a,b,new))
    located.sort()
    if any(b>=c for (_,b,_),(c,_,_) in zip(located,located[1:])):
        raise ValueError("Overlapping rebased patches")
    result=old[:]
    for a,b,new in reversed(located):
        result[a:b+1]=new
    return result,[(a,b,len(new)) for a,b,new in located]


def recover(baseline,report,registry,metrics,graph):
    index=defaultdict(list)
    for n in graph.road_nodes:
        index[graph.nodes[n]].append(n)
    features={str(f["properties"]["route_id"]):f for f in baseline["features"]}
    reports={str(r["route_id"]):r for r in report}
    if set(features)!=IDS or len(baseline["features"])!=14 or set(reports)!=IDS or set(metrics)!=IDS or set(registry)!=IDS:
        raise ValueError("Route inventory mismatch")
    output=[];audit=[]
    for rid in sorted(IDS,key=int):
        review=registry[rid];f=features[rid];before=f["geometry"]["coordinates"]
        row={"route_id":rid,"status":"blocked","approved":False,"old_vertices":len(before),
             "expected_corrected_vertices":int(metrics[rid]["vertices"]),
             "expected_corrected_projected_m":float(metrics[rid]["corrected_projected_m"]),
             "unresolved":reports[rid]["unresolved"],"prior_review_remaining":review.get("remaining",[])}
        try:
            old=chain_for(before,graph,index)
            chain,applied=apply_patches(old,review["patches"],graph,rid in {"2","12"})
            if chain[0]!=chain[-1] or not all(b in graph.adj.get(a,{}) for a,b in zip(chain,chain[1:])):
                raise ValueError("Recovered circuit not closed or connected")
            anchor_ids={a["sequence"]:a["osm_node_id"] for a in reports[rid]["anchors"]}
            anchor_ids.update({a["sequence"]:a["node"] for a in review.get("anchor_updates",[])})
            cursor=0;ordered=[]
            for seq,n in sorted(anchor_ids.items()):
                try:cursor=chain.index(n,cursor)
                except ValueError:raise ValueError("Previously reviewed anchor out of order: "+str(seq)) from None
                ordered.append({"sequence":seq,"node_id":n,"vertex_index":cursor})
            turns=graph.turn_violations(chain+chain[1:2])
            reversals=sum(a==c for a,b,c in zip(chain,chain[1:],chain[2:]))
            if turns or reversals:
                raise ValueError("Known turn violation or immediate reversal in recovered candidate")
            length=sum(graph.adj[a][b][0] for a,b in zip(chain,chain[1:]))
            expected=row["expected_corrected_projected_m"]
            ratio=length/expected
            if not .95<=ratio<=1.05:
                raise ValueError("Recovered length differs by over 5% from prior corrected metrics")
            if rid not in {"2","12"} and len(chain)!=row["expected_corrected_vertices"]:
                raise ValueError("Unexpected change in corrected vertex inventory")
            repeats=sum((c-1)*graph.adj[a][b][0] for (a,b),c in Counter(zip(chain,chain[1:])).items() if c>1)
            row.update(status="recovered_reference_candidate",vertices=len(chain),length_m=round(length,1),
                       ratio_to_prior_projected_length=round(ratio,5),patches=applied,
                       known_turn_violations=turns,immediate_reversals=reversals,
                       repeated_directed_m=round(repeats,1),ordered_anchors=ordered,
                       unsupported_restrictions=graph.unsupported_restrictions)
            output.append({"type":"Feature","properties":{"route_id":rid,"approved":False,
                "status":row["status"],"source":"Decreto 090/2019, prior route-specific patch register, OpenStreetMap contributors",
                "length_m":row["length_m"],"prior_review_status":review["status"],
                "rebased":rid in {"2","12"},"ordered_anchors":ordered},
                "geometry":{"type":"LineString","coordinates":[graph.nodes[n] for n in chain]}})
        except ValueError as exc:
            row["reason"]=str(exc)
        audit.append(row)
        print("RECOVERY",json.dumps({k:v for k,v in row.items() if k not in ("unresolved","ordered_anchors","prior_review_remaining")}),flush=True)
    return {"type":"FeatureCollection","features":output},audit


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--baseline-dir",type=Path,required=True)
    p.add_argument("--osm",type=Path,required=True)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    base=checked_json(a.baseline_dir/"all-route-candidates.geojson",BASE_SHA)
    report=checked_json(a.baseline_dir/"circuit-reconstruction-report.json",REPORT_SHA)
    reg=json.loads((ROOT/"data/route-specific-geometry-patches.json").read_text())["routes"]
    with (ROOT/"research/geometry-review/corrected-geometry-metrics.csv").open(newline="",encoding="utf-8") as f:
        metrics={r["route_id"]:r for r in csv.DictReader(f)}
    graph=Graph(json.loads(a.osm.read_text()))
    features,audit=recover(base,report,reg,metrics,graph)
    a.out.mkdir(parents=True,exist_ok=True)
    path=a.out/"recovered-reference.geojson"
    path.write_text(json.dumps(features,ensure_ascii=False)+"\n")
    (a.out/"recovery-report.json").write_text(json.dumps({"reference_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
        "baseline_sha256":BASE_SHA,"osm_sha256":hashlib.sha256(a.osm.read_bytes()).hexdigest(),
        "recovered_count":len(features["features"]),"routes":audit,"publishable_gtfs":False},indent=2,ensure_ascii=False)+"\n")
    print("RECOVERED",len(features["features"]),"/14")

if __name__=="__main__":
    main()
