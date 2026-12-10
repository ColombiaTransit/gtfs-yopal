"""Recover candidate circuits using the surviving baseline and recorded OSM patches.

A newer baseline is not the lost original. Reapply only compatible directed
node-chain patches; check anchor order, closure, existing road edges, turns,
and compare the resulting geometry with the recorded corrected metrics.
No stop/route approval or passenger feed is produced.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from pyproj import Transformer
from shapely.geometry import LineString
from reconstruct_circuits import Graph

ROOT=Path(__file__).resolve().parents[1]
BASE_SHA="662b30a21f5ca6e4e15d7b78ef7925392c434968a773a40ee45647f5a221f3db"
IDS={str(i) for i in range(1,15)}
PROJ=Transformer.from_crs("EPSG:4326","EPSG:32618",always_xy=True)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def chain_from_coords(coords, graph, lookup):
    # Retain one path per current and start node. Resolve coincident OSM
    # coordinates by connectivity, not nearest-neighbor snapping.
    states={(n,n):[n] for n in lookup.get(tuple(coords[0]),[])}
    for c in coords[1:]:
        new={}
        for m in lookup.get(tuple(c),[]):
            for (start,n),path in states.items():
                if m in graph.adj.get(n,{}):
                    new.setdefault((start,m),path+[m])
        if not new:
            raise ValueError("baseline coordinate edge absent in current OSM")
        states=new
    closed=[p for (s,n),p in states.items() if s==n]
    if len(closed)!=1:
        raise ValueError("baseline closed node chain ambiguous or absent")
    return closed[0]


def locate(chain,patch):
    s,e=patch["start_index"],patch["end_index"]
    first,last=patch["nodes"][0],patch["nodes"][-1]
    if 0<=s<e<len(chain) and chain[s]==first and chain[e]==last:
        return s,e
    # Allow a small index shift on a newer baseline only if both recorded
    # node IDs uniquely identify the local span. No nearest-node substitute.
    pairs=[(i,j) for i in range(max(0,s-20),min(len(chain),s+21))
           for j in range(max(i+1,e-20),min(len(chain),e+21))
           if chain[i]==first and chain[j]==last and abs((j-i)-(e-s))<=10]
    if len(pairs)!=1:
        raise ValueError("recorded patch seams absent or ambiguous")
    return pairs[0]


def verify_chain(chain,graph,anchors):
    if len(chain)<3 or chain[0]!=chain[-1]:
        raise ValueError("circuit not closed")
    if any(b not in graph.adj.get(a,{}) for a,b in zip(chain,chain[1:])):
        raise ValueError("missing or forbidden directed edge")
    if any(a==c for a,b,c in zip(chain,chain[1:],chain[2:])):
        raise ValueError("immediate reversal")
    if graph.turn_violations(chain+chain[1:2]):
        raise ValueError("known supported turn restriction")
    cursor=0
    for seq,node in sorted(anchors.items()):
        try:
            cursor=chain.index(node,cursor)
        except ValueError:
            raise ValueError("missing or out-of-order anchor "+str(seq)) from None


def apply(chain,review,graph,anchors):
    replacements=[]
    for patch in review.get("patches",[]):
        s,e=locate(chain,patch)
        new=patch["nodes"]
        if any(b not in graph.adj.get(a,{}) for a,b in zip(new,new[1:])):
            raise ValueError("recorded patch uses absent or prohibited edge")
        replacements.append((s,e,new))
    ordered=sorted(replacements)
    if any(e>s2 for (_,e,_),(s2,_,_) in zip(ordered,ordered[1:])):
        raise ValueError("patch spans overlap")
    result=chain[:]
    for s,e,new in reversed(ordered):
        result[s:e+1]=new
    updated=dict(anchors)
    updated.update({a["sequence"]:a["node"] for a in review.get("anchor_updates",[])})
    verify_chain(result,graph,updated)
    return result,len(replacements)


def run(baseline,report_path,osm,out):
    raw=baseline.read_bytes()
    if sha(raw)!=BASE_SHA:
        raise ValueError("surviving baseline differs from pinned December 9 artifact")
    features=json.loads(raw)["features"]
    reports={str(r["route_id"]):r for r in json.loads(report_path.read_text())}
    if len(features)!=14 or {str(f["properties"]["route_id"]) for f in features}!=IDS or set(reports)!=IDS:
        raise ValueError("baseline route inventory mismatch")
    registry=json.loads((ROOT/"data/route-specific-geometry-patches.json").read_text())
    with (ROOT/"research/geometry-review/corrected-geometry-metrics.csv").open(newline="",encoding="utf-8-sig") as f:
        metrics={r["route_id"]:r for r in csv.DictReader(f)}
    graph=Graph(json.loads(osm.read_text()))
    lookup=defaultdict(list)
    for n,p in graph.nodes.items():
        lookup[tuple(p)].append(n)
    recovered=[];details=[]
    for feature in sorted(features,key=lambda f:int(f["properties"]["route_id"])):
        rid=str(feature["properties"]["route_id"])
        review=registry["routes"].get(rid,{})
        original={a["sequence"]:a["osm_node_id"] for a in reports[rid]["anchors"]}
        row={"route_id":rid,"approved":False,"expected_reviewed_vertices":int(metrics[rid]["vertices"]),
             "expected_reviewed_projected_m":float(metrics[rid]["corrected_projected_m"])}
        try:
            baseline_chain=chain_from_coords(feature["geometry"]["coordinates"],graph,lookup)
        except ValueError as exc:
            details.append({**row,"status":"blocked","reason":str(exc)})
            continue
        try:
            chain,n=apply(baseline_chain,review,graph,original)
            mode="recorded_patches_reapplied"
        except ValueError as exc:
            # New research baseline only; never claim it is the earlier
            # corrected route. If even the baseline fails, do not time it.
            row["patch_failure"]=str(exc)
            try:
                verify_chain(baseline_chain,graph,original)
            except ValueError as second:
                details.append({**row,"status":"blocked","reason":str(second)})
                continue
            chain,n=baseline_chain,0
            mode="uncorrected_baseline_new_timing_candidate"
        coordinates=[graph.nodes[i] for i in chain]
        projected=LineString([PROJ.transform(*p) for p in coordinates]).length
        delta=projected-row["expected_reviewed_projected_m"]
        match=mode=="recorded_patches_reapplied" and len(chain)==row["expected_reviewed_vertices"] and abs(delta)<=20
        row.update(status=mode,patches_applied=n,vertices=len(chain),projected_m=round(projected,1),
                   difference_from_reviewed_m=round(delta,1),reviewed_metrics_match=match,
                   exact_prior_geojson_recovered=False,known_supported_turn_violations=0,
                   original_route_approved=False)
        recovered.append({"type":"Feature","properties":row,"geometry":{"type":"LineString","coordinates":coordinates}})
        details.append(row)
        print(json.dumps(row),flush=True)
    out.mkdir(parents=True,exist_ok=True)
    path=out/"yopal-reconstructed-timing-circuits.geojson"
    path.write_text(json.dumps({"type":"FeatureCollection","features":recovered},ensure_ascii=False)+"\n")
    result={"source_baseline_run":48352987208,"source_baseline_sha256":BASE_SHA,
            "current_osm_sha256":sha(osm.read_bytes()),"candidate_geojson_sha256":sha(path.read_bytes()),
            "route_count":len(recovered),"reviewed_metrics_match_count":sum(r.get("reviewed_metrics_match",False) for r in details),
            "unsupported_turn_restrictions":graph.unsupported_restrictions,"exact_prior_file_recovered":False,"approved_routes":0,"routes":details}
    (out/"geometry-recovery-report.json").write_text(json.dumps(result,indent=2)+"\n")
    print("GEOMETRY_RECOVERY",json.dumps({k:v for k,v in result.items() if k!="routes"}))
    return path


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--baseline",type=Path,required=True)
    p.add_argument("--baseline-report",type=Path,required=True)
    p.add_argument("--osm",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("build/recovered"))
    a=p.parse_args()
    run(a.baseline,a.baseline_report,a.osm,a.out)
