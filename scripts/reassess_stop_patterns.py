"""Reproject existing evidence onto recovered circuits; no invented stops."""
import csv,json,math,zipfile
from pathlib import Path
from shapely.geometry import LineString,Point
from shapely.ops import substring
ROOT=Path(__file__).resolve().parents[1]
def read(n):
    with (ROOT/"research/stop-model"/n).open() as f:return list(csv.DictReader(f))
def run():
    with zipfile.ZipFile("yopal-research.zip") as z:
        shapes=json.loads(z.read("recovered-reference.geojson"))["features"]
    catalog={r["stop_candidate_id"]:r for r in read("stop-catalog.csv")}
    selected=read("stop-pattern-review.csv")
    rows=[]; summary=[]
    for f in shapes:
        rid=str(f["properties"]["route_id"])
        line=LineString([(x*110840,y*110574) for x,y in f["geometry"]["coordinates"]])
        candidates=[]
        for r in selected:
            if r["route_id"]!=rid:continue
            s=catalog[r["stop_candidate_id"]]
            p=Point(float(s["lon"])*110840,float(s["lat"])*110574)
            # Match the previously reviewed projected location, not arbitrary nearest loop occurrence.
            old=Point(float(r["projected_lon"])*110840,float(r["projected_lat"])*110574)
            expected=float(r["chainage_m"])
            lo=max(0,expected-600);hi=min(line.length,expected+600)
            if hi<=lo:continue
            part=substring(line,lo,hi)
            d=lo+part.project(old)
            q=line.interpolate(d)
            if q.distance(p)>50 or q.distance(old)>50:continue
            candidates.append(dict(route_id=rid,stop_id=r["stop_candidate_id"],name=s["name_hint"] or "Paradero "+r["stop_candidate_id"],lat=s["lat"],lon=s["lon"],chainage_m=round(d,2),distance_m=round(q.distance(p),2),evidence=r["classification"],verified=False))
        candidates.sort(key=lambda x:x["chainage_m"])
        kept=[]
        for c in candidates:
            if kept and c["chainage_m"]-kept[-1]["chainage_m"]<10:
                if c["evidence"].startswith("own_") and not kept[-1]["evidence"].startswith("own_"):kept[-1]=c
                continue
            kept.append(c)
        rows.extend(kept)
        ds=[c["chainage_m"] for c in kept]
        gaps=[b-a for a,b in zip(ds,ds[1:])]+([line.length-ds[-1]+ds[0]] if ds else [line.length])
        summary.append(dict(route_id=rid,selected=len(kept),largest_gap_m=round(max(gaps)),needs_more_evidence=len(kept)<2 or max(gaps)>1500))
    out=Path("build/stop-reassessment");out.mkdir(parents=True,exist_ok=True)
    for name,data in [("patterns.csv",rows),("coverage.csv",summary)]:
        with (out/name).open("w") as f:
            w=csv.DictWriter(f,fieldnames=list(data[0]));w.writeheader();w.writerows(data)
    print(json.dumps(summary))
if __name__=="__main__":run()
