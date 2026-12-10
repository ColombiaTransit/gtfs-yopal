"""Run private GraphHopper on newly recovered reference candidates.

Keep the reference untouched. Emit routed candidate geometry only for
complete routes whose every chunk passes strict alignment and ordered via
checks. Failed routes keep their reference candidate and explicit diagnostic.
Neither output is an approved passenger pattern.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from shapely.geometry import LineString,Point
from shapely.ops import substring
import requests
from probe_circuit_drive_times import LON_SCALE,LAT_SCALE,endpoint,qa,via

MAX_CHUNK=1500
MIN_CHUNK=100


def earliest_passage(coords, cumulative, point, lo, hi, tolerance):
    """Earliest feasible chainage inside the point's tolerance disc.

    Unlike projecting to the closest later occurrence, this cannot jump past
    a valid earlier occurrence on a loop or overlapping street.
    """
    from bisect import bisect_right
    px,py=point.x,point.y
    for i in range(max(0,bisect_right(cumulative,lo)-1),len(coords)-1):
        start,end=cumulative[i:i+2]
        if start>hi:
            break
        if end<lo or end<=start:
            continue
        x,y=coords[i];u,v=coords[i+1][0]-x,coords[i+1][1]-y
        l=end-start
        along=((px-x)*u+(py-y)*v)/l
        perp2=max(0.0,(px-x)**2+(py-y)**2-along**2)
        if perp2>tolerance*tolerance:
            continue
        delta=math.sqrt(max(0.0,tolerance*tolerance-perp2))
        left=max(start,lo,start+along-delta)
        right=min(end,hi,start+along+delta)
        if left<=right+1e-8:
            return min(right,left)
    if lo<=line_end(cumulative)<=hi and point.distance(Point(coords[-1]))<=tolerance:
        return line_end(cumulative)
    return None


def line_end(cumulative):
    return cumulative[-1]


def ordered_passage(line,points,tolerance=25,windows=None):
    """Test existence of ordered passages; optionally constrain chainage."""
    coords=list(line.coords)
    cum=[0.0]
    for a,b in zip(coords,coords[1:]):
        cum.append(cum[-1]+math.hypot(b[0]-a[0],b[1]-a[1]))
    cursor=0.0
    if windows is None:
        windows=[(0,cum[-1])]*len(points)
    if len(windows)!=len(points):
        raise ValueError("Anchor/window mismatch")
    for p,(lo,hi) in zip(points,windows):
        cursor=earliest_passage(coords,cum,p,max(cursor,lo,0.0),min(hi,cum[-1]),tolerance)
        if cursor is None:
            return False
    return True


def anchor_windows(reference, anchors, pieces):
    """Restrict each legal anchor to the corresponding routed chunk.

    The accepted chunk length ratio bounds scale error, but internal
    chainage can differ. The anchor must lie within the matching chunk,
    with at most 50m of along-route seam allowance.
    """
    coords=list(reference.coords)
    cum=[0.0]
    for a,b in zip(coords,coords[1:]):
        cum.append(cum[-1]+math.hypot(b[0]-a[0],b[1]-a[1]))
    from bisect import bisect_left
    ref_ends=[];routed_ranges=[];ref_pos=0.0;routed_pos=0.0;previous=None
    for line,d in pieces:
        if previous is not None:
            routed_pos+=Point(previous).distance(Point(line.coords[0]))
        ref_pos+=d["reference_m"]
        ref_ends.append(ref_pos)
        routed_ranges.append((routed_pos,routed_pos+line.length))
        routed_pos+=line.length
        previous=line.coords[-1]
    result=[]
    for a in anchors:
        pos=cum[a["vertex_index"]]
        j=min(len(ref_ends)-1,bisect_left(ref_ends,pos))
        lo,hi=routed_ranges[j]
        result.append((max(0,lo-50),hi+50))
    return result


def query(session,url,profile,reference,step=150):
    n=max(1,math.ceil(reference.length/step))
    points=[];headings=[];checks=[]
    for i in range(n+1):
        d=reference.length*i/n
        p=reference.interpolate(d)
        a=reference.interpolate(max(0,d-12));b=reference.interpolate(min(reference.length,d+12))
        points.append([p.x/LON_SCALE,p.y/LAT_SCALE]);checks.append(p)
        headings.append(math.degrees(math.atan2(b.x-a.x,b.y-a.y))%360)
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
            return None,{"accepted":False,"reason":"HTTP_"+str(r.status_code)}
        path=r.json()["paths"][0]
        line=LineString([(float(x)*LON_SCALE,float(y)*LAT_SCALE) for x,y in path["points"]["coordinates"]])
        d=qa(reference,line)
        seconds=float(path["time"])/1000
        speed=reference.length/seconds*3.6 if seconds>0 else 0
        d.update(drive_seconds=round(seconds,2) if math.isfinite(seconds) else None,
                 reference_m=round(reference.length,1),routed_m=round(line.length,1),
                 ordered_vias=ordered_passage(line,checks))
        if not math.isfinite(seconds) or not 1<=seconds<=1800 or not 3<=speed<=80:
            d.update(accepted=False,reason="implausible_drive_time")
        elif not d["accepted"] or not d["ordered_vias"]:
            d.update(accepted=False,reason="geometry_or_via_order_mismatch")
        return line if d["accepted"] else None,d
    except (requests.RequestException,ValueError,TypeError,KeyError,IndexError):
        return None,{"accepted":False,"reason":"router_or_response_failure"}


def segment(session,url,profile,ref,depth=0):
    line,d=query(session,url,profile,ref,150 if depth==0 else 75)
    if line is not None:
        return [(line,d)],[d]
    if d.get("reason") not in ("geometry_or_via_order_mismatch","implausible_drive_time") or depth>=3 or ref.length<2*MIN_CHUNK:
        return None,[d]
    a,qa1=segment(session,url,profile,substring(ref,0,ref.length/2),depth+1)
    if a is None:
        return None,[d,*qa1]
    b,qa2=segment(session,url,profile,substring(ref,ref.length/2,ref.length),depth+1)
    return (a+b if b is not None else None),[d,*qa1,*qa2]


def run(folder):
    source=folder/"recovered-reference.geojson"
    raw=source.read_bytes()
    digest=hashlib.sha256(raw).hexdigest()
    report=json.loads((folder/"recovery-report.json").read_text())
    if report["reference_sha256"]!=digest:
        raise ValueError("Recovered reference digest mismatch")
    obj=json.loads(raw)
    valid={r["route_id"] for r in report["routes"] if r["status"]=="recovered_reference_candidate"}
    features=obj["features"]
    if len(features)!=len(valid) or {f["properties"]["route_id"] for f in features}!=valid:
        raise ValueError("Recovered route inventory mismatch")
    url=endpoint(os.environ.get("GRAPHHOPPER_URL",""))
    cid=os.getenv("CF_ACCESS_CLIENT_ID","");secret=os.getenv("CF_ACCESS_CLIENT_SECRET","")
    if bool(cid)!=bool(secret):
        raise ValueError("Incomplete configured router access")
    session=requests.Session()
    session.headers.update({"Accept":"application/json","User-Agent":"ColombiaTransit circuit routing research"})
    if cid:
        session.headers.update({"CF-Access-Client-Id":cid,"CF-Access-Client-Secret":secret})
    profile=os.getenv("GRAPHHOPPER_PROFILE","bus")
    results=[];output=[];fatal=False
    for f in features:
        rid=f["properties"]["route_id"]
        reference=LineString([(x*LON_SCALE,y*LAT_SCALE) for x,y in f["geometry"]["coordinates"]])
        n=max(1,math.ceil(reference.length/MAX_CHUNK))
        details=[];pieces=[];failed=False
        for i in range(n):
            part=substring(reference,reference.length*i/n,reference.length*(i+1)/n)
            accepted,diagnostics=segment(session,url,profile,part)
            details.append({"chunk":i+1,"accepted":accepted is not None,"attempts":diagnostics})
            if accepted is None:
                failed=True
                fatal=any(d.get("reason") in ("HTTP_401","HTTP_403","HTTP_429") for d in diagnostics)
                break
            pieces.extend(accepted)
        row={"route_id":rid,"accepted":False,"chunks_required":n,"chunks":details,"drive_seconds":None}
        if not failed and pieces:
            coords=[]
            seam_ok=True
            for line,_ in pieces:
                c=list(line.coords)
                if coords and Point(coords[-1]).distance(Point(c[0]))>5:
                    seam_ok=False;break
                coords.extend(c if not coords or coords[-1]!=c[0] else c[1:])
            if seam_ok and len(coords)>=3 and Point(coords[0]).distance(Point(coords[-1]))<=5:
                # Close only a checked <=5m snapping gap, not an arbitrary route gap.
                if coords[-1]!=coords[0]:
                    coords.append(coords[0])
                actual=LineString(coords)
                full=qa(reference,actual)
                anchors=[Point(reference.coords[a["vertex_index"]]) for a in f["properties"]["ordered_anchors"]]
                windows=anchor_windows(reference,f["properties"]["ordered_anchors"],pieces)
                anchor_ok=ordered_passage(actual,anchors,50,windows)
                row.update(full_geometry_qa=full,ordered_legal_anchors=anchor_ok)
                if full["accepted"] and anchor_ok:
                    elapsed=round(sum(d["drive_seconds"] for _,d in pieces))
                    row.update(accepted=True,drive_seconds=elapsed,full_geometry_qa=full)
                    output.append({"type":"Feature","properties":{"route_id":rid,"approved":False,
                        "status":"graphhopper_driving_candidate","reference_sha256":digest,"drive_seconds":elapsed,
                        "routed_length_m":round(actual.length,1),"profile":profile,
                        "source":"OpenStreetMap contributors / private GraphHopper"},
                        "geometry":{"type":"LineString","coordinates":[[x/LON_SCALE,y/LAT_SCALE] for x,y in coords]}})
                else:
                    row["reason"]="whole_circuit_geometry_or_anchor_order"
            else:
                row["reason"]="chunk_seam_or_loop_closure"
        results.append(row)
        print("GRAPH_HOPPER",json.dumps({k:v for k,v in row.items() if k!="chunks"}),flush=True)
        if fatal:
            break
    (folder/"graphhopper-candidates.geojson").write_text(json.dumps({"type":"FeatureCollection","features":output})+"\n")
    (folder/"graphhopper-rebuild-report.json").write_text(json.dumps({"reference_sha256":digest,"profile":profile,
        "recovered_count":len(valid),"attempted_count":len(results),"accepted_count":len(output),
        "status":"research_driving_candidates_only","routes":results,"publishable_gtfs":False},indent=2)+"\n")
    print("GRAPH_HOPPER_ACCEPTED",len(output),"/14")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--folder",type=Path,required=True)
    run(p.parse_args().folder)
