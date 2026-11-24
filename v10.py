"""V10: original short-form AI video studio. Requires installed v9.py and FFmpeg.
No automatic publication, third-party clip acquisition, paid fallback or resubmission.
"""
import argparse, hashlib, json, math, os, random, re, statistics, sys, tempfile, time
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.request import Request, build_opener
from urllib.parse import urlsplit, urlencode
from urllib.error import HTTPError, URLError
from PIL import Image, ImageChops, ImageStat, ImageDraw
import v9

VERSION=10
FAL='fal-ai/kling-video/v2.5-turbo/pro/text-to-video'
AGNES='agnes-video-2.5-flash'
CAST='Pip, a tiny ginger tabby kitten with a cobalt blue bandana, and Miso, a tiny silver tabby kitten with a mustard yellow bandana'
# Each episode has a distinct physical event, payoff, and setting, not just a new background.
CONCEPTS={
 'dance':[
 ('lantern','Lantern shop shuffle','a miniature lantern workshop with amber lights','both kittens already mid-step, a paper lantern gently swings overhead','two quick side steps and alternating paw taps','one kitten nearly loses balance then both recover with a tiny synchronized bow','both return to the opening pose beneath the lantern'),
 ('laundry','The laundry day duet','a tiny colorful laundromat with spinning drums','two kittens hop together beside a basket of socks','alternating paw claps, a little heel turn, expressive tails','a sock lands on one kitten’s head and the other reacts with a playful hop','they resume the opening hop'),
 ('vinyl','The record shop dance-off','a miniature jazz record shop with wood shelves and mint walls','both kittens already in a playful dance stance','one takes two steps and the other answers with two different steps','they finish with one shared paw tap and a grin','both face front in their opening stance')],
 'comedy':[
 ('pancake','The pancake problem','a tiny blue breakfast kitchen','Pip is catching a pancake already in the air','the pancake lands on Miso’s head; Miso freezes and looks at Pip','Miso slides it onto a plate, proud of the accident','Pip starts another flip as the clip ends'),
 ('parcel','The very tiny delivery','a miniature neighborhood post office','Miso pushes a parcel twice his size toward Pip','Pip opens the box carefully; both peer inside','a tiny toy parcel is inside; they exchange astonished looks','Miso picks up the little parcel'),
 ('flower','One flower too many','a tiny florist with soft window light','Pip holds a giant sunflower that hides Miso','Miso gently peeks around the flower as Pip tries to put it in a vase','the flower fits, revealing Miso’s delighted face','Pip reaches for another flower')],
 'wonder':[
 ('moon','The pocket moon','a miniature observatory with a wooden desk','a glowing marble rolls toward the kittens','Pip catches it; Miso looks up as tiny light reflections dance on the wall','the marble unfolds into a small glowing crescent moon floating above their paws','the moon gently descends toward the opening position'),
 ('rain','A cloud in a teacup','a tiny tea room with a rainy window','a small fluffy cloud is hovering above an empty teacup','Miso reaches toward it and Pip watches a few glittering raindrops fall into the cup','the cloud changes into a tiny rainbow as they look up','the cloud reforms above the cup'),
 ('garden','The midnight seed','a tiny greenhouse under blue evening light','a luminous seed sits in a pot before the kittens','a vine grows slowly and curls into a spiral while both watch','one glowing flower opens and softly lights their faces','the camera stays as they look toward a second seed')],
 'asmr':[
 ('crystal','Crystal peach reveal','a dark lilac studio with a clean stone table','a translucent peach with a visible seam sits under soft light','a smooth glass spatula gently separates the two halves','tiny luminous pearls roll out in a neat line, reflections move naturally','the two halves rest together in a composition resembling the opening'),
 ('ribbon','A ribbon made of light','a pale blue macro studio','a translucent ribbon is already curling above a glass bowl','the ribbon folds into a slow spiral with realistic reflections','the spiral blooms into a small transparent rosette','the camera returns attention to a fresh ribbon end'),
 ('geode','The miniature candy geode','a black velvet macro tabletop','a round pastel sugar shell has a thin visible crack','the shell gently opens along the crack, revealing shimmering crystals','small pearls tumble into the foreground','the shell halves settle into a balanced composition')],
}

def write(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True); path.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def extend_catalog(path):
    if not path.is_file(): return
    data=json.loads(path.read_text())
    if not isinstance(data,dict): raise ValueError('Concept catalog must be an object')
    used={x[0] for rows in CONCEPTS.values() for x in rows}
    for genre,rows in data.items():
        if genre not in CONCEPTS or not isinstance(rows,list): raise ValueError('Invalid catalog genre')
        for row in rows:
            if not isinstance(row,list) or len(row)!=7 or not all(isinstance(x,str) and 0<len(x)<=350 and x.isprintable() for x in row): raise ValueError('Each concept needs seven text fields')
            if not re.fullmatch('[a-z0-9_-]{1,60}',row[0]) or row[0] in used: raise ValueError('Duplicate or invalid concept ID')
            used.add(row[0]); CONCEPTS[genre].append(tuple(row))

def read_metrics(path):
    if not path.is_file(): return []
    data=json.loads(path.read_text())
    if not isinstance(data,list): raise ValueError('metrics file must contain a list')
    return data

def select(genre,seed,metrics):
    rng=random.Random(seed); groups={g:[] for g in CONCEPTS}; used=set()
    for r in metrics:
        if not isinstance(r,dict): continue
        if isinstance(r.get('concept_id'),str): used.add(r['concept_id'])
        g=r.get('genre'); vals=[r.get(k) for k in ('engaged_views','stayed_to_watch','average_percentage_viewed')]
        if g not in groups or not all(isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in vals): continue
        n,stay,ret=vals
        if n>=100 and 0<=stay<=100 and 0<=ret<=300:
            groups[g].append(.55*stay+.45*min(ret,150)/1.5)
    scores={g:round(statistics.mean(a),2) for g,a in groups.items() if len(a)>=5}
    if genre=='auto':
        available=[g for g,rows in CONCEPTS.items() if any(x[0] not in used for x in rows)]
        if not available: raise ValueError('All concepts logged; extend v10-concepts.json')
        eligible={g:s for g,s in scores.items() if g in available}
        genre=max(eligible,key=eligible.get) if len(eligible)>=2 and rng.random()>=.30 else rng.choice(available)
    options=[x for x in CONCEPTS[genre] if x[0] not in used]
    if not options: raise ValueError('All concepts in selected genre already logged; add new original concepts rather than repeat')
    c=rng.choice(options); return genre,c,scores

def plan(genre,seed,metrics,seconds):
    genre,c,scores=select(genre,seed,metrics); cid,title,setting,hook,action,payoff,end=c
    style=('Photorealistic fluffy fur, full bodies and all paws visible, expressive faces, natural articulated joints, realistic contact with the floor, stable character markings.' if genre!='asmr' else 'Photorealistic macro product photography, smooth physically coherent motion, clean reflections and tactile material detail; no animals or faces.')
    subject=CAST if genre!='asmr' else 'one original impossible-material object and simple tools'
    prompt=(f'Original continuous vertical 9:16 short, {seconds} seconds. {subject} in {setting}. '
      f'Frame the subjects centrally with generous top/bottom space, unobstructed action. {style} '
      f'0–1 second: {hook}. Next: {action}. By the last third: {payoff}. Final beat: {end}. '
      'Start with movement, no fade or introduction. A stable medium-wide camera (macro close-up for object video), coherent lighting, no abrupt cuts. '
      'Keep anatomy and scale consistent. Smooth continuous motion; finish near the first framing if natural. '
      'No captions, branding, watermarks, existing characters, copied choreography, or claims of real events.')
    return dict(version=VERSION,genre=genre,concept_id=cid,title=title,description=f'An original AI-generated fictional short: {title}.',seed=seed,seconds=seconds,prompt=prompt,hook=hook,action=action,payoff=payoff,ending=end,own_channel_scores=scores,hashtags=['#Shorts','#OriginalAnimation']+(['#ASMR'] if genre=='asmr' else ['#AICats']),synthetic_visuals=True)

# External calls: only a fixed provider and a single explicit submission. Never log API keys or signed media URLs.
def json_http(url,key,host,payload=None,scheme='Key'):
    u=urlsplit(url)
    if u.scheme!='https' or u.hostname!=host or u.username or u.password or u.port not in (None,443): raise ValueError('Unexpected API host')
    headers={'Authorization':scheme+' '+key,'Content-Type':'application/json'}
    if host=='queue.fal.run' and payload is not None: headers['X-Fal-No-Retry']='1'
    req=Request(url,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    try:
        with build_opener(v9.NoRedirect()).open(req,timeout=45) as r: raw=r.read(2_000_001)
    except HTTPError as e: raise RuntimeError(f'{host}: HTTP {e.code}; no resubmission') from None
    except (URLError,OSError): raise RuntimeError(f'{host}: connection failed; check provider before resubmitting') from None
    if len(raw)>2_000_000: raise RuntimeError('API JSON too large')
    return json.loads(raw)

def paid_quote(key,seconds,ceiling):
    cap=Decimal(str(ceiling))
    if not cap.is_finite() or not Decimal('0')<cap<=Decimal('3'): raise ValueError('Paid cap must be >0 and <=3 USD')
    data=json_http('https://api.fal.ai/v1/models/pricing?'+urlencode({'endpoint_id':FAL}),key,'api.fal.ai')
    rows=[x for x in data['prices'] if x.get('endpoint_id')==FAL]
    if len(rows)!=1 or rows[0].get('unit') not in ('second','seconds') or rows[0].get('currency')!='USD': raise RuntimeError('Unrecognized pricing; stopped before generation')
    rate=Decimal(str(rows[0]['unit_price'])); quote=rate*seconds
    if not rate.is_finite() or rate<=0 or quote>cap: raise RuntimeError('Current price exceeds approved cap or is invalid')
    return str(quote)

def valid_id(x):
    if not isinstance(x,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',x): raise RuntimeError('Invalid provider job ID; check provider console')
    return x

def fal_job(p,key,receipt,cap):
    quote=paid_quote(key,p['seconds'],cap)
    write(receipt,dict(provider='fal',state='submission_pending',estimated_usd=quote,approved_max_usd=cap))
    result=json_http('https://queue.fal.run/'+FAL,key,'queue.fal.run',{'prompt':p['prompt'],'duration':str(p['seconds']),'aspect_ratio':'9:16','negative_prompt':'extra limbs, distorted anatomy, jitter, text, blur, static image','enable_safety_checker':True})
    job=valid_id(result['request_id']); write(receipt,dict(provider='fal',state='accepted',job_id=job,estimated_usd=quote,approved_max_usd=cap))
    status_url=result['status_url']; response_url=result['response_url']
    deadline=time.monotonic()+600
    while time.monotonic()<deadline:
        status=json_http(status_url,key,'queue.fal.run').get('status')
        if status=='COMPLETED':
            data=json_http(response_url,key,'queue.fal.run'); return data['video']['url'],job,quote
        if status not in ('IN_QUEUE','IN_PROGRESS'): raise RuntimeError('Unexpected fal status; check provider console')
        time.sleep(12)
    raise RuntimeError('fal timed out; check provider console, do not resubmit blindly')

def agnes_job(p,key,receipt):
    write(receipt,dict(provider='agnes',state='submission_pending',estimated_usd='0 if promotion remains active'))
    result=v9.agnes_json(key,'/v1/videos',{'model':AGNES,'prompt':p['prompt'],'mode':'text','seconds':str(p['seconds']),'size':'720P','aspect_ratio':'9:16','n':1,'seed':p['seed']%(2**31)})
    job=valid_id(result['video_id']); write(receipt,dict(provider='agnes',state='accepted',job_id=job,estimated_usd='0 if promotion remains active'))
    return v9.agnes_poll(key,job),job,'0 if promotion remains active'

def download(url,path):
    u=urlsplit(url); h=u.hostname or ''
    if u.scheme!='https' or u.username or u.password or u.port not in (None,443) or not(h=='storage.googleapis.com' or h=='fal.media' or any(h.endswith(s) for s in ('.fal.media','.fal.ai','.googleapis.com','.googleusercontent.com','.agnes-ai.com','.amazonaws.com','.cloudfront.net'))): raise RuntimeError('Media host not allowlisted; download via provider console')
    try:
        with build_opener(v9.NoRedirect()).open(Request(url),timeout=90) as r,path.open('wb') as f:
            n=0
            while True:
                chunk=r.read(1024*1024)
                if not chunk: break
                n+=len(chunk)
                if n>100*1024*1024: raise RuntimeError('Media exceeds 100 MB')
                f.write(chunk)
    except (HTTPError,URLError,OSError): raise RuntimeError('Media download failed; use saved job ID') from None

def gate(provider,confirmed,cap):
    if provider=='agnes':
        if not confirmed or not os.getenv('AGNES_API_KEY'): raise ValueError('Agnes requires key and current free-price confirmation')
    elif provider=='kling':
        if not confirmed or not os.getenv('FAL_KEY') or Decimal(str(cap))<=0: raise ValueError('Kling requires key, explicit paid approval, and USD cap')

def motion_review(movie,seconds,out):
    # sampled luminance differences: not semantic understanding or proof of natural movement
    frames=[]
    for i in range(9):
        t=min(seconds-.10,i*(seconds-.1)/8)
        raw=v9.run(['ffmpeg','-v','error','-ss',str(t),'-i',movie,'-frames:v','1','-vf','scale=108:192','-f','rawvideo','-pix_fmt','rgb24','-'],30)
        frames.append(Image.frombytes('RGB',(108,192),raw))
    diffs=[ImageStat.Stat(ImageChops.difference(a,b)).mean for a,b in zip(frames,frames[1:])]
    scores=[round(sum(d)/3,2) for d in diffs]; seam=round(sum(ImageStat.Stat(ImageChops.difference(frames[0],frames[-1])).mean)/3,2)
    sheet=Image.new('RGB',(324,3*212),'#181818'); draw=ImageDraw.Draw(sheet)
    for i,f in enumerate(frames):
        x=i%3*108; y=i//3*212; sheet.paste(f,(x,y)); draw.text((x+4,y+193),f'{i*(seconds-.1)/8:.1f}s',fill='white')
    sheet.save(out/'review.jpg',quality=90)
    if statistics.median(scores)<1.0: raise RuntimeError('Motion check failed: nearly static clip; no automatic retry')
    return {'sampled_frame_difference':scores,'median_motion':statistics.median(scores),'first_last_difference':seam,'loop_note':'lower difference suggests a closer visual seam, not a guaranteed seamless loop','human_review_required':True}

def finish(source,out,p,provider):
    info=v9.probe(source); src=next(s for s in info['streams'] if s['codec_type']=='video'); seconds=v9.duration(source)
    if not 8<=seconds<=13: raise ValueError('Source must be 8–13 seconds')
    if provider in ('agnes','kling') and abs(seconds-p['seconds'])>1: raise ValueError('Unexpected provider duration')
    if src['width']/src['height']>.85: raise ValueError('Source is not vertical; refusing aggressive crop')
    # Keep native timing, do not fabricate motion. Original beat or licensed audio added manually later.
    with tempfile.TemporaryDirectory(prefix='v10-finish-') as temp:
        music=Path(temp)/'music.wav'; v9.beat(music,seconds,p['seed']); movie=Path(temp)/'short.mp4'
        v9.ff('-i',source,'-i',music,'-map','0:v:0','-map','1:a:0','-vf','scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p','-t',seconds,'-c:v','libx264','-preset','veryfast','-crf','19','-threads:v','2','-c:a','aac','-ar','48000','-ac','2','-b:a','160k','-movflags','+faststart',movie)
        v9.verify(movie,seconds); qa=motion_review(movie,seconds,out)
        import shutil; shutil.copyfile(movie,out/'short.mp4')
    return dict(duration_seconds=seconds,source_resolution=[src['width'],src['height']],output_resolution=[1080,1920],motion_qa=qa,sha256=hashlib.sha256((out/'short.mp4').read_bytes()).hexdigest())

def main():
    a=argparse.ArgumentParser(); a.add_argument('--provider',choices=['plan','agnes','kling','import'],default='plan'); a.add_argument('--genre',choices=['auto',*CONCEPTS],default='dance'); a.add_argument('--out',type=Path,default=Path('out/v10')); a.add_argument('--seed',type=int); a.add_argument('--metrics',type=Path,default=Path('v10-metrics.json')); a.add_argument('--confirmed',action='store_true'); a.add_argument('--max-usd',default='0'); a.add_argument('--source',type=Path,default=Path('v10-input.mp4')); args=a.parse_args()
    if args.out.exists(): raise ValueError('Output directory already exists')
    seed=args.seed if args.seed is not None else random.SystemRandom().randrange(2**32)
    extend_catalog(Path('v10-concepts.json'))
    p=plan(args.genre,seed,read_metrics(args.metrics),10 if args.provider=='kling' else 12); p['provider']=args.provider
    args.out.mkdir(parents=True); write(args.out/'plan.json',p)
    if args.provider=='plan': print('Plan only: no video generated, no APIs called'); return
    gate(args.provider,args.confirmed,args.max_usd); receipt=args.out/'job.json'; job=None; quote='0 (local processing only)'
    with tempfile.TemporaryDirectory(prefix='v10-source-') as tmp:
        source=Path(tmp)/'source.mp4'
        if args.provider=='agnes': url,job,quote=agnes_job(p,os.environ['AGNES_API_KEY'],receipt); download(url,source)
        elif args.provider=='kling': url,job,quote=fal_job(p,os.environ['FAL_KEY'],receipt,args.max_usd); download(url,source)
        else:
            if not args.confirmed: raise ValueError('Confirm you own or have rights to the input clip')
            source=args.source
        qa=finish(source,args.out,p,args.provider)
    manifest=dict(p,**qa,job_id=job,estimated_usd=quote,video_jobs_submitted=0 if args.provider=='import' else 1,model=AGNES if args.provider=='agnes' else FAL if args.provider=='kling' else None,motion='provider-generated video' if args.provider!='import' else 'creator-supplied clip; source not independently verified',audio_source='Original synthesized beat; no claim of exact choreography sync',publication='manual review required',containsSyntheticMedia=True,disclosure='Enable AI disclosure where required; verify audience setting and rights before uploading.')
    if args.provider=='import':
        manifest.update(title='Creator-supplied original clip',description='Creator-supplied clip with original synthesized beat. Review provenance and metadata before publication.',concept_id=None,genre='import',containsSyntheticMedia=None)
    write(args.out/'manifest.json',manifest)
    if job: write(receipt,dict(provider=args.provider,state='draft_ready',job_id=job,estimated_usd=quote))
    print('V10 draft ready:',p['title'])

def self_test():
    import unittest
    from unittest.mock import patch
    class T(unittest.TestCase):
        def test_plan(self):
            for g in CONCEPTS:
                p=plan(g,42,[],12); self.assertEqual(p['genre'],g); self.assertIn('0–1 second',p['prompt'])
        def test_no_repeat(self):
            with self.assertRaises(ValueError): plan('dance',1,[{'concept_id':x[0]} for x in CONCEPTS['dance']],12)
        def test_feedback(self):
            m=[dict(genre=g,engaged_views=1000,stayed_to_watch=s,average_percentage_viewed=s) for g,s in [('dance',90),('comedy',30)] for _ in range(5)]; self.assertEqual(select('auto',42,m)[0],'dance')
        def test_free_gate(self):
            with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError): gate('agnes',True,'0')
        def test_paid_gate(self):
            with patch.dict(os.environ,{'FAL_KEY':'mock'},clear=True), self.assertRaises(ValueError): gate('kling',False,'1')
        def test_paid_quote(self):
            with patch(__name__+'.json_http',return_value={'prices':[dict(endpoint_id=FAL,unit='second',currency='USD',unit_price=.07)]}):
                self.assertEqual(paid_quote('mock',10,'1'),'0.70')
                with self.assertRaises(RuntimeError): paid_quote('mock',10,'.50')
        def test_no_external_on_bad_host(self):
            with self.assertRaises(ValueError): json_http('https://example.com','mock','queue.fal.run')
        def test_agens_payload(self):
            with tempfile.TemporaryDirectory() as tmp, patch.object(v9,'agnes_json',return_value={'video_id':'abc'}) as post, patch.object(v9,'agnes_poll',return_value='https://storage.googleapis.com/x'):
                self.assertEqual(agnes_job(plan('dance',1,[],12),'mock',Path(tmp)/'job.json')[1],'abc'); self.assertEqual(post.call_args.args[2]['n'],1)
        def test_fal_payload(self):
            with tempfile.TemporaryDirectory() as tmp, patch(__name__+'.paid_quote',return_value='.70'), patch(__name__+'.json_http',side_effect=[dict(request_id='abc',status_url='https://queue.fal.run/status',response_url='https://queue.fal.run/result'),{'status':'COMPLETED'},{'video':{'url':'https://fal.media/a'}}]) as api:
                self.assertEqual(fal_job(plan('dance',1,[],10),'mock',Path(tmp)/'job.json','1')[1],'abc'); self.assertEqual(api.call_count,3)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(T)); raise SystemExit(0 if result.wasSuccessful() else 1)

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']: self_test()
    try: main()
    except (ValueError,RuntimeError,OSError,KeyError,TypeError,StopIteration,ArithmeticError) as e: raise SystemExit('V10 stopped: '+str(e)) from None
