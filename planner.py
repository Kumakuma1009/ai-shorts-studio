"""Opt-in Gemini story planning and persistent local duplicate reservation."""
import os, json, re, hashlib, sqlite3, random, urllib.request
from difflib import SequenceMatcher
from pathlib import Path
from contextlib import closing
from stories import plan

PALETTES=['cobalt and amber','violet and gold','teal and silver','crimson and indigo']

def validate(data, seed):
    if not isinstance(data,dict): raise ValueError('Invalid story')
    for k,limit in [('title',90),('world',220)]:
        if not isinstance(data.get(k),str) or not 1<=len(data[k])<=limit or not data[k].strip(): raise ValueError(k)
    if data.get('palette') not in PALETTES: raise ValueError('palette')
    captions=data.get('captions'); prompts=data.get('prompts')
    if not isinstance(captions,list) or len(captions)!=4: raise ValueError('captions')
    for lines in captions:
        if not isinstance(lines,list) or not 1<=len(lines)<=2 or any(not isinstance(s,str) or not re.fullmatch(r"[A-Za-z0-9 ,.?!'’-]{1,24}",s) or not s.strip() for s in lines): raise ValueError('caption line')
    if not isinstance(prompts,list) or len(prompts)!=3 or any(not isinstance(s,str) or not 10<=len(s)<=800 for s in prompts): raise ValueError('prompts')
    story={k:data[k] for k in ('title','world','palette','captions','prompts')}
    story.update(seed=seed,planner='gemini')
    story['story_id']=hashlib.sha256(normalize(story).encode()).hexdigest()[:16]
    return story

def normalize(story):
    return ' '.join(re.findall(r'[a-z0-9]+',' '.join(line for shot in story['captions'] for line in shot).lower()))

def gemini(seed, previous, genre=None):
    if os.getenv('GEMINI_FREE_CONFIRMED')!='1': raise ValueError('Confirm Gemini free tier first')
    key=os.environ.get('GEMINI_API_KEY'); model=os.environ.get('GEMINI_MODEL','')
    if not key or not re.fullmatch(r'[A-Za-z0-9._-]+',model): raise ValueError('Set GEMINI_API_KEY and GEMINI_MODEL')
    instruction='Create an original fictional 18 second English micro-story, eerie or surreal, strong opening, escalating mystery, surprising ending that loops to the first image. No real people, gore or copyrighted characters. Return JSON keys title, world, palette, captions (4 arrays of 1-2 lines, ASCII letters and punctuation only, each line at most 24 characters), prompts (3 detailed vertical cinematic image prompts, last shot reuses first image). palette must be one of '+str(PALETTES)+'. Avoid these previous plots: '+json.dumps(previous[-20:])+' Seed: '+str(seed)+' Requested genre: '+str(genre)
    body={'contents':[{'parts':[{'text':instruction}]}],'generationConfig':{'responseMimeType':'application/json','maxOutputTokens':2500}}
    req=urllib.request.Request('https://generativelanguage.googleapis.com/v1beta/models/'+model+':generateContent',data=json.dumps(body).encode(),headers={'Content-Type':'application/json','x-goog-api-key':key})
    try:
        with urllib.request.urlopen(req,timeout=45) as response: raw=response.read(1024*1024+1)
        if len(raw)>1024*1024: raise ValueError('response too large')
        result=json.loads(raw); parts=result['candidates'][0]['content']['parts']; return validate(json.loads(''.join(p.get('text','') for p in parts if not p.get('thought'))),seed)
    except Exception: raise RuntimeError('Gemini request or validation failed; no automatic paid fallback') from None

def reserve(path, use_gemini=False, seed=None, genre=None):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    with closing(sqlite3.connect(path,timeout=60)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS stories (fingerprint TEXT PRIMARY KEY, title TEXT, plot TEXT)')
        db.execute('BEGIN IMMEDIATE')
        rows=db.execute('SELECT plot FROM stories ORDER BY rowid').fetchall(); previous=[r[0] for r in rows]
        for attempt in range(1 if use_gemini or seed is not None else 128):
            n=seed if seed is not None else random.SystemRandom().randrange(2**32)
            story=gemini(n,previous,genre) if use_gemini else plan(n,genre)
            plot=normalize(story)
            if any(SequenceMatcher(None,plot,old).ratio()>=.85 for old in previous): continue
            fingerprint=hashlib.sha256(plot.encode()).hexdigest(); story['story_id']=fingerprint[:16]
            db.execute('INSERT INTO stories VALUES (?,?,?)',(fingerprint,story['title'],plot)); return story
        raise ValueError('No unique story found; choose a different seed or enable Gemini')
