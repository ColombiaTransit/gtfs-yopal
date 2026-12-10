"""Optional strict driving-time probe for the previously pinned corrected circuits.

No new geometry reconstruction. No stop dwell or boarding assumptions. The
original GeoJSON is required locally, with its exact recorded SHA-256. A
failed segment invalidates the entire route timing result; no replacement
shape or passenger GTFS is produced.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from urllib.parse import urlsplit,urlunsplit
import requests
from shapely.geometry import LineString,Point
from shapely.ops import substring

EXPECTED_SHA="094dcd3537431fb675c2dbfb03bd634448a74c3fafaa843c2764ec47ced2dfa9"
LON_SCALE=111320*math.cos(math.radians(5.32))
LAT_SCALE=110574
IDS={str(i) for i in range(1,15)}
MAX_CHUNK=1500
MAX_VIA_STEP=150


def checked_geometry(raw):
    if hashlib.sha256(raw).hexdigest()!=EXPECTED_SHA:
        raise ValueError("Corrected geometry SHA-256 mismatch; do not substitute a newer baseline")
    obj=json.loads(raw)
    if obj["type"]!="FeatureCollection" or len(obj["features"])!=14:
        raise ValueError("Expected 14 corrected circuits")
    result={}
    for f in obj["features"]:
        rid=str(f["properties"]["route_id"])
        p=f["geometry"]["coordinates"]
        if rid in result or f["geometry"]["type"]!="LineString" or p[0]!=p[-1] or len(p)<3:
            raise ValueError("Invalid closed circuit: "+rid)
        if not all(-72.7<float(lon)<-72.1 and 5<float(lat)<5.6 for lon,lat in p):
            raise ValueError("Coordinates outside Yopal")
        result[rid]=LineString([(float(lon)*LON_SCALE,float(lat)*LAT_SCALE) for lon,lat in p])
    if set(result)!=IDS or sum(len(g.coords) for g in result.values())!=5554:
        raise ValueError("Corrected circuit inventory mismatch")
    return result


def sample(g,step):
    n=max(1,math.ceil(g.length/step))
    return [g.interpolate(g.length*i/n) for i in range(n+1)]


def qa(reference,routed):
    if min(reference.length,routed.length)<=0:
        return {"accepted":False,"reason":"empty_geometry"}
    ratio=routed.length/reference.length
    first=Point(reference.coords[0]).distance(Point(routed.coords[0]))
    last=Point(reference.coords[-1]).distance(Point(routed.coords[-1]))
    a=max(p.distance(routed) for p in sample(reference,20))
    b=max(p.distance(reference) for p in sample(routed,20))
    return {"accepted":.85<=ratio<=1.15 and max(first,last)<=25 and max(a,b)<=50,
            "length_ratio":round(ratio,4),"start_snap_m":round(first,1),"end_snap_m":round(last,1),
            "reference_to_routed_max_m":round(a,1),"routed_to_reference_max_m":round(b,1)}


def via(g):
    n=max(1,math.ceil(g.length/MAX_VIA_STEP))
    points=[];headings=[]
    for i in range(n+1):
        d=g.length*i/n
        p=g.interpolate(d)
        a=g.interpolate(max(0,d-12));b=g.interpolate(min(g.length,d+12))
        points.append([p.x/LON_SCALE,p.y/LAT_SCALE])
        headings.append(math.degrees(math.atan2(b.x-a.x,b.y-a.y))%360)
    return points,headings


def endpoint(raw):
    u=urlsplit(raw)
    if u.scheme not in ("http","https") or not u.netloc or u.username or u.password:
        raise ValueError("Invalid configured router")
    path=u.path.rstrip("/")
    if path.endswith(("/route","/info")):
        path=path.rsplit("/",1)[0]
    return urlunsplit((u.scheme,u.netloc,path+"/route",u.query,""))


def route_chunk(session,url,profile,reference):
    points,headings=via(reference)
    body={"profile":profile,"points":points,"points_encoded":False,"instructions":False,
          "calc_points":True,"ch.disable":True,"pass_through":True,
          "headings":headings,"heading_penalty":300}
    try:
        r=session.post(url,json=body,timeout=(10,60),allow_redirects=False)
        if r.status_code==400:
            for k in ("ch.disable","pass_through","headings","heading_penalty"):
                body.pop(k)
            r=session.post(url,json=body,timeout=(10,60),allow_redirects=False)
        if r.status_code!=200:
            return {"accepted":False,"reason":"HTTP_"+str(r.status_code)}
        path=r.json()["paths"][0]
        actual=LineString([(float(x)*LON_SCALE,float(y)*LAT_SCALE) for x,y in path["points"]["coordinates"]])
        check=qa(reference,actual)
        seconds=float(path["time"])/1000
        speed=reference.length/seconds*3.6 if seconds>0 else 0
        if not math.isfinite(seconds) or not 1<=seconds<=1800 or not 3<=speed<=80:
            check.update(accepted=False,reason="implausible_drive_time")
        check.update(reference_m=round(reference.length,1),drive_seconds=round(seconds,2) if math.isfinite(seconds) else None)
        return check
    except (requests.RequestException,ValueError,TypeError,KeyError,IndexError):
        return {"accepted":False,"reason":"router_or_response_failure"}


def run(shapes,out):
    circuits=checked_geometry(shapes.read_bytes())
    return run_circuits(circuits,out,EXPECTED_SHA,"exact_prior_corrected_geometry")


def run_circuits(circuits,out,source_sha,source_status):
    if not circuits:
        out.parent.mkdir(parents=True,exist_ok=True)
        out.write_text(json.dumps({"status":"no_valid_timing_candidates","source_sha256":source_sha,"source_status":source_status,"route_count":0,"accepted_count":0,"results":[]},indent=2)+"\n")
        return []
    url=endpoint(os.environ.get("GRAPHHOPPER_URL",""))
    cid=os.getenv("CF_ACCESS_CLIENT_ID","");secret=os.getenv("CF_ACCESS_CLIENT_SECRET","")
    if bool(cid)!=bool(secret):
        raise ValueError("Incomplete configured router access")
    session=requests.Session()
    session.headers.update({"Accept":"application/json","User-Agent":"ColombiaTransit circuit timing research"})
    if cid:
        session.headers.update({"CF-Access-Client-Id":cid,"CF-Access-Client-Secret":secret})
    profile=os.getenv("GRAPHHOPPER_PROFILE","bus")
    results=[]
    for rid,line in sorted(circuits.items(),key=lambda x:int(x[0])):
        n=max(1,math.ceil(line.length/MAX_CHUNK))
        details=[]
        for i in range(n):
            part=substring(line,line.length*i/n,line.length*(i+1)/n)
            check=route_chunk(session,url,profile,part)
            details.append({"chunk":i+1,**check})
            if not check["accepted"]:
                break
        accepted=len(details)==n and all(c["accepted"] for c in details)
        result={"route_id":rid,"accepted":accepted,"chunks_required":n,
                "drive_seconds":round(sum(c["drive_seconds"] for c in details)) if accepted else None,
                "chunks":details}
        results.append(result)
        print(json.dumps({k:v for k,v in result.items() if k!="chunks"}),flush=True)
        if not accepted and details[-1].get("reason") in ("HTTP_401","HTTP_403","HTTP_429"):
            break
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps({"status":"estimated_driving_only_not_passenger_schedule",
        "source_sha256":source_sha,"source_status":source_status,"profile":profile,"route_count":len(results),
        "accepted_count":sum(r["accepted"] for r in results),"results":results},indent=2)+"\n")
    return results


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--shapes",type=Path,required=True)
    p.add_argument("--out",type=Path,default=Path("build/circuit-time-audit/graphhopper-drive-times.json"))
    a=p.parse_args()
    run(a.shapes,a.out)
