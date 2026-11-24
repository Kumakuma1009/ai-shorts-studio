"""V9: original Shorts drafts; no publishing, retries, or paid-provider calls."""
import argparse, array, base64, hashlib, io, json, math, os, random, re, subprocess, tempfile, time, wave, sys
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler
from urllib.parse import urlencode, urlsplit
from urllib.error import HTTPError, URLError
from PIL import Image, ImageDraw, ImageOps, ImageChops

W,H,FPS=1080,1920,30
FLUX='@cf/black-forest-labs/flux-1-schnell'
LLM='@cf/meta/llama-3.1-8b-instruct'
TTS='@cf/deepgram/aura-1'
GENRES=('dance','comedy','mystery','asmr')
MAX_CALLS=13
CAST='a tiny fluffy orange tabby kitten with a teal neckerchief and a tiny fluffy cream kitten with a lavender neckerchief'
SETTINGS=['a miniature moonlit bakery','a tiny seaside ramen bar','a miniature flower shop','a pastel record store','a tiny train station cafe','a tiny cloud-shaped pastry shop']
# Original story concepts, used only for local preview; online stories are newly planned.
STORY={
 'comedy':('The tiny chef','The first pancake flew.','Two kittens open a miniature pancake stall.', ['The tiny chef had one rule.','Never flip the giant pancake.','His friend flipped it anyway.','It landed on the ceiling.','The customers started cheering.','Ceiling pancakes sold out first.']),
 'mystery':('The midnight ticket','The ticket was from tomorrow.','A tiny station hides an impossible secret.', ['A kitten found a strange ticket.','The station had no trains.','A light appeared at midnight.','The ticket showed tomorrow’s date.','The train carried a tiny moon.','The moon had been waiting for him.']),
 'asmr':('Impossible candy workshop','What if candy were made of light?','Six original impossible candy textures.', ['A crystal strawberry catches light.','Tiny sugar stars spill out.','A ribbon of glass curls slowly.','A glowing pearl rolls downhill.','A violet candy shell cracks open.','A rainbow rests in the last piece.'])}

def run(cmd, timeout=240):
    p=subprocess.run([str(x) for x in cmd],capture_output=True,timeout=timeout)
    if p.returncode: raise RuntimeError(f'{cmd[0]} failed: '+p.stderr.decode(errors='replace')[-1400:])
    return p.stdout

def ff(*args): return run(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-y','-threads','2','-filter_complex_threads','2','-filter_threads','2',*args])
def probe(path): return json.loads(run(['ffprobe','-v','error','-show_format','-show_streams','-of','json',path],30))
def duration(path): return float(probe(path)['format']['duration'])

def validate_plan(data):
    if not isinstance(data,dict): raise ValueError('Planner must return an object')
    def text(v,n):
        if not isinstance(v,str) or not 1<=len(v)<=n or not v.isprintable(): raise ValueError('Invalid planner text')
        # ASCII keeps captions reliably renderable with installed fonts.
        v=v.replace('’',"'").replace('“','"').replace('”','"').replace('—','-')
        if not v.isascii(): raise ValueError('Planner must use English ASCII')
        return v
    scenes=data.get('scenes')
    if not isinstance(scenes,list) or len(scenes)!=6: raise ValueError('Need exactly six scenes')
    out={'title':text(data.get('title'),80),'description':text(data.get('description'),220),'scenes':[]}
    for s in scenes:
        if not isinstance(s,dict): raise ValueError('Invalid scene')
        caption=text(s.get('caption'),75)
        if not 3<=len(caption.split())<=13: raise ValueError('Narration must be 3–13 words')
        out['scenes'].append({'caption':caption,'visual':text(s.get('visual'),420)})
    if len({s['visual'].lower() for s in out['scenes']})!=6 or len({s['caption'].lower() for s in out['scenes']})!=6: raise ValueError('Duplicate scene')
    return out

class Cloud:
    def __init__(self):
        self.calls=0; self.models=[]
        self.account=os.getenv('CF_ACCOUNT_ID',''); self.token=os.getenv('CF_API_TOKEN','')
        if os.getenv('CF_WORKERS_FREE_CONFIRMED')!='1' or not re.fullmatch('[0-9a-fA-F]{32}',self.account) or not self.token:
            raise ValueError('Set three Cloudflare secrets; verify Workers Free and no payment method first')
    def request(self,model,payload):
        if self.calls>=MAX_CALLS: raise RuntimeError('V9 per-run request limit reached')
        self.calls+=1; self.models.append(model)
        req=Request(f'https://api.cloudflare.com/client/v4/accounts/{self.account}/ai/run/{model}',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+self.token,'Content-Type':'application/json'})
        try:
            with urlopen(req,timeout=70) as r:
                content=r.headers.get('Content-Type',''); raw=r.read(16*1024*1024+1)
        except HTTPError as e: raise RuntimeError(f'Workers AI HTTP {e.code}; stopped, no retry') from None
        except (URLError,OSError): raise RuntimeError('Workers AI connection failed; stopped, no retry') from None
        if len(raw)>16*1024*1024: raise RuntimeError('AI response exceeds limit')
        if 'json' in content.lower() or raw[:1]==b'{':
            obj=json.loads(raw)
            if obj.get('success') is not True: raise RuntimeError('Workers AI returned unsuccessful response')
            return obj['result']
        return raw
    def image(self,prompt):
        obj=self.request(FLUX,{'prompt':prompt,'steps':4})
        raw=base64.b64decode(obj['image'],validate=True) if isinstance(obj,dict) else obj
        with Image.open(io.BytesIO(raw)) as im:
            if im.format not in ('JPEG','PNG') or im.width*im.height>16_000_000: raise ValueError('Invalid image')
            return im.convert('RGB')
    def plan(self,genre,seed,signal):
        instruction=('You are an original short-film writer. Output JSON only with keys title, description, scenes. '
            'scenes is exactly six objects with caption (3-13 English ASCII words, spoken narration) and visual (distinct detailed shot prompt, max 420 chars). '
            'First scene must immediately present an intriguing event, then cause and effect, a surprising payoff. '
            'Keep character identity consistent; no trademarks, existing characters, violence, false rescue, or copied plot. '
            'ASCII English only. No markdown. ASMR should be impossible-material visual experiments, not claims of real footage.')
        result=self.request(LLM,{'messages':[{'role':'system','content':instruction},{'role':'user','content':f'Genre {genre}; original concept seed {seed}; cast for animal stories: {CAST}. Aggregate audience signal: {signal}.'}],'max_tokens':1500,'temperature':0.8,'response_format':{'type':'json_object'}})
        text=result['response']
        return validate_plan(json.loads(text) if isinstance(text,str) else text)
    def voice(self,text,path):
        raw=self.request(TTS,{'text':text,'speaker':'luna','encoding':'mp3'})
        if not isinstance(raw,bytes): raise RuntimeError('Unexpected voice response')
        path.write_bytes(raw)
        if not 0.2<=duration(path)<=12: raise RuntimeError('Unexpected narration length')

# Public-data research and own-channel feedback are separate; no scraping or copying.
def public_signal(key):
    def api(route,params):
        req=Request('https://www.googleapis.com/youtube/v3/'+route+'?'+urlencode(dict(params,key=key)))
        try:
            with urlopen(req,timeout=20) as r: return json.loads(r.read(2_000_000))
        except (HTTPError,URLError,OSError): raise RuntimeError('YouTube public-data request failed') from None
    data=api('videos',{'part':'snippet,statistics,contentDetails','chart':'mostPopular','regionCode':'US','maxResults':50})
    groups={g:0 for g in GENRES}; words={'dance':('dance','dancing'),'comedy':('funny','comedy','cat','kitten'),'mystery':('mystery','strange'),'asmr':('asmr','satisfying')}
    eligible=0
    for item in data.get('items',[]):
        match=re.fullmatch(r'PT(?:(\d+)M)?(?:(\d+)S)?',item['contentDetails']['duration'])
        if not match or not 1<=60*int(match[1] or 0)+int(match[2] or 0)<=60: continue
        eligible+=1; title=item['snippet']['title'].lower()
        for g,terms in words.items(): groups[g]+=int(any(re.search(r'\b'+t+r'\b',title) for t in terms))
    return {'source':'US mostPopular, duration <=60s; not verified Shorts or impressions','sample':eligible,'keyword_counts':groups}

def choose(seed,metrics=None):
    rng=random.Random(seed); groups={g:[] for g in GENRES}
    if metrics:
        for row in metrics:
            if not isinstance(row,dict): continue
            g=row.get('genre'); v=row.get('views'); r=row.get('average_view_percentage')
            if g in groups and isinstance(v,(float,int)) and isinstance(r,(float,int)) and math.isfinite(v) and math.isfinite(r) and v>=100 and 0<=r<=300: groups[g].append(r)
    scores={g:sum(a)/len(a) for g,a in groups.items() if len(a)>=5}
    if len(scores)>=2 and rng.random()>=.30: return max(scores,key=scores.get),scores
    return rng.choice(GENRES),scores

def fit(im): return ImageOps.fit(im,(720,1280),Image.Resampling.LANCZOS)
def local_bg(seed):
    rng=random.Random(seed); im=Image.new('RGB',(720,1280),'#ead4cd'); d=ImageDraw.Draw(im)
    for y in range(1280):
        t=y/1280; d.line((0,y,720,y),fill=(int(243-45*t),int(220-35*t),int(213+15*t)))
    d.rounded_rectangle((50,130,670,700),40,fill='#f6eadb',outline='#c19b90',width=8)
    for x in range(95,640,105):
        d.rounded_rectangle((x,250,x+70,620),12,fill=rng.choice(['#b7d6d1','#f3c0bd','#c9c6e9']))
    d.rectangle((0,880,720,1280),fill='#c3a8ad'); d.line((0,880,720,880),fill='#f8eddd',width=12)
    return im

def local_cat(color,scarf):
    im=Image.new('RGB',(400,550),'#00ff00'); d=ImageDraw.Draw(im)
    d.ellipse((85,190,315,480),fill=color); d.ellipse((65,70,335,300),fill=color)
    d.polygon([(78,125),(95,18),(167,92)],fill=color); d.polygon([(233,92),(305,18),(322,125)],fill=color)
    d.ellipse((117,160,157,210),fill='#27212d'); d.ellipse((243,160,283,210),fill='#27212d')
    d.ellipse((128,168,140,182),fill='white'); d.ellipse((254,168,266,182),fill='white')
    d.ellipse((180,216,220,237),fill='#b56c75'); d.rounded_rectangle((93,275,307,318),20,fill=scarf)
    d.ellipse((15,295,115,365),fill=color); d.ellipse((285,295,385,365),fill=color)
    d.ellipse((85,438,185,530),fill=color); d.ellipse((215,438,315,530),fill=color)
    return im

def key_sprite(im):
    im=im.convert('RGB'); im.thumbnail((500,700)); rgba=im.convert('RGBA'); pix=[]
    for r,g,b in (im.get_flattened_data() if hasattr(im,"get_flattened_data") else im.getdata()):
        excess=g-max(r,b)
        alpha=255-max(0,min(255,int((excess-20)*255/55))) if g>75 else 255
        pix.append((r,min(g,max(r,b)+25) if excess>20 else g,b,alpha))
    rgba.putdata(pix); alpha=rgba.getchannel('A'); box=alpha.point(lambda x:255 if x>100 else 0).getbbox()
    cleared=alpha.histogram()[0]/(im.width*im.height)
    if box is None or cleared<.12 or cleared>.95: raise ValueError('Chroma key failed: sprite needs plain green background')
    return rgba.crop(box)

def beat(path,seconds,seed,quiet=False):
    rate=24000; rng=random.Random(seed); samples=array.array('h'); bpm=120; notes=(130.81,164.81,196.,220.)
    for i in range(round(seconds*rate)):
        t=i/rate; phase=t%.5; note=notes[int(t/.5)%4]; kick=.17*math.sin(2*math.pi*(48*phase+4*(1-math.exp(-phase*35))))*math.exp(-phase*17)
        hat=(rng.random()*2-1)*.035*math.exp(-(t%.25)*65); melody=.055*math.sin(2*math.pi*note*t)*math.exp(-phase*4)
        val=(kick+hat+melody)*(.26 if quiet else 1)*min(1,t*10,(seconds-t)*10)
        samples.append(int(max(-1,min(1,val))*32767))
    with wave.open(str(path),'wb') as f: f.setparams((1,2,rate,0,'NONE','not compressed')); f.writeframes(samples.tobytes())

def dance(work,out,cloud,seed):
    rng=random.Random(seed); setting=rng.choice(SETTINGS)
    bg=fit(cloud.image(f'Photorealistic cinematic vertical 9:16 empty interior of {setting}, pastel decor, warm light, wide clear floor in lower half, no animals, people, text or logos.')) if cloud else local_bg(seed)
    bg.save(work/'bg.png')
    for i,(desc,col,scarf) in enumerate([('orange tabby kitten wearing teal neckerchief','#df9b63','#258e89'),('cream kitten wearing lavender neckerchief','#f5e3ca','#9c87c8')]):
        prompt=f'Photorealistic full-body isolated fluffy {desc}, standing on hind legs, both front paws held out, all four paws visible, centered with generous empty margins, pure flat bright chroma green #00FF00 backdrop and floor, no shadows, no other objects, no text, entire character visible.'
        sprite=key_sprite(cloud.image(prompt) if cloud else local_cat(col,scarf)); sprite.thumbnail((350,560)); sprite.save(work/f'cat{i}.png')
    seconds=18; beat(work/'beat.wav',seconds,seed)
    # Independent foreground motion; this is 2D compositing, not generative video.
    filt="[0:v]scale=1080:1920,setsar=1[bg];[1:v]format=rgba,scale=400:-1,rotate=0.13*sin(2*PI*t):ow=rotw(0.14):oh=roth(0.14):c=none[a];[2:v]format=rgba,scale=400:-1,rotate=-0.13*sin(2*PI*t+0.5):ow=rotw(0.14):oh=roth(0.14):c=none[b];[bg][a]overlay=x='100+35*sin(2*PI*t/3)':y='1480-overlay_h-60*abs(sin(2*PI*t))':eval=frame[v];[v][b]overlay=x='535+35*sin(2*PI*t/3+PI)':y='1480-overlay_h-60*abs(sin(2*PI*t+0.7))':eval=frame,format=yuv420p[out]"
    ff('-loop','1','-framerate',FPS,'-i',work/'bg.png','-loop','1','-framerate',FPS,'-i',work/'cat0.png','-loop','1','-framerate',FPS,'-i',work/'cat1.png','-i',work/'beat.wav','-filter_complex',filt,'-map','[out]','-map','3:a','-t',seconds,'-c:v','libx264','-preset','veryfast','-crf','21','-threads:v','2','-c:a','aac','-b:a','128k','-movflags','+faststart',out)
    return {'title':f'Two tiny dancers at {setting}','description':'An original animated kitten duo. AI-assisted visuals with original synthesized music.','duration_seconds':seconds,'motion':'2D cutout compositing (not AI video)','scene_count':1,'narration':False,'concept':setting}

def story(work,out,cloud,genre,seed,signal):
    if cloud: plan=cloud.plan(genre,seed,signal)
    else:
        title,_,desc,caps=STORY[genre]; plan=validate_plan({'title':title,'description':desc,'scenes':[{'caption':c,'visual':f'{genre} original scene {i}: {c}'} for i,c in enumerate(caps)]})
    files=[]; total=0
    for i,s in enumerate(plan['scenes']):
        prompt=f'Original cinematic vertical 9:16 illustration. {CAST if genre != "asmr" else "Impossible materials, satisfying macro photography"}. {s["visual"]}. Consistent pastel cinematic style, clear composition, no writing, logos or watermarks.'
        im=fit(cloud.image(prompt)) if cloud else local_bg(seed+i*29)
        if not cloud:
            cat=key_sprite(local_cat('#df9b63','#258e89')); cat.thumbnail((350,560)); im.paste(cat,(180,720),cat)
        im.save(work/f's{i}.png')
        voice=work/f'voice{i}.mp3'
        narrated=cloud is not None and genre!='asmr'
        if narrated: cloud.voice(s['caption'],voice)
        seconds=max(5,math.ceil(duration(voice)+.6)) if narrated else 5
        if seconds>7: raise RuntimeError('Narration too long for 30–42 second target; no automatic retry')
        total+=seconds; music=work/f'music{i}.wav'; beat(music,seconds,seed+i,quiet=narrated)
        cap=work/f'caption{i}.txt'; import textwrap
        cap.write_text('\n'.join(textwrap.wrap(s['caption'],25)),encoding='utf-8')
        # Paths in drawtext use only safe temp directory names. expansion=none prevents interpreting model text.
        path=work/f'part{i}.mp4'; frames=seconds*FPS
        z=f'1.02+0.13*on/{frames-1}' if i%2==0 else f'1.15-0.13*on/{frames-1}'
        vf=f"scale=1440:2560,zoompan=z='{z}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':d={frames}:s=1080x1920:fps=30,setsar=1,drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:textfile={cap}:expansion=none:fontsize=62:fontcolor=white:borderw=4:bordercolor=black:line_spacing=14:x=(w-tw)/2:y=h*0.68,format=yuv420p"
        args=['-i',work/f's{i}.png','-i',music]
        if narrated: args+=['-i',voice,'-filter_complex','[2:a]adelay=200:all=1,apad,volume=0.85[voice];[1:a][voice]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]','-map','0:v','-map','[a]']
        else: args+=['-map','0:v','-map','1:a']
        ff(*args,'-vf',vf,'-t',seconds,'-c:v','libx264','-preset','veryfast','-crf','21','-threads:v','2','-c:a','aac','-ar','48000','-ac','2','-b:a','128k',path); files.append(path)
    index=work/'concat.txt'; index.write_text(''.join(f"file '{p}'\n" for p in files)); ff('-f','concat','-safe','0','-i',index,'-c','copy','-movflags','+faststart',out)
    return {'title':plan['title'],'description':plan['description'],'duration_seconds':total,'motion':'cinematic still-image animation','scene_count':6,'narration':bool(cloud and genre!='asmr'),'plan':plan}

def imported(work,out,source):
    paths=sorted(source.glob('clip-*.mp4'))
    if not 1<=len(paths)<=6: raise ValueError('Provide 1–6 original clip-*.mp4 in v9-input')
    total=0; files=[]
    for i,p in enumerate(paths):
        d=duration(p)
        if not 2<=d<=20 or total+d>45: raise ValueError('Each clip 2–20s; total <=45s')
        total+=d; part=work/f'import{i}.mp4'
        ff('-i',p,'-vf','scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,format=yuv420p','-an','-c:v','libx264','-preset','veryfast','-threads:v','2',part); files.append(part)
    if total<10: raise ValueError('Total duration must be at least 10 seconds')
    idx=work/'concat.txt'; idx.write_text(''.join(f"file '{p}'\n" for p in files)); beat(work/'music.wav',total,42)
    ff('-f','concat','-safe','0','-i',idx,'-i',work/'music.wav','-map','0:v','-map','1:a','-c:v','copy','-c:a','aac','-shortest','-movflags','+faststart',out)
    return {'title':'Original animated short','description':'Creator-supplied original clips with newly synthesized audio.','duration_seconds':total,'motion':'imported clips; provenance not verified','scene_count':len(paths),'narration':False}

AGNES_MODEL='agnes-video-2.5-flash'
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl): return None

def agnes_json(key,route,payload=None):
    req=Request('https://apihub.agnes-ai.com'+route,data=json.dumps(payload).encode() if payload is not None else None,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    try:
        with build_opener(NoRedirect()).open(req,timeout=45) as r: raw=r.read(2*1024*1024+1)
    except HTTPError as e: raise RuntimeError(f'Agnes HTTP {e.code}; no automatic resubmission') from None
    except (URLError,OSError): raise RuntimeError('Agnes connection failed; no automatic resubmission') from None
    if len(raw)>2*1024*1024: raise RuntimeError('Agnes response exceeds limit')
    return json.loads(raw)

def agnes_submit(key,prompt,seed):
    data=agnes_json(key,'/v1/videos',{'model':AGNES_MODEL,'prompt':prompt,'mode':'text','seconds':'12','size':'720P','aspect_ratio':'9:16','n':1,'seed':seed%(2**31)})
    video_id=data.get('video_id')
    if not isinstance(video_id,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,200}',video_id): raise RuntimeError('Agnes did not return a valid video_id; inspect provider console before retrying')
    return video_id

def agnes_poll(key,video_id):
    route='/agnesapi?'+urlencode({'video_id':video_id,'model_name':AGNES_MODEL})
    deadline=time.monotonic()+480
    while time.monotonic()<deadline:
        result=agnes_json(key,route); state=result.get('status')
        if state=='completed':
            metadata=result.get('metadata') or {}; url=result.get('url') or metadata.get('url')
            if not isinstance(url,str): raise RuntimeError('Agnes returned no download URL')
            return url
        if state in ('failed','cancelled','canceled','error'): raise RuntimeError('Agnes video generation failed; no automatic retry')
        if state not in ('queued','in_progress','processing','pending','running'): raise RuntimeError('Unexpected Agnes task status; inspect provider console')
        time.sleep(12)
    raise RuntimeError('Agnes polling timed out; inspect provider console before retrying')

def agnes_download(url,path):
    # Never send API credentials to a media host. Limit hosts and disallow redirects.
    parsed=urlsplit(url); host=parsed.hostname or ''
    allowed=host=='storage.googleapis.com' or any(host.endswith(s) for s in ('.googleapis.com','.googleusercontent.com','.agnes-ai.com','.amazonaws.com','.cloudfront.net'))
    if parsed.scheme!='https' or not allowed or parsed.username or parsed.password or parsed.port not in (None,443): raise RuntimeError('Unrecognized Agnes media host; download manually via provider console')
    try:
        with build_opener(NoRedirect()).open(Request(url),timeout=90) as r, path.open('wb') as f:
            count=0
            while True:
                chunk=r.read(1024*1024)
                if not chunk: break
                count+=len(chunk)
                if count>100*1024*1024: raise RuntimeError('Video download exceeds 100 MB')
                f.write(chunk)
    except (HTTPError,URLError,OSError): raise RuntimeError('Agnes video download failed') from None

def true_video(work,out,seed):
    key=os.getenv('AGNES_API_KEY','')
    if not key or os.getenv('AGNES_FREE_CONFIRMED')!='true': raise ValueError('Set AGNES_API_KEY and confirm free 720P Flash pricing for this run')
    rng=random.Random(seed); setting=rng.choice(SETTINGS)
    actions=['perform a synchronized side step, paw clap and joyful spin','dance a bouncy two-step, then swap positions and bow','tap their paws on the beat, do a little hop and finish in a mirrored pose','perform a playful shuffle, one briefly misses a beat, then both recover together']
    action=rng.choice(actions)
    prompt=f'Photorealistic charming cinematic vertical 9:16 continuous shot of {CAST} in {setting}. Both stand upright on hind legs and {action}. Their limbs and furry tails articulate naturally; expressive happy faces; show their entire bodies throughout. Soft warm pastel lighting, realistic fur, miniature set, smooth fixed medium-wide camera, clear movement immediately, stable anatomy, no extra limbs, no people, no trademarks, no text. Original scene.'
    video_id=agnes_submit(key,prompt,seed); print('Agnes task accepted; polling read-only status',flush=True)
    url=agnes_poll(key,video_id); source=work/'generated'; source.mkdir(); agnes_download(url,source/'clip-1.mp4')
    result=imported(work,out,source); result.update(title=f'Tiny kitten dance at {setting}',description='Original AI-generated moving kitten characters with independently synthesized music.',motion='AI-generated video, 720P source upscaled',video_model=AGNES_MODEL,video_jobs_submitted=1,video_source_prompt=prompt,concept=setting)
    return result

def verify(path,expected):
    data=probe(path); v=next(s for s in data['streams'] if s['codec_type']=='video'); a=next(s for s in data['streams'] if s['codec_type']=='audio')
    if (v['width'],v['height'],v['avg_frame_rate'],v['codec_name'],a['codec_name'])!=(W,H,'30/1','h264','aac') or abs(float(data['format']['duration'])-expected)>.35: raise RuntimeError('Video QA format/duration failed')
    p=subprocess.run(['ffmpeg','-hide_banner','-nostdin','-xerror','-threads','2','-i',str(path),'-vf','blackdetect=d=0.3:pix_th=0.08','-af','silencedetect=n=-50dB:d=1.5,volumedetect','-f','null','-'],capture_output=True,timeout=150)
    log=p.stderr.decode(errors='replace'); peak=re.search(r'max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB',log)
    if p.returncode or 'black_start:' in log or 'silence_start:' in log or not peak or not -45<=float(peak.group(1))<=0: raise RuntimeError('Video QA decode/black/silence/peak failed')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--mode',choices=(*GENRES,'auto','clips','ai-video'),default='dance'); p.add_argument('--out',type=Path,default=Path('out/v9')); p.add_argument('--seed',type=int); p.add_argument('--preview',action='store_true'); p.add_argument('--trend',action='store_true'); p.add_argument('--metrics',type=Path,default=Path('v9-metrics.json')); p.add_argument('--clips',type=Path,default=Path('v9-input')); a=p.parse_args()
    seed=a.seed if a.seed is not None else random.SystemRandom().randrange(2**32); out=a.out.resolve()
    if out.exists(): raise ValueError('Output already exists')
    metrics=json.loads(a.metrics.read_text()) if a.metrics.is_file() else []
    if not isinstance(metrics,list): raise ValueError('Metrics must be a list')
    chosen,scores=choose(seed,metrics); mode=chosen if a.mode=='auto' else a.mode
    if a.preview and mode=='ai-video': raise ValueError('AI video requires a live API; choose dance for offline preview')
    cloud=None if a.preview or mode in ('clips','ai-video') else Cloud(); signal=None
    if a.trend:
        if a.preview: raise ValueError('Preview cannot call external APIs')
        key=os.getenv('YOUTUBE_DATA_API_KEY');
        if not key: raise ValueError('Set YOUTUBE_DATA_API_KEY first')
        signal=public_signal(key)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='v9-',dir='/tmp') as tmp:
        work=Path(tmp); movie=work/'short.mp4'
        result=dance(work,movie,cloud,seed) if mode=='dance' else imported(work,movie,a.clips) if mode=='clips' else true_video(work,movie,seed) if mode=='ai-video' else story(work,movie,cloud,mode,seed,signal)
        verify(movie,result['duration_seconds']); bundle=work/'bundle'; bundle.mkdir(); movie.rename(bundle/'short.mp4')
        result.update(version=9,genre=mode,seed=seed,preview=a.preview,ai_calls=cloud.calls if cloud else 1 if mode=='ai-video' else 0,models=cloud.models if cloud else [AGNES_MODEL] if mode=='ai-video' else [],image_provider='cloudflare_workers_ai' if cloud else 'imported' if mode=='clips' else 'agnes_video' if mode=='ai-video' else 'local_preview',public_signal=signal,own_channel_scores=scores,hashtags=['#Shorts','#OriginalAnimation'],audio_source='Original synthesized music'+(' and Cloudflare Aura-1 narration' if result['narration'] else ''),synthetic_visuals=True,publication='manual review required',qa='1080x1920 H264 AAC 30fps; decoded; black/silence/peak scan',sha256=hashlib.sha256((bundle/'short.mp4').read_bytes()).hexdigest())
        (bundle/'manifest.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n'); import shutil; shutil.copytree(bundle,out)
    print(json.dumps({k:result[k] for k in ('title','genre','duration_seconds','ai_calls','motion','narration','qa')},ensure_ascii=False))
def self_test():
    import unittest
    from unittest.mock import patch
    class Tests(unittest.TestCase):
        def test_free_gate(self):
            with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError): Cloud()
        def test_budget(self):
            with patch.dict(os.environ,{'CF_ACCOUNT_ID':'a'*32,'CF_API_TOKEN':'mock','CF_WORKERS_FREE_CONFIRMED':'1'},clear=True):
                cloud=Cloud(); cloud.calls=MAX_CALLS
                with patch(__name__+'.urlopen') as api, self.assertRaises(RuntimeError): cloud.request(FLUX,{})
                api.assert_not_called()
        def test_plan(self):
            with self.assertRaises(ValueError): validate_plan({'title':'a','description':'b','scenes':[]})
        def test_feedback(self):
            rows=[{'genre':g,'views':1000,'average_view_percentage':r} for g,r in [('dance',110),('comedy',30)] for _ in range(5)]
            self.assertEqual(choose(42,rows)[0],'dance')
        def test_sprite(self):
            self.assertEqual(key_sprite(local_cat('#df9b63','#258e89')).mode,'RGBA')
        def test_agnes_payload(self):
            with patch(__name__+'.agnes_json',return_value={'video_id':'video_test'}) as api:
                self.assertEqual(agnes_submit('mock','original kittens',42),'video_test')
                self.assertEqual(api.call_args.args[2]['model'],AGNES_MODEL)
                self.assertEqual(api.call_args.args[2]['size'],'720P')
        def test_agnes_poll(self):
            with patch(__name__+'.agnes_json',return_value={'status':'completed','url':'https://storage.googleapis.com/test.mp4'}):
                self.assertEqual(agnes_poll('mock','video_test'),'https://storage.googleapis.com/test.mp4')
        def test_agnes_gate(self):
            with patch.dict(os.environ,{},clear=True), self.assertRaises(ValueError): true_video(Path('.'),Path('no.mp4'),42)
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Tests))
    raise SystemExit(0 if result.wasSuccessful() else 1)

if __name__=='__main__':
    if sys.argv[1:]==['--self-test']: self_test()
    try: main()
    except (ValueError,RuntimeError,OSError,KeyError,subprocess.TimeoutExpired) as e: raise SystemExit('V9 stopped: '+str(e)) from None
