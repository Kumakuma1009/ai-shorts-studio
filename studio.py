import argparse, base64, http.client, io, json, os, random, re, shutil, subprocess, tempfile
from dataclasses import dataclass
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps
from stories import plan
from dataclasses import replace
WIDTH, HEIGHT, FPS = 1080,1920,30
ART_WIDTH, ART_HEIGHT = 720,1280
TITLE='The Station Beyond Midnight'
FLUX_MODEL='@cf/black-forest-labs/flux-1-schnell'
FLUX_LICENSE='https://huggingface.co/black-forest-labs/FLUX.1-schnell'
MAX_RESPONSE_BYTES=8*1024*1024
ART_DIRECTION='Vertical 9:16 cinematic illustration for an original fictional short. An abandoned railway station on an alien salt flat beneath a cobalt moon, cold blue shadows, tiny amber lights, atmospheric depth, fine grain. No people, logos, lettering, captions, gore, or watermarks. '
PROMPTS=tuple(ART_DIRECTION+p for p in ('Wide establishing shot, low station at the horizon, moon overhead.','Track-level view beneath the station canopy, tracks vanish into fog.','Looking up from the platform at a giant unmarked glowing station clock.'))
@dataclass(frozen=True)
class Shot:
    art:int
    seconds:int
    caption:tuple[str,...]
    zoom_start:float
    zoom_end:float
    pan_start:float=.5
    pan_end:float=.5
SHOTS=(Shot(0,4,('This station opens','once a century.'),1.04,1.14),Shot(1,5,('Tonight, one train','arrived empty.'),1.10,1.28,.25,.72),Shot(2,5,('Then the clock','started counting back.'),1.25,1.09,.67,.38),Shot(0,4,('It was opening again.',),1.14,1.04))
DURATION=sum(s.seconds for s in SHOTS)
class FluxUnavailable(RuntimeError): pass

def draw_original_art(index):
    rng=random.Random(741+index)
    width,height=ART_WIDTH,ART_HEIGHT
    canvas=Image.new('RGB',(width,height)); draw=ImageDraw.Draw(canvas,'RGBA')
    horizon=(790,695,860)[index]; focus=(360,290,450)[index]
    for y in range(height):
        glow=max(0.,1-abs(y-horizon)/520)
        draw.line((0,y,width,y),fill=(int(7+24*glow),int(13+37*glow),int(30+66*glow),255))
    for _ in range(195):
        x=rng.randrange(width); y=rng.randrange(horizon); radius=rng.choice((1,1,1,2))
        draw.ellipse((x,y,x+radius,y+radius),fill=(181,218,245,rng.randrange(55,190)))
    mx,my,radius=((390,390,148),(495,285,101),(177,260,120))[index]
    for extra in range(65,0,-5):
        r=radius+extra; draw.ellipse((mx-r,my-r,mx+r,my+r),fill=(59,128,219,9))
    draw.ellipse((mx-radius,my-radius,mx+radius,my+radius),fill=(139,184,223,255))
    draw.ellipse((mx-radius+17,my-radius-3,mx+radius+12,my+radius-17),fill=(25,48,83,255))
    for layer,shade in enumerate(((30,53,82,255),(19,34,58,255))):
        ridge=[(x,horizon+layer*38-rng.randrange(10,112)) for x in range(-40,width+100,45)]
        draw.polygon(ridge+[(width,height),(0,height)],fill=shade)
    for _ in range(55):
        y=rng.randrange(horizon-24,height); x=rng.randrange(width)
        draw.line((x,y,x+rng.randrange(15,190),y),fill=(124,185,230,rng.randrange(8,43)),width=2)
    for x in (-285,115,610,1030):
        draw.line((focus,horizon,x,height),fill=(78,119,158,210),width=4 if x in (115,610) else 2)
    if index==0:
        draw.polygon([(124,806),(210,735),(489,735),(579,806)],fill=(10,19,34,255))
        draw.rectangle((156,806,545,884),fill=(15,25,40,255))
        for x in range(186,519,50): draw.rectangle((x,823,x+22,852),fill=(239,161,79,235))
    elif index==1:
        draw.polygon([(0,375),(500,605),(718,540),(718,410),(0,186)],fill=(10,19,35,248))
        for x,y,bottom,size in ((115,417,1090,25),(270,500,908,15),(390,555,810,9),(465,580,758,5)):
            draw.rectangle((x,y,x+size,bottom),fill=(9,18,34,255)); draw.ellipse((x-15,y+4,x+28,y+20),fill=(255,174,85,235))
    else:
        draw.rounded_rectangle((259,210,659,720),radius=34,fill=(12,22,39,238),outline=(78,115,150,255),width=4)
        draw.ellipse((292,285,626,619),fill=(19,32,55,255),outline=(244,173,91,255),width=5)
        draw.line((459,452,459,322),fill=(255,212,148,255),width=7)
        draw.line((459,452,362,519),fill=(255,212,148,255),width=8)
        draw.ellipse((450,443,468,461),fill=(255,222,161,255))
    return canvas

def flux_image(account,token,prompt):
    connection=http.client.HTTPSConnection('api.cloudflare.com',timeout=40)
    try:
        connection.request('POST',f'/client/v4/accounts/{account}/ai/run/{FLUX_MODEL}',body=json.dumps({'prompt':prompt,'steps':4}),headers={'Authorization':f'Bearer {token}','Content-Type':'application/json'})
        response=connection.getresponse()
        if response.status!=200: raise FluxUnavailable(f'Workers AI HTTP {response.status}')
        body=response.read(MAX_RESPONSE_BYTES+1)
        if len(body)>MAX_RESPONSE_BYTES: raise FluxUnavailable('Response too large')
    except (OSError,http.client.HTTPException): raise FluxUnavailable('Workers AI connection failed') from None
    finally: connection.close()
    try:
        data=json.loads(body)
        if data['success'] is not True: raise ValueError('API failure')
        encoded=base64.b64decode(data['result']['image'],validate=True)
        with Image.open(io.BytesIO(encoded)) as source:
            if source.format not in {'JPEG','PNG'} or source.width*source.height>16_000_000: raise ValueError('Unexpected image')
            return ImageOps.fit(source.convert('RGB'),(ART_WIDTH,ART_HEIGHT),method=Image.Resampling.LANCZOS)
    except (KeyError,ValueError,TypeError,OSError,Image.DecompressionBombError): raise FluxUnavailable('Invalid Workers AI image') from None

def make_art(folder,request_flux,story=None):
    images=[]; attempts=0; fallback=None
    if request_flux:
        if os.getenv('CF_WORKERS_FREE_CONFIRMED')!='1': raise ValueError('Confirm Workers Free first')
        account=os.getenv('CF_ACCOUNT_ID',''); token=os.getenv('CF_API_TOKEN','')
        if not re.fullmatch(r'[0-9a-fA-F]{32}',account) or not token: raise ValueError('Set account and token')
        try:
            for prompt in (story["prompts"] if story else PROMPTS):
                attempts+=1; images.append(flux_image(account,token,prompt))
        except FluxUnavailable as exc:
            fallback=str(exc); images.clear(); print(fallback+'; using local art')
    provider='cloudflare_workers_ai' if images else 'local_original'
    if not images:
        if story:
            from procedural_art import draw_world
            images=[draw_world(story,i) for i in range(3)]
        else: images=[draw_original_art(i) for i in range(len(PROMPTS))]
    for i,picture in enumerate(images): picture.save(folder/f'scene-{i}.png')
    return dict(image_provider=provider,model=FLUX_MODEL if provider=='cloudflare_workers_ai' else None,model_license=FLUX_LICENSE if provider=='cloudflare_workers_ai' else None,workers_ai_requests_attempted=attempts,fallback_reason=fallback,audio_source='Original synthesized tones. No third-party recordings.')

def ass_time(seconds):
    minutes,remainder=divmod(round(seconds*100),6000); hours,minutes=divmod(minutes,60); seconds,hundredths=divmod(remainder,100)
    return f'{hours}:{minutes:02}:{seconds:02}.{hundredths:02}'
def subtitles(shots=None):
    shots=SHOTS if shots is None else shots
    header='''[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2

[V4+ Styles]
Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding
Style: Caption,DejaVu Sans,53,&H00FFFFFF,&H00FFFFFF,&H00121725,&H80121725,-1,0,0,0,100,100,0,0,1,4,2,2,130,130,420,1

[Events]
Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text
'''
    cursor=0; rows=[]
    for shot in shots:
        if any(not re.fullmatch(r"[A-Za-z0-9 ,.?!'’-]{1,24}",line) for line in shot.caption): raise ValueError('Invalid caption')
        text=r'\N'.join(shot.caption)
        rows.append(f'Dialogue: 0,{ass_time(cursor+.12)},{ass_time(cursor+shot.seconds-.35)},Caption,,0,0,0,,'+r'{\fad(130,240)}'+text); cursor+=shot.seconds
    return header+'\n'.join(rows)+'\n'
def run_tool(args,folder,timeout):
    try: result=subprocess.run(args,cwd=folder,capture_output=True,text=True,timeout=timeout)
    except subprocess.TimeoutExpired: raise RuntimeError(f'{args[0]} timed out') from None
    if result.returncode: raise RuntimeError(f'{args[0]} failed\n{result.stderr[-2000:]}')
    return result.stdout if args[0]=='ffprobe' else result.stderr

def render(folder,output,shots=None):
    shots=SHOTS if shots is None else shots
    (folder/'captions.ass').write_text(subtitles(shots),encoding='utf-8')
    inputs=[]; filters=[]; streams=[]
    for index,shot in enumerate(shots):
        inputs.extend(['-i',f'scene-{shot.art}.png']); frames=shot.seconds*FPS; progress=f'on/{frames-1}'
        zoom=f'{shot.zoom_start}+({shot.zoom_end-shot.zoom_start})*{progress}'; pan=f'{shot.pan_start}+({shot.pan_end-shot.pan_start})*{progress}'; stream=f'[v{index}]'; streams.append(stream)
        filters.append(f"[{index}:v]scale=1440:2560:flags=lanczos,zoompan=z='{zoom}':x='(iw-iw/zoom)*({pan})':y='(ih-ih/zoom)/2':d={frames}:s={WIDTH}x{HEIGHT}:fps={FPS},setsar=1,format=yuv420p{stream}")
    filters.append(''.join(streams)+f'concat=n={len(shots)}:v=1:a=0,ass=filename=captions.ass[out]')
    tone='0.085*sin(2*PI*55*t)*(0.78+0.22*cos(2*PI*0.29*t))+0.032*sin(2*PI*82.41*t)+0.022*sin(2*PI*110*t)+0.040*sin(2*PI*247*t)*exp(-6*(t-4)*(t-4))+0.036*sin(2*PI*392*t)*exp(-9*(t-9)*(t-9))+0.035*sin(2*PI*185*t)*exp(-6*(t-14)*(t-14))'
    audio=f'aevalsrc={tone}:s=48000:d={DURATION},afade=t=in:st=0:d=0.55,afade=t=out:st={DURATION-.65}:d=0.65'
    run_tool(['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-y','-filter_complex_threads','2',*inputs,'-f','lavfi','-i',audio,'-filter_complex',';'.join(filters),'-map','[out]','-map',f'{len(shots)}:a:0','-c:v','libx264','-preset','veryfast','-crf','20','-threads:v','2','-pix_fmt','yuv420p','-c:a','aac','-b:a','160k','-ac','2','-t',str(DURATION),'-movflags','+faststart',str(output)],folder,300)

def verify_video(folder,output):
    probe=json.loads(run_tool(['ffprobe','-v','error','-show_format','-show_streams','-of','json',str(output)],folder,30))
    video=next((s for s in probe['streams'] if s['codec_type']=='video'),{}); audio=next((s for s in probe['streams'] if s['codec_type']=='audio'),{})
    if (video.get('width'),video.get('height'),video.get('avg_frame_rate'))!=(WIDTH,HEIGHT,'30/1') or video.get('codec_name')!='h264' or audio.get('codec_name')!='aac' or abs(float(probe['format']['duration'])-DURATION)>.12: raise RuntimeError('Invalid format')
    inspection=run_tool(['ffmpeg','-hide_banner','-nostdin','-xerror','-i',str(output),'-vf','blackdetect=d=0.15:pix_th=0.08','-af','silencedetect=n=-45dB:d=1,volumedetect','-f','null','-'],folder,120)
    peak=re.search(r'max_volume:\s*(-?\d+(?:\.\d+)?)\s*dB',inspection)
    if 'black_start:' in inspection or 'silence_start:' in inspection or not peak or not -35<=float(peak.group(1))<=-1: raise RuntimeError('Black, silence or volume issue')

def generate(destination,use_flux,story=None):
    shots=tuple(replace(s,caption=tuple(c)) for s,c in zip(SHOTS,story["captions"])) if story else SHOTS
    for tool in ('ffmpeg','ffprobe'):
        if shutil.which(tool) is None: raise RuntimeError(f'{tool} missing')
    destination=destination.absolute()
    if destination.exists(): raise ValueError('Choose a new output directory')
    destination.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.studio-',dir=destination.parent) as temp:
        workspace=Path(temp); bundle=workspace/'bundle'; bundle.mkdir(); manifest=make_art(workspace,use_flux,story); movie=bundle/'short.mp4'; render(workspace,movie,shots); verify_video(workspace,movie)
        manifest.update(title=story["title"] if story else TITLE,description='An original fictional micro-story. Synthetic visuals and sound.',hashtags=['#Shorts','#Fiction','#SciFi'],genre='存在しない世界',synthetic_visuals=True,duration_seconds=DURATION,qa='ffprobe format check and FFmpeg decode, black, silence, and peak scan')
        if story: manifest.update(story=story, planner=story.get('planner','offline_procedural'), genre=story.get('genre','存在しない世界'))
        (bundle/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8'); os.rename(bundle,destination)
def main():
    parser=argparse.ArgumentParser(description='AI Shorts Studio video generator'); parser.add_argument('--out',type=Path,default=Path('out/first-short')); parser.add_argument('--flux',action='store_true'); parser.add_argument('--seed',type=int); parser.add_argument('--new-story',action='store_true'); parser.add_argument('--gemini',action='store_true'); parser.add_argument('--history',type=Path); args=parser.parse_args()
    try:
        if args.gemini or args.history:
            from planner import reserve
            story=reserve(args.history or Path('out/story-history.sqlite3'),args.gemini,args.seed)
        else:
            story=plan(args.seed if args.seed is not None else random.SystemRandom().randrange(2**32)) if args.new_story or args.seed is not None else None
        generate(args.out,args.flux,story)
    except (OSError,ValueError,RuntimeError) as exc: parser.exit(1,f'生成失敗: {exc}\n')
    print(f'生成完了: {args.out / "short.mp4"}')
if __name__=='__main__': main()
