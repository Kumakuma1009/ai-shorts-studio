"""Integrated local pipeline; external calls are individually opt-in."""
import argparse, json, os, random, sqlite3, datetime
from pathlib import Path
from planner import reserve
from analytics import recommend, collect
from studio import generate
from publish import publish

GENRES = ('ocean','space','mystery','desert')

def choose_genre(report, rng=random):
    preferred=report.get('preferred_genre')
    if preferred in GENRES and report.get('status')=='recommendation' and rng.random()>=0.3:
        return preferred
    return rng.choice(GENRES)

def get_report(state):
    mapping={}
    ledger=state/'uploads.sqlite3'
    if ledger.exists():
        with sqlite3.connect(ledger) as c:
            mapping=dict(c.execute('SELECT video_id,genre FROM uploads JOIN video_genres ON uploads.key=video_genres.story_id WHERE state=?',('verified',))) if c.execute("SELECT count(*) FROM sqlite_master WHERE name IN ('video_genres','uploads')").fetchone()[0]==2 else {}
    db=state/'analytics.sqlite3'
    if not db.exists(): return recommend([],mapping)
    with sqlite3.connect(db) as c:
        latest=c.execute('SELECT start,end FROM analytics ORDER BY end DESC,start DESC LIMIT 1').fetchone()
        rows=[json.loads(r[0]) for r in c.execute('SELECT payload FROM analytics WHERE start=? AND end=?',latest)] if latest else []
    return recommend(rows,mapping)

def run(state, output, gemini=False, flux=False, upload=False, refresh=False):
    state=Path(state); state.mkdir(parents=True,exist_ok=True)
    if refresh:
        if os.getenv('YOUTUBE_ANALYTICS_ENABLED')!='true': raise ValueError('Analytics disabled')
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        svc=build('youtubeAnalytics','v2',credentials=Credentials.from_authorized_user_info(json.loads(os.environ['YOUTUBE_ANALYTICS_OAUTH_JSON'])),cache_discovery=False)
        end=datetime.date.today()-datetime.timedelta(days=3)
        collect(state/'analytics.sqlite3',svc,str(end-datetime.timedelta(days=27)),str(end))
    report=get_report(state); genre=choose_genre(report)
    story=reserve(state/'stories.sqlite3',gemini,genre=genre)
    story['genre']=genre
    generate(Path(output),flux,story)
    ledger=state/'uploads.sqlite3'
    with sqlite3.connect(ledger) as c:
        c.execute('CREATE TABLE IF NOT EXISTS video_genres (story_id TEXT PRIMARY KEY, genre TEXT)')
        c.execute('INSERT OR REPLACE INTO video_genres VALUES (?,?)',(story['story_id'],genre))
    result=publish(output,ledger,execute=upload)
    return {'genre':genre,'recommendation':report,'publish':result}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--state',type=Path,default=Path('out/state'));p.add_argument('--out',type=Path,required=True)
    for flag in ('gemini','flux','upload','refresh'):p.add_argument('--'+flag,action='store_true')
    a=p.parse_args();print(json.dumps(run(a.state,a.out,a.gemini,a.flux,a.upload,a.refresh),ensure_ascii=False,indent=2))
