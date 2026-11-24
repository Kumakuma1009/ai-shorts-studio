from PIL import Image, ImageDraw, ImageFilter
import random, math

def draw_world(story,index):
 r=random.Random(story['seed']+index); w,h=720,1280
 palettes={'cobalt and amber':((25,55,100),(255,175,85)), 'violet and gold':((61,33,90),(255,209,95)), 'teal and silver':((19,78,83),(180,235,231)), 'crimson and indigo':((66,30,75),(255,100,100))}
 base,light=palettes[story['palette']]; im=Image.new('RGB',(w,h)); d=ImageDraw.Draw(im,'RGBA')
 for y in range(h):
  f=.38+.9*math.exp(-((y-650)/450)**2); d.line((0,y,w,y),fill=tuple(int(v*f+12) for v in base))
 for _ in range(350):
  x,y=r.randrange(w),r.randrange(650); d.ellipse((x,y,x+2,y+2),fill=(*light,r.randrange(40,180)))
 cx,cy=(360,570) if index==0 else (360,480); rad=170 if index==0 else 245
 for rr in range(rad+90,rad,-4): d.ellipse((cx-rr,cy-rr,cx+rr,cy+rr),fill=(*light,5))
 d.ellipse((cx-rad,cy-rad,cx+rad,cy+rad),outline=(*light,240),width=5)
 for j in range(12):
  x=j*68-20; top=760-r.randrange(0,180); d.rectangle((x,top,x+48,1000),fill=(13,19,31,255))
  for yy in range(top+22,940,39):
   if r.random()>.4: d.rectangle((x+12,yy,x+29,yy+11),fill=(*light,200))
 if 'Library' in story['title']:
  for x in (90,470):
   d.rectangle((x,350,x+160,810),fill=(20,22,38,255),outline=light,width=3)
   for y in range(390,800,65):
    for xx in range(x+10,x+145,18): d.rectangle((xx,y,xx+13,y+42),fill=(*light,r.randrange(55,200)))
  d.polygon([(250,530),(360,565),(470,530),(470,680),(360,710),(250,680)],fill=light)
 elif 'Lighthouse' in story['title']:
  d.polygon([(310,870),(335,420),(385,420),(420,870)],fill=(25,30,45),outline=light,width=3); d.rectangle((300,360,420,430),fill=light); d.polygon([(360,385),(720,270),(720,480)],fill=(*light,40))
 elif 'Observatory' in story['title']:
  d.pieslice((150,400,570,820),180,360,fill=(30,35,55),outline=light,width=5); d.rectangle((150,610,570,850),fill=(30,35,55)); d.line((350,550,520,320),fill=light,width=42)
 else:
  d.rounded_rectangle((245,455,475,850),radius=110,outline=light,width=9); d.rounded_rectangle((263,473,457,850),radius=90,fill=(*light,45))
 for i in range(75):
  y=r.randrange(920,h); x=r.randrange(w); d.line((x,y,x+r.randrange(15,130),y),fill=(*light,45),width=2)
 return im
