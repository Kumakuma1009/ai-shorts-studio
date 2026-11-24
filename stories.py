"""Offline procedural story planner; no LLM or network needed."""
import random
import hashlib

WORLDS = [
 ('The City Under Glass','a submerged city beneath a glass dome','This city sank','a glowing doorway','The streets lit up.','The door opened.','The ocean vanished.'),
 ('The Moon Library','an abandoned library on the moon','This library opens','a floating book','A book began to glow.','Its pages turned.','The moon went dark.'),
 ('The Last Lighthouse','a lighthouse on an alien ocean','This light appears','a mysterious beacon','The sea stood still.','The beacon turned red.','The stars vanished.'),
 ('The Desert Observatory','an observatory in a violet desert','This tower wakes','a giant telescope','The lens began to glow.','It pointed at Earth.','The sky turned inside out.'),
]
TIMES=['once a century.','at midnight.','every thousand years.','when stars align.']

def plan(seed, genre=None):
 r=random.Random(seed); title,world,opening,object_,a,b,c=r.choice(WORLDS if genre is None else [WORLDS[('ocean','space','mystery','desert').index(genre)]]); timing=r.choice(TIMES)
 palette=r.choice(['cobalt and amber','violet and gold','teal and silver','crimson and indigo'])
 captions=[(opening,timing),(a,), (b,), (c,)]
 # Keep subtitles within the renderer's safety limits.
 if len(c)>24: captions[-1]=('The sky turned','inside out.')
 prefix=f'Original vertical cinematic fictional illustration, {world}, {palette}, atmospheric, no text or logos. '
 prompts=[prefix+'Wide establishing shot.',prefix+f'Close view of {object_}.',prefix+'Surreal climax, dramatic light.']
 return dict(title=title,world=world,palette=palette,captions=captions,prompts=prompts,seed=seed,story_id=hashlib.sha256(repr((title,captions,palette)).encode()).hexdigest()[:16])
