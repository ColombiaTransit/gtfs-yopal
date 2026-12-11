"""Reproject historical and OSM stop evidence onto the corrected legal-draft circuits.
No output is an operational GTFS stop or permission for continuous boarding.
"""
import argparse,csv,hashlib,json,math
from collections import defaultdict,Counter
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SHAPE_SHA='094dcd3537431fb675c2dbfb03bd634448a74c3fafaa843c2764ec47ced2dfa9'
OSM_SHA='5bb7368e85d7f2bf5410b31c65740406d563fae1794f53eb0e000843ba4ba861'

def read(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def write(path,rows,fields):
    with path.open('w',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,extrasaction='ignore');w.writeheader();w.writerows(rows)
def xy(q):return ((q[0]+72.4)*111319.49*math.cos(math.radians(5.32)),(q[1]-5.32)*110574.)
def project(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1];ss=dx*dx+dy*dy
    t=max(0.,min(1.,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/ss)) if ss else 0.
    return math.hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy),t

def main():
    p=argparse.ArgumentParser();p.add_argument('--shapes',type=Path,required=True);p.add_argument('--osm',type=Path,required=True);p.add_argument('--locations',type=Path,default=ROOT/'research/historical-stops/yopal_deduplicated_locations.csv');p.add_argument('--raw',type=Path,default=ROOT/'research/historical-stops/yopal_historical_stop_candidates.csv');p.add_argument('--out',type=Path,required=True);p.add_argument('--reference-sha',default=SHAPE_SHA);p.add_argument('--osm-sha',default=OSM_SHA);a=p.parse_args()
    for path,sha in ((a.shapes,a.reference_sha),(a.osm,a.osm_sha)):
        if hashlib.sha256(path.read_bytes()).hexdigest()!=sha:raise SystemExit('Input snapshot mismatch: '+path.name)
    a.out.mkdir(parents=True,exist_ok=True)
    shape=json.loads(a.shapes.read_text());osm=json.loads(a.osm.read_text());obj={}
    for e in osm['elements']:
        k=(e['type'],e['id']);old=obj.get(k,{});obj[k]={**old,**e,'tags':{**old.get('tags',{}),**e.get('tags',{})}}
    nodes={i:(e['lon'],e['lat']) for (t,i),e in obj.items() if t=='node' and 'lon' in e}
    ways=defaultdict(set)
    for (t,i),e in obj.items():
        if t=='way' and e.get('tags',{}).get('highway'):
            for n,m in zip(e.get('nodes',[]),e.get('nodes',[])[1:]):
                if n in nodes and m in nodes:
                    ways[nodes[n],nodes[m]].add(str(i));ways[nodes[m],nodes[n]].add(str(i))
    catalog=[];members=set()
    route_members=defaultdict(set)
    for (typ,i),e in obj.items():
        tags=e.get('tags',{})
        ref=tags.get('ref','').strip().upper().removeprefix('R')
        if typ=='relation' and tags.get('type')=='route' and tags.get('route')=='bus' and ref in {str(n) for n in range(1,15)}:
            for m in e.get('members',[]):
                if m.get('type')=='node' and m.get('role','').startswith(('stop','platform')):
                    route_members[m['ref']].add(ref)
    for r in read(a.locations):
        ids=r['source_candidate_ids'].split(';');members.update(ids)
        catalog.append(dict(stop_candidate_id=r['location_candidate_id'],lat=float(r['latitude']),lon=float(r['longitude']),historical_routes=r['historical_route_ids'],source_ids=';'.join(ids),evidence='historical_map_2017',osm_way_id=r['osm_way_id'],name_hint=r.get('road_name',''),current_stop_verified='false'))
    raw=read(a.raw)
    assert len(catalog)==109 and len(members)==118 and len(raw)==138 and members<={r['candidate_id'] for r in raw}
    for r in raw:
        if r['candidate_id'] not in members:
            catalog.append(dict(stop_candidate_id='OUTLIER-'+r['candidate_id'],lat=float(r['latitude']),lon=float(r['longitude']),historical_routes=r['route_id'],source_ids=r['candidate_id'],evidence='historical_outlier_review_only',osm_way_id='',name_hint=r['nearest_osm_road'],current_stop_verified='false'))
    excluded=[]
    for (t,i),e in obj.items():
        tags=e.get('tags',{})
        if t!='node' or not (tags.get('highway')=='bus_stop' or tags.get('public_transport') in ('platform','stop_position')):continue
        if tags.get('network','').lower()=='regional' or i==6966216387:
            excluded.append({'osm_id':i,'name':tags.get('name',''),'reason':'regional_or_intermunicipal_no_urban_route_evidence'});continue
        catalog.append(dict(stop_candidate_id='OSM-'+str(i),lat=e['lat'],lon=e['lon'],historical_routes='',source_ids='OSM node '+str(i),evidence='osm_platform_unassigned',osm_way_id='',name_hint=tags.get('name',''),current_stop_verified='false',osm_relation_routes=';'.join(sorted(route_members.get(i,set()),key=int))))
    geom={str(f['properties']['route_id']):[tuple(q) for q in f['geometry']['coordinates']] for f in shape['features']}
    assert set(geom)=={str(i) for i in range(1,15)}
    segments={};lengths={}
    for rid,line in geom.items():
        assert line[0]==line[-1];dist=0.;segments[rid]=[]
        for i,(u,v) in enumerate(zip(line,line[1:])):
            x,y=xy(u),xy(v);d=math.dist(x,y)
            if not d:raise ValueError('Zero edge in '+rid)
            segments[rid].append((i,u,v,x,y,dist,d,ways[u,v]));dist+=d
        lengths[rid]=dist
    results=[];outside=[];near_by=defaultdict(list)
    for c in catalog:
        p=xy((c['lon'],c['lat']));own=set(c['historical_routes'].split(';'))-{''}
        for rid,segs in segments.items():
            hits=[];nearest=math.inf
            for i,u,v,x,y,chain,d,road in segs:
                distance,t=project(p,x,y);nearest=min(nearest,distance)
                if distance<=50:hits.append((i,distance,chain+t*d,t,u,v,road))
            if not hits:
                if rid in own:outside.append({'route_id':rid,'stop_candidate_id':c['stop_candidate_id'],'nearest_m':round(nearest,2),'reason':'own_historical_outside_50m'})
                continue
            # Separate geographically close but non-consecutive passages; join the loop seam.
            groups=[]
            for h in hits:
                if not groups or h[0]!=groups[-1][-1][0]+1:groups.append([])
                groups[-1].append(h)
            if len(groups)>1 and groups[0][0][0]==0 and groups[-1][-1][0]==len(segs)-1:
                groups[0]=groups[-1]+groups[0];groups.pop()
            for g in groups:
                h=min(g,key=lambda z:(z[1],z[0]));i,distance,chain,t,u,v,road=h
                row={'route_id':rid,'stop_candidate_id':c['stop_candidate_id'],'own_historical':str(rid in own).lower(),'evidence':c['evidence'],'pass_count':len(groups),'distance_m':round(distance,2),'chainage_m':round(chain,2),'segment_index':i,'segment_fraction':round(t,6),'road_match':str(bool(c['osm_way_id']) and c['osm_way_id'] in road).lower(),'way_ids':';'.join(sorted(road)),'projected_lon':round(u[0]+t*(v[0]-u[0]),8),'projected_lat':round(u[1]+t*(v[1]-u[1]),8),'current_stop_verified':'false','include_in_gtfs':'false','_edge':(u,v)}
                near_by[c['stop_candidate_id']].append(row)
    plan=[]
    for group in near_by.values():
        by_route=defaultdict(list)
        for r in group:by_route[r['route_id']].append(r)
        # A uniquely road-compatible and distinctly closer passage may be
        # retained for manual review, never treated as proven direction.
        preferred=set()
        for rr in by_route.values():
            match=[r for r in rr if r['road_match']=='true']
            if len(rr)>1 and len(match)==1 and match[0]['own_historical']=='true' and match[0]['evidence']=='historical_map_2017' and all(r['distance_m']>=match[0]['distance_m']+5 for r in rr if r is not match[0]):
                preferred.add(id(match[0]))
        supported={r['_edge'] for r in group if r['own_historical']=='true' and r['pass_count']==1 and r['road_match']=='true' and r['evidence']=='historical_map_2017'}
        for r in group:
            if r['evidence']=='historical_outlier_review_only':kind='outlier_review_only'
            elif r['evidence']=='osm_platform_unassigned':kind='osm_platform_unassigned'
            elif id(r) in preferred:kind='own_historical_road_preferred_hypothesis'
            elif r['pass_count']>1:kind='multiple_passes_review'
            elif r['own_historical']=='true':kind='own_historical_same_way' if r['road_match']=='true' else 'own_historical_nearby_review'
            elif r['_edge'] in supported and r['road_match']=='true':kind='shared_directed_edge_hypothesis'
            else:kind='proximity_only'
            r['classification']=kind;results.append(r)
            if kind in ('own_historical_same_way','own_historical_road_preferred_hypothesis','shared_directed_edge_hypothesis'):plan.append(dict(r))
    results.sort(key=lambda r:(int(r['route_id']),r['chainage_m'],r['stop_candidate_id']))
    plan.sort(key=lambda r:(int(r['route_id']),r['chainage_m'],r['stop_candidate_id']))
    summary=[]
    for rid in sorted(geom,key=int):
        rs=[r for r in results if r['route_id']==rid];ps=[r for r in plan if r['route_id']==rid];n=Counter(r['classification'] for r in ps)
        for i,r in enumerate(ps,1):r['candidate_sequence']=i
        positions=[0.]+[r['chainage_m'] for r in ps]+[lengths[rid]]
        summary.append({'route_id':rid,'length_m':round(lengths[rid],1),'nearby_locations':len({r['stop_candidate_id'] for r in rs}),'own_same_way':n['own_historical_same_way'],'own_preferred_road_hypotheses':n['own_historical_road_preferred_hypothesis'],'shared_edge_hypotheses':n['shared_directed_edge_hypothesis'],'selected_candidate_count':len(ps),'max_gap_m_including_endpoints':round(max(b-c for c,b in zip(positions,positions[1:])),1),'verified_operational_stops':0,'release_ready':'false'})
    assert len(catalog)==len({r['stop_candidate_id'] for r in catalog}) and len({(r['route_id'],r['stop_candidate_id']) for r in plan})==len(plan)
    fields=['route_id','stop_candidate_id','own_historical','evidence','classification','pass_count','distance_m','chainage_m','segment_index','segment_fraction','road_match','way_ids','projected_lon','projected_lat','current_stop_verified','include_in_gtfs']
    write(a.out/'stop-catalog.csv',catalog,list(catalog[0])+['osm_relation_routes']);write(a.out/'stop-passage-candidates.csv',results,fields);write(a.out/'stop-pattern-review.csv',plan,fields+['candidate_sequence']);write(a.out/'historical-unmatched.csv',outside,['route_id','stop_candidate_id','nearest_m','reason']);write(a.out/'osm-exclusions.csv',excluded,['osm_id','name','reason']);write(a.out/'stop-coverage.csv',summary,list(summary[0]))
    close_pairs=[];by_id={c['stop_candidate_id']:c for c in catalog}
    for first,second in zip(plan,plan[1:]):
        if first['route_id']!=second['route_id']:continue
        gap=second['chainage_m']-first['chainage_m']
        if gap<=20:
            x,y=[by_id[r['stop_candidate_id']] for r in (first,second)]
            separation=math.dist(xy((x['lon'],x['lat'])),xy((y['lon'],y['lat'])))
            close_pairs.append(dict(route_id=first['route_id'],candidate_a=first['stop_candidate_id'],candidate_b=second['stop_candidate_id'],along_route_separation_m=round(gap,2),source_coordinate_separation_m=round(separation,2),decision='duplicate_or_same_pass_review_no_auto_merge'))
    write(a.out/'close_candidate_pairs.csv',close_pairs,['route_id','candidate_a','candidate_b','along_route_separation_m','source_coordinate_separation_m','decision'])
    assert all(r['include_in_gtfs']=='false' and r['current_stop_verified']=='false' for r in results+plan)
    print(json.dumps({'locations':len(catalog),'historical_groups':109,'historical_outliers':20,'osm_unassigned':len(catalog)-129,'excluded_regional_osm':len(excluded),'nearby_passes':len(results),'selected_pattern_candidates':len(plan),'selected_location_ids':len({r['stop_candidate_id'] for r in plan}),'close_candidate_pairs':len(close_pairs),'verified_stops':0,'routes':summary},indent=2))
if __name__=='__main__':main()
