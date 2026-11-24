"""Private-only YouTube upload with a persistent fail-closed ledger."""
import argparse, hashlib, json, os, sqlite3
from pathlib import Path

def publish(bundle, ledger, execute=False, service=None):
    bundle=Path(bundle); movie=bundle/'short.mp4'
    import studio
    studio.verify_video(bundle.absolute(),movie.absolute())
    meta=json.loads((bundle/'manifest.json').read_text())
    digest=hashlib.sha256(movie.read_bytes()).hexdigest()
    key=meta.get('story',{}).get('story_id',digest)
    body={'snippet':{'title':meta['title'][:100], 'description':meta['description']+'\n'+' '.join(meta['hashtags']), 'categoryId':'24'}, 'status':{'privacyStatus':'private','selfDeclaredMadeForKids':False,'containsSyntheticMedia':True}}
    if not execute: return {'mode':'dry-run','body':body,'key':key}
    if os.getenv('YOUTUBE_UPLOAD_ENABLED')!='true': raise RuntimeError('Upload disabled')
    if service is None:
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
        info=json.loads(os.environ['YOUTUBE_OAUTH_JSON'])
        service=build('youtube','v3',credentials=Credentials.from_authorized_user_info(info),cache_discovery=False)
    from googleapiclient.http import MediaFileUpload
    db=sqlite3.connect(ledger)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS uploads (key TEXT PRIMARY KEY, state TEXT, video_id TEXT)')
        with db: db.execute('INSERT INTO uploads VALUES (?, ?, NULL)',(key,'pending'))
        request=service.videos().insert(part='snippet,status',body=body,media_body=MediaFileUpload(str(movie),mimetype='video/mp4',resumable=True))
        result=None
        while result is None: _,result=request.next_chunk(num_retries=0)
        video_id=result['id']
        with db: db.execute('UPDATE uploads SET video_id=? WHERE key=?',(video_id,key))
        status=service.videos().list(part='status',id=video_id).execute()['items'][0]['status']
        if status.get('privacyStatus')!='private': raise RuntimeError('Unexpected privacy status; inspect YouTube Studio immediately')
        with db: db.execute('UPDATE uploads SET state=? WHERE key=?',('verified',key))
        return {'mode':'uploaded','video_id':video_id,'privacy':'private'}
    finally: db.close()

if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('bundle',type=Path); p.add_argument('--ledger',default='uploads.sqlite3'); p.add_argument('--execute',action='store_true'); a=p.parse_args()
    print(json.dumps(publish(a.bundle,a.ledger,a.execute),ensure_ascii=False,indent=2))
