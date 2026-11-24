"""Opt-in read-only YouTube Analytics; conservative, reproducible recommendations."""
import argparse,json,os,sqlite3,datetime,math
from pathlib import Path

def collect(db, service, start, end):
    response=service.reports().query(ids='channel==MINE',startDate=start,endDate=end,dimensions='video',metrics='views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage',maxResults=200,sort='-views').execute()
    names=[h['name'] for h in response['columnHeaders']]
    required={'video','views','averageViewPercentage'}
    if not required.issubset(names): raise ValueError('Missing metrics')
    rows=[dict(zip(names,r)) for r in response.get('rows',[])]
    with sqlite3.connect(db) as c:
        c.execute('CREATE TABLE IF NOT EXISTS analytics (start TEXT,end TEXT,video TEXT,views INTEGER,retention REAL, payload TEXT,PRIMARY KEY(start,end,video))')
        for r in rows:
            c.execute('INSERT OR REPLACE INTO analytics VALUES (?,?,?,?,?,?)',(start,end,r['video'],r['views'],r['averageViewPercentage'],json.dumps(r)))
    return rows

def recommend(rows, mapping):
    groups={}
    for r in rows:
        tag=mapping.get(r['video']); v=r.get('views'); p=r.get('averageViewPercentage')
        if not tag or not isinstance(v,(int,float)) or not isinstance(p,(int,float)) or not math.isfinite(p) or v<100 or p<0: continue
        groups.setdefault(tag,[]).append(p)
    eligible={k:sum(v)/len(v) for k,v in groups.items() if len(v)>=5}
    if len(eligible)<2: return {'status':'insufficient_data','preferred_genre':None,'scores':eligible,'exploration_share':1.0}
    return {'status':'recommendation','preferred_genre':max(eligible,key=eligible.get),'scores':eligible,'exploration_share':0.3}

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',default='out/analytics.sqlite3');p.add_argument('--mapping',type=Path);p.add_argument('--execute',action='store_true');a=p.parse_args()
    if not a.execute: print(json.dumps({'status':'disabled','message':'No external requests made'}));return
    if os.getenv('YOUTUBE_ANALYTICS_ENABLED')!='true': raise SystemExit('Analytics disabled')
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    credentials=Credentials.from_authorized_user_info(json.loads(os.environ['YOUTUBE_ANALYTICS_OAUTH_JSON']))
    service=build('youtubeAnalytics','v2',credentials=credentials,cache_discovery=False)
    end=datetime.date.today()-datetime.timedelta(days=3);start=end-datetime.timedelta(days=27)
    Path(a.db).parent.mkdir(parents=True,exist_ok=True)
    rows=collect(a.db,service,str(start),str(end)); mapping=json.loads(a.mapping.read_text()) if a.mapping else {}
    print(json.dumps({'start':str(start),'end':str(end),'videos_returned':len(rows),'views_in_returned_rows':sum(r['views'] for r in rows),'recommendation':recommend(rows,mapping)},ensure_ascii=False))
if __name__=='__main__':main()
