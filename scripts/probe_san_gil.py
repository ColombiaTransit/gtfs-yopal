"""San Gil public route data inventory; no changes to Yopal or GTFS generation."""
import csv, json, hashlib, math, unicodedata, re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
OUT=Path("san-gil-research");OUT.mkdir(exist_ok=True)
BASE="https://rutas-busetas-yopal-default-rtdb.firebaseio.com/features/"
SERVICE=["horarioLunVie","horarioSab","horarioDomFest","frecuenciaLunVie","frecuenciaSab","frecuenciaDomFest"]
MAPS={
"La Libertad - Hospital":"https://cotrasangil.com/storage/0oPAMDIijwYjIEvVrJFuCMS0fePVe44yHNrK2YKc.jpg",
"Mateguadua":"https://cotrasangil.com/storage/whBZa0t6AppLzJeEduCnJBp2fHoZmQHF9mzlMY5s.jpg",
"Tierrero":"https://cotrasangil.com/storage/HiYIj2qliPsgyYsKlxpJxK9kVAvrG5nXUP3Lt3vH.jpg",
"Villa Olímpica - Hospital":"https://cotrasangil.com/storage/F905PU97zTrz15W5X7Tk30KbhcJggYbzWEke3Len.jpg"}
def get(url):
    with urlopen(Request(url,headers={"User-Agent":"ColombiaTransit-SanGil-Research/1.0","Accept":"*/*"}),timeout=45) as r:
        raw=r.read(30_000_001)
        if len(raw)>30_000_000:raise ValueError("Too large")
        return raw
def save(name,v):
    (OUT/name).write_text(json.dumps(v,ensure_ascii=False,indent=2),encoding="utf-8")
def norm(s):
    return "".join(c for c in unicodedata.normalize("NFKD",str(s).lower()) if not unicodedata.combining(c))
def records(data):
    if isinstance(data,dict) and any(k in data for k in ("nameRoute","numRuta","salida","llegada")):return [("root",data)]
    entries=data.items() if isinstance(data,dict) else enumerate(data) if isinstance(data,list) else []
    return [(str(k),v) for k,v in entries if isinstance(v,dict) and any(k in v for k in ("nameRoute","numRuta","salida","llegada"))]
def near(lon,lat):return -73.35<=lon<=-72.95 and 6.35<=lat<=6.75
def coords(v):
    if isinstance(v,(list,tuple)) and len(v) in (2,3) and all(isinstance(n,(int,float)) and not isinstance(n,bool) and math.isfinite(n) for n in v[:2]):
        a,b=v[:2]
        if near(a,b):return (a,b)
        if near(b,a):return (b,a)
    if isinstance(v,dict):
        a=v.get("lon",v.get("lng",v.get("longitude")));b=v.get("lat",v.get("latitude"))
        if all(isinstance(n,(float,int)) and not isinstance(n,bool) for n in (a,b)) and near(a,b):return a,b
    return None
def distance(a,b):
    x,y=map(math.radians,a);u,v=map(math.radians,b)
    h=math.sin((v-y)/2)**2+math.cos(y)*math.cos(v)*math.sin((u-x)/2)**2
    return 6371000*2*math.asin(math.sqrt(min(1,h)))
def geometry(v):
    # Preserve source order and distinguish nested segments from flat arrays.
    items=list(v.values()) if isinstance(v,dict) else v if isinstance(v,list) else []
    flat=[coords(i) for i in items]
    points=[p for p in flat if p]
    length=sum(distance(a,b) for a,b in zip(flat,flat[1:]) if a and b)
    return {"type":type(v).__name__,"items":len(items),"valid_local_points":len(points),"invalid_or_nested_items":len(items)-len(points),
            "length_km":round(length/1000,3) if len(points)>1 else None,
            "start":points[0] if points else None,"end":points[-1] if points else None,
            "endpoint_gap_m":round(distance(points[0],points[-1]),2) if len(points)>1 else None}
def main():
    attempts=[];data=None;rr=[]
    # Only public San Gil route paths. Try spelling variants if the previously
    # documented key returns null; do not query private or unrelated records.
    for city in ("san_gil","sangil","sanGil"):
        url=BASE+city+"/rutas.json"
        try:
            raw=get(url);candidate=json.loads(raw);found=records(candidate)
            attempts.append({"url":url,"records":len(found),"status":"received" if found else "empty_or_unexpected"})
            if found:
                data=candidate;rr=found
                (OUT/"routes.raw.json").write_bytes(raw)
                break
        except Exception as e:attempts.append({"url":url,"status":"failed","error":type(e).__name__,"http":getattr(e,"code",None)})
    save("source.json",{"retrieved_at":datetime.now(timezone.utc).isoformat(),"attempts":attempts,"sha256":hashlib.sha256(raw).hexdigest() if rr else None})
    mapresults=[]
    for i,(name,url) in enumerate(MAPS.items(),1):
        try:
            img=get(url)
            if not img.startswith(b"\xff\xd8\xff"):raise ValueError("Not a JPEG")
            fname=f"cotrasangil-{i}.jpg";(OUT/fname).write_bytes(img)
            mapresults.append({"name":name,"url":url,"file":fname,"sha256":hashlib.sha256(img).hexdigest()})
        except Exception as e:mapresults.append({"name":name,"url":url,"error":type(e).__name__})
    save("operator-maps.json",mapresults)
    result=[]
    landmarks=["almendros","san martin","ciudadela","galan","villa olimpica","mateguadua","tierrero","fatima","santander","cementos","paloblanca","bella isla","libertad","bosque","hospital"]
    for key,r in rr:
        text=norm(" ".join(str(r.get(k,"")) for k in ("nameRoute","sitios","sitiosExtend")))
        result.append({"source_key":key,"nameRoute":r.get("nameRoute"),"numRuta":r.get("numRuta"),"enabled":r.get("enabled"),
                       "service":{k:r.get(k) for k in SERVICE},"geometry":{k:geometry(r.get(k)) for k in ("salida","llegada")},
                       "velocity":r.get("velocity"),"landmark_candidates":[k for k in landmarks if k in text],
                       "fields":sorted(r),"possible_stop_fields":[k for k in r if re.search(r"parader|stop|halte",k,re.I)]})
    save("route_inventory.json",result)
    with (OUT/"route_inventory.csv").open("w",encoding="utf-8",newline="") as f:
        w=csv.writer(f);w.writerow(["source_key","nameRoute","numRuta","enabled",*SERVICE,"salida_points","salida_km","salida_endpoint_gap_m","llegada_points","llegada_km","llegada_endpoint_gap_m","landmark_candidates"])
        for r in result:
            w.writerow([r["source_key"],r["nameRoute"],json.dumps(r["numRuta"]),r["enabled"],*[r["service"][k] for k in SERVICE],*[r["geometry"][k][m] for k in ("salida","llegada") for m in ("valid_local_points","length_km","endpoint_gap_m")],"|".join(r["landmark_candidates"])])
    summary={"route_records":len(result),"enabled_true":sum(r["enabled"] is True for r in result),"operator_maps_downloaded":sum("file" in x for x in mapresults),"service_values":{k:dict(Counter(str(r["service"][k]) for r in result)) for k in SERVICE},"limitations":"Historical circular service and current route equivalence not proven. Flat coordinate length excludes gaps; stop names and boarding not inferred. No rights or current service verification."}
    save("summary.json",summary);print(json.dumps(summary,ensure_ascii=False,indent=2))
    for r in result:print(json.dumps(r,ensure_ascii=False))
    if not result:raise RuntimeError("No accessible San Gil route records; see source.json")
if __name__=="__main__":main()
