"""The same renderer powers both the design sheets and the live Windows client."""
from PIL import Image, ImageDraw, ImageFont, ImageColor
from functools import lru_cache
from pathlib import Path
import math, os, random
from dataclasses import dataclass

NAMES=('종이비행기','라디오','달빛','작은 정원','한 걸음씩')
# paper, ink, secondary, accent, tint, border, panel
COLORS=[
('#ffffff','#162e49','#475f79','#175ac2','#eaf3ff','#d1dfeb','#f3f7fc'),
('#faf6ee','#382e25','#705e50','#994425','#f9e7d7','#ddcdbb','#fffdf8'),
('#151f31','#f2f6ff','#bac9de','#88e6cf','#24414a','#394961','#202e43'),
('#fcfdf8','#1f4236','#486456','#21604a','#e2f0e4','#c9dccf','#f0f5ec'),
('#faf9ff','#272444','#585375','#5740ad','#ede9ff','#dcd7eb','#ffffff')]
SIZES=[(644,704),(680,690),(824,550),(584,664),(660,724)]
@dataclass(frozen=True)
class View:
    theme:int=0
    title:str='호출 대기 중'
    detail:str='“스카이”라고 부르고 연결음 뒤에 말씀하세요.'
    ready:bool=True
    live:bool=True
    known:bool=True
    editable:bool=True
    quick:bool=True
    auto:bool=False
    names:tuple=('스카이','다이브','스카이다이브')
    registered:tuple=(True,True,True)
    status:str='도우미만 듣는 중  ·  스카이다이브 마이크 꺼짐'
    caution:bool=False
    delay:float=1.0
    training:str=''
    accepted:int=0
    saving:bool=False
    autonote:str='도우미만 켜고 호출을 기다립니다.'

@lru_cache(maxsize=96)
def font(size,weight):
    folder=Path(os.environ['WINDIR'])/'Fonts'
    try:
        f=ImageFont.truetype(str(folder/'NotoSansKR-VF.ttf'),size)
        f.set_variation_by_axes([weight])
        return f
    except (ValueError,OSError,AttributeError):
        return ImageFont.truetype(str(folder/('malgunbd.ttf' if weight>=590 else 'malgun.ttf')),size)

def mix(a,b,t):
    return tuple(round(x*(1-t)+y*t) for x,y in zip(ImageColor.getrgb(a),ImageColor.getrgb(b)))

class Page:
    def __init__(self,v):
        self.v=v
        self.n=v.theme
        self.w,self.h=SIZES[self.n]
        self.bg,self.ink,self.sub,self.ac,self.tint,self.rule,self.pan=COLORS[self.n]
        self.on='#102e31' if self.n==2 else 'white'
        self.im=Image.new('RGB',(self.w*2,self.h*2),self.bg)
        self.d=ImageDraw.Draw(self.im)
        self.hit={}
        self.meter=None
        self.overflow=[]
    def box(self,x,y,w,h,r,c,edge=None,b=1):
        self.d.rounded_rectangle((round(x*2),round(y*2),round((x+w)*2)-1,round((y+h)*2)-1),round(2*r),fill=c,outline=edge,width=round(b*2))
    def dot(self,x,y,r,c):
        self.d.ellipse(((x-r)*2,(y-r)*2,(x+r)*2,(y+r)*2),fill=c)
    def line(self,pts,col,b=1.5):
        self.d.line([(round(2*x),round(2*y)) for x,y in pts],fill=col,width=round(2*b),joint='curve')
    def poly(self,pts,col):
        self.d.polygon([(round(x*2),round(y*2)) for x,y in pts],fill=col)
    def text(self,x,y,s,size=15,c=None,b=500,a='l',width=0):
        f=font(size*2,b)
        if width:
            while size>12 and f.getlength(s)>width*2:
                size-=1
                f=font(size*2,b)
            if f.getlength(s)>width*2:
                self.overflow.append(s)
                while s and f.getlength(s+'…')>width*2:s=s[:-1]
                s+='…'
        self.d.text((x*2,y*2),s,font=f,anchor=a+'m',fill=c or self.ink)
    def para(self,x,y,s,width,size=15,lines=2,c=None):
        f=font(size*2,500)
        rows=['']
        for word in s.split():
            t=(rows[-1]+' '+word).lstrip()
            if f.getlength(t)>width*2 and rows[-1]:rows.append(word)
            else:rows[-1]=t
        if len(rows)>lines:
            rows=rows[:lines]
            rows[-1]=rows[-1]+'…'
        for j,row in enumerate(rows):self.text(x,y+j*(size+6),row,size,c or self.sub,width=width)
    def reg(self,key,x,y,w,h):
        self.hit[key]=(x,y,w,h)
    def ico(self,k,x,y,c,s=1):
        def path(*p,b=1.7):self.line([(x+i*s,y+j*s) for i,j in p],c,b*s)
        if k=='mic':
            self.box(x-3.5*s,y-10*s,7*s,13*s,3.5*s,None,c,1.7*s)
            path((-7,-2),(-7,0),(-6,3),(-4,5),(0,6),(4,5),(6,3),(7,0),(7,-2))
            path((0,6),(0,10));path((-4,10),(4,10))
        elif k=='play':self.poly([(x-5*s,y-7*s),(x+7*s,y),(x-5*s,y+7*s)],c)
        elif k=='stop':self.box(x-6*s,y-6*s,12*s,12*s,2*s,c)
        elif k=='pause':
            for i in [-5,1]:self.box(x+i*s,y-6*s,4*s,12*s,s,c)
        elif k=='check':path((-5,0),(-1,4),(6,-4),b=2)
        elif k=='right':path((-2,-5),(3,0),(-2,5))
        elif k=='edit':
            path((-6,3),(3,-6),(6,-3),(-3,6),(-7,7),(-6,3),b=1.4)
            path((1,-4),(4,-1),b=1.4)
        elif k=='logo':
            self.poly([(x-11*s,y-4*s),(x+11*s,y-10*s),(x+2*s,y+11*s),(x-2*s,y+2*s)],c)
            path((-3,2),(7,-7),b=1)
            self.line([(x-4*s,y+2*s),(x+6*s,y-6*s)],self.bg,1.4*s)
        elif k=='wave':
            for i,h in enumerate([4,10,16,8,13,5]):self.box(x-10+i*4,y-h/2,2,h,1,c)
        elif k=='power':
            self.d.arc(((x-8)*2,(y-8)*2,(x+8)*2,(y+8)*2),-54,234,c,3)
            path((0,-10),(0,0))
        elif k=='palette':
            for i in range(2):
                for j in range(2):self.box(x-8+i*9,y-8+j*9,7,7,2,c)
        elif k=='tray':
            self.box(x-9,y-6,18,12,2,None,c,1.6);path((-5,2),(5,2))
        elif k=='pc':
            self.box(x-9,y-7,18,12,2,None,c,1.6);path((0,5),(0,8));path((-5,8),(5,8))
    def head(self):
        w=self.w
        self.ico('logo',36,29,self.ac)
        self.text(56,28,'스카이다이브',18,b=800)
        self.text(160,29,'호출 도우미',14,self.sub,500)
        for key,x,k,t in [('theme',w-204,'palette','디자인'),('more',w-109,'wave','설정')]:
            self.reg(key,x-8,9,84,40)
            self.ico(k,x+7,29,self.sub,.86)
            self.text(x+23,28,t,14,b=600)
        self.reg('help',w-53,10,39,38)
        self.box(w-46,17,23,23,12,None,self.sub,1.3)
        self.text(w-34.5,28,'?',15,self.sub,700,'m')
    def status(self,x,y,w,size=30):
        v=self.v
        self.text(x,y,v.title,size,('#bd4026' if self.n!=2 else '#ffbaa8') if v.caution else self.ink,780,width=w)
        self.para(x,y+34,v.detail,w,15,2)
        self.reg('detail',x-5,y-21,w+10,85)
    def act(self,x,y,w,h=48,vertical=False):
        v=self.v
        k1='stop' if v.live else ('live' if v.known else 'enroll')
        t1='감지 중지' if v.live else ('음성 호출 켜기' if v.known else '목소리 등록')
        for j,(key,t,ic) in enumerate([(k1,t1,'stop' if v.live else 'mic'),('direct','바로 실행','play')]):
            dx=w if vertical else (w-12)/2
            xx=x if vertical else x+j*(dx+12)
            yy=y+j*(h+10) if vertical else y
            primary=(j==1 if v.live else j==0)
            active=not j or (v.known and (not v.live or v.ready))
            bg=(self.ac if primary else self.bg) if active else self.pan
            fg=(self.on if primary else self.ink) if active else self.sub
            self.box(xx,yy,dx,h,h/2 if self.n in [1,3] else 12,bg,self.rule if not primary or not active else None)
            if active:self.reg(key,xx,yy,dx,h)
            cx=xx+dx/2
            self.ico(ic,cx-(len(t)*7+7),yy+h/2,fg,.89)
            self.text(cx+12,yy+h/2-1,t,16,fg,700,'m',dx-46)
    def slots(self,x,y,w,h=54,vert=False):
        for i,name in enumerate(self.v.names):
            cw=w if vert else (w-20)/3
            l=x if vert else x+i*(cw+10)
            t=y+i*(h+8) if vert else y
            self.box(l,t,cw,h,12,self.pan,self.rule)
            if self.v.editable:self.reg('slot'+str(i),l,t,cw,h)
            if self.v.registered[i]:
                self.dot(l+22,t+h/2,9,self.tint)
                self.ico('check',l+22,t+h/2,self.ac,.75)
            else:self.text(l+22,t+h/2,'+',19,self.ac,700,'m')
            self.text(l+39,t+h/2-1,name,17,b=660,width=cw-70)
            self.ico('edit',l+cw-19,t+h/2,self.sub,.85)
    def modes(self,x,y,w,h=64,vert=False):
        for i,(name,note) in enumerate([('완전 종료','다음에 새로 실행'),('작업표시줄 대기','다음에 빠르게 연결')]):
            chosen=self.v.quick==bool(i)
            cw=w if vert else (w-10)/2
            l=x if vert else x+i*(cw+10); t=y+i*(h+8) if vert else y
            if self.v.editable:self.reg('mode'+str(i),l,t,cw,h)
            self.box(l,t,cw,h,13,self.tint if chosen else self.bg,self.ac if chosen else self.rule,1.5 if chosen else 1)
            self.dot(l+23,t+h/2,8,self.ac if chosen else self.rule)
            self.dot(l+23,t+h/2,6,self.bg)
            if chosen:self.dot(l+23,t+h/2,4.2,self.ac)
            self.text(l+42,t+h/2-12,name,16,self.ac if chosen else self.ink,700,width=cw-49)
            self.text(l+42,t+h/2+12,note,14,self.sub,450,width=cw-49)
    def auto(self,x,y,w):
        self.reg('auto',x-4,y-27,w+8,54)
        self.ico('pc',x+11,y-10,self.sub)
        self.text(x+34,y-11,'Windows 로그인 시 자동 시작',16,b=660,width=w-100)
        self.text(x+34,y+13,self.v.autonote,14,self.sub,width=w-132)
        self.text(x+w-59,y-1,'켜짐' if self.v.auto else '꺼짐',13,self.ac if self.v.auto else self.sub,600,'r')
        self.box(x+w-48,y-13,48,26,13,self.ac if self.v.auto else self.sub)
        self.dot(x+w-48+(35 if self.v.auto else 13),y,10,'white')
    def section(self,x,y,name,exp='',end=0):
        self.text(x,y,name,17,b=740)
        if exp:self.text(end or self.w-x,y,exp,14,self.sub,500,'r')
    def foot(self,x,y,w):
        self.line([(x,y-23),(x+w,y-23)],self.rule,1)
        self.ico('wave',x+11,y,self.ac)
        self.text(x+31,y-1,self.v.status,14,self.sub,520,width=w-157)
        self.reg('log',x+w-125,y-20,130,40)
        self.text(x+w-17,y-1,'장치와 기록',14,self.sub,560,'r')
        self.ico('right',x+w-5,y,self.sub,.83)
    def level(self,x,y,w):
        self.box(x,y,w,4,2,self.rule)
        self.meter=(x,y,w,self.ac)
    def timer(self,y):
        right=self.w-(26 if self.n!=4 else 28)
        w=106
        x=right-w
        self.text(x-11,y,'추가 명령 대기',14,self.sub,500,'r')
        self.box(x,y-16,w,32,9,self.pan,self.rule)
        self.text(x+44,y-1,f'{self.v.delay:g}초',15,self.ink,650,'m',74)
        self.line([(right-23,y-2),(right-18,y+3),(right-13,y-2)],self.sub,1.75)
        if self.v.editable:self.reg('timer',x,y-17,w,34)
    def training(self):
        v=self.v
        w,h=self.w,self.h
        mid=w/2
        m=(h-65)/620
        def y(i):return 62+m*i
        self.line([(26,57),(w-26,57)],self.rule,1)
        self.text(mid,y(38),'호출어 등록' if v.training!='스카이다이브' else '목소리 등록',16,self.sub,650,'m')
        self.text(mid,y(99),'“'+v.training+'”',34,self.ink,760,'m',w-100)
        self.text(mid,y(154),v.title,20,self.ac,670,'m',w-95)
        self.text(mid,y(192),v.detail,15,self.sub,500,'m',w-76)
        self.level(90,y(230),w-180)
        self.box(40,y(268),w-80,round(m*132),18,self.tint)
        self.text(mid,y(310),f'{v.accepted}회 인식',27,self.ac,760,'m')
        self.text(mid,y(359),'평소 목소리로 5회 정도 권장해요. 더 말해도 됩니다.',15,self.ink,500,'m',w-98)
        self.text(mid,y(442),'인식된 말만 저장합니다. 취소하면 기존 등록을 유지합니다.',15,self.sub,500,'m',w-82)
        self.box(41,y(490),145,54,14,self.bg,self.rule)
        self.text(113,y(490)+26,'취소',17,b=630,a='m')
        self.box(198,y(490),w-239,54,14,self.ac if v.accepted else self.pan,self.rule if not v.accepted else None)
        self.text((w+157)/2,y(490)+26,'저장하고 끝내기' if v.accepted else '한 번 인식하면 저장 가능',17,self.on if v.accepted else self.sub,670,'m')
        if not v.saving:
            self.reg('cancel',41,y(490),145,54)
            if v.accepted:self.reg('finish',198,y(490),w-239,54)
        self.text(mid,y(587),'음성 원본은 남기지 않고 이 PC에 특징만 저장합니다.',14,self.sub,500,'m')
    def dial(self,x,y):
        # Concentric hand-finished rings and fine radial brushing.
        self.dot(x,y+3,49,'#dcccb4')
        self.dot(x,y+1,48,'#b69d81')
        self.dot(x,y,47,'#f9f1de')
        for i in range(120):
            a=math.pi*i/60
            self.line([(x+q*math.cos(a),y+q*math.sin(a)) for q in [42,46]],'#d2bfa6',.55)
        self.dot(x,y,42,'#d5bda0')
        for r in range(41,0,-1):
            self.dot(x,y,r,mix('#fff9ee','#ecdbc2',(r/41)**4*.46))
        self.line([(x+22,y-18),(x+32,y-28)],self.ac,4)
        self.ico('mic',x,y,self.ac,1.36)
    def render(self):
        self.head()
        if self.v.training:
            self.training()
            return self
        [self.sky,self.radio,self.night,self.garden,self.steps][self.n]()
        self.timer([434,451,210,408,483][self.n])
        return self
    def sky(self):
        self.box(24,61,596,155,22,'#e8f3ff')
        # Vapor trails and folded paper, with a quiet area for the status.
        for x,y,r in [(434,178,14),(462,169,24),(489,180,15),(540,110,9),(559,105,17),(576,109,12),(601,176,17),(568,170,21)]:
            self.dot(x,y,r,'#f9fcff')
        for x,y,w in [(420,180,84),(531,111,56),(547,177,71)]:self.box(x,y,w,12,6,'#f9fcff')
        pts=[]
        for i in range(101):
            t=i/100
            pts.append((407+99*t+20*math.sin(2*math.pi*t),186-37*t-16*math.sin(2*math.pi*t)))
        for j in range(0,100,6):self.line(pts[j:j+4],'#628abe',1.5)
        self.poly([(475,112),(584,80),(539,167),(520,133)],'#2465c8')
        self.poly([(475,112),(584,80),(513,127)],'#5097f0')
        self.poly([(513,127),(584,80),(520,133),(506,151)],'#164ca1')
        self.poly([(520,133),(584,80),(539,167)],'#347de3')
        self.poly([(506,151),(520,133),(526,144)],'#133e7c')
        self.status(48,106,350)
        self.level(48,187,306)
        self.act(24,228,596,50)
        self.section(25,315,'내 호출어','눌러서 목소리 등록 · 변경')
        self.slots(24,339,596,54)
        self.section(25,434,'작업이 끝나면','')
        self.modes(24,457,596,70)
        self.auto(27,589,590)
        self.foot(27,675,590)
    def radio(self):
        self.box(26,62,628,178,21,'#f0e5d4','#dfd0b9')
        self.box(41,76,598,149,14,'#fffaf0','#e2d4c1')
        self.status(63,115,365,28)
        self.level(63,196,330)
        x,y=539,147
        for i in range(51):
            a=math.radians(140+i*5.2)
            c='#ae522a' if i<35 else '#b5a794'
            r=60 if i%5 else 55
            self.line([(x+k*math.cos(a),y+k*math.sin(a)) for k in [r,66]],c,2 if not i%5 else 1)
        self.dial(x,y)
        for i in range(14):self.box(60+i*6,68,3,3,1.5,'#c5b295')
        for i in range(14):self.box(539+i*6,68,3,3,1.5,'#c5b295')
        for i in range(41):
            x1=64+i*8.2
            self.line([(x1,190),(x1,185 if i%5 else 180)],'#b79b78',1)
        self.act(26,254,628)
        self.section(28,339,'내 호출어','버튼을 눌러 내 목소리로 등록')
        self.slots(26,364,628,52)
        self.section(28,451,'작업이 끝나면','')
        self.modes(26,475,628,66)
        self.auto(30,590,620)
        self.foot(30,660,620)
    def night(self):
        self.line([(0,57),(824,57)],self.rule,1)
        self.box(22,79,320,447,19,'#202f4c')
        rng=random.Random(77)
        for _ in range(55):
            self.dot(rng.randrange(40,320),rng.randrange(92,183),rng.random()*1.25+.3,'#9cbbdf')
        self.dot(238,139,26,'#ffe5ac')
        self.dot(249,131,24,'#202f4c')
        for i,col in enumerate(['#465b88','#344c77','#283e63']):
            pts=[(x,171+i*21+14*math.sin((x+60*i)/38)+4*math.sin(x/18)) for x in range(22,343)]
            self.poly(pts+[(342,237),(22,237)],col)
        for x,y,r in [(71,128,4),(144,111,3),(287,157,3)]:
            self.poly([(x,y-r),(x+1,y-1),(x+r,y),(x+1,y+1),(x,y+r),(x-1,y+1),(x-r,y),(x-1,y-1)],'#ffecc8')
        for x,y in [(67,205),(79,209),(92,206),(145,211),(199,200),(202,200),(209,201),(300,207)]:
            self.box(x,y,2,2,1,'#e2ba8d')
        self.status(42,279,280,24)
        self.level(42,361,280)
        self.act(42,388,280,51,True)
        self.section(368,97,'내 호출어','눌러서 변경',798)
        self.slots(368,121,430,50)
        self.section(368,210,'작업이 끝나면','',798)
        self.modes(368,236,430,72)
        self.auto(369,369,426)
        self.foot(369,477,426)
    def garden(self):
        self.line([(25,58),(559,58)],self.rule,1)
        # A small finch on a curved twig.
        self.line([(401,174),(447,164),(498,161),(538,153),(558,139)],'#815e42',3)
        for x,y,flip in [(416,171,1),(512,158,1),(526,156,-1),(536,152,1)]:
            self.poly([(x,y),(x+2,y-15*flip),(x+12,y-24*flip),(x+24,y-27*flip),(x+21,y-15*flip),(x+12,y-5*flip)],'#609165' if flip==1 else '#9cbd7e')
            self.line([(x+3,y-3*flip),(x+16,y-19*flip)],'#d4e2b7',.65)
        for x in [468,482]:self.line([(x,147),(x-2,163),(x-7,164)],'#785741',2)
        self.poly([(487,120),(531,114),(494,139)],'#385645')
        self.dot(474,126,30,'#42694e'); self.dot(459,110,22,'#42694e')
        self.dot(468,130,25,'#edbf6d')
        self.dot(455,112,15,'#fff4d6')
        self.poly([(438,109),(426,114),(439,116)],'#654932')
        self.dot(452,109,3,'#283e33');self.dot(453,108,.85,'white')
        self.poly([(471,117),(507,119),(491,140),(482,144),(473,141),(466,126)],'#284c3a')
        self.line([(478,128),(488,129),(494,126)],'#b1c5a0',2)
        for x,y in [(473,133),(477,137),(471,138),(475,141)]:self.dot(x,y,.85,'#ecc977')
        for x,y in [(491,96),(498,90),(492,86)]:
            self.line([(x,y),(x+4,y-4)],'#628466',2)
        self.status(28,103,355,29);self.level(29,180,302)
        self.act(26,206,532)
        self.section(28,293,'이렇게 불러 보세요','버튼을 눌러 변경')
        self.slots(26,316,532,52)
        self.section(28,408,'작업 후 대기 방식','')
        self.modes(26,432,532,66)
        self.box(23,520,538,70,16,self.pan); self.auto(38,555,508)
        self.foot(28,635,528)
    def steps(self):
        self.box(25,60,610,144,20,self.tint)
        self.status(49,103,400,31)
        for i,h in enumerate([7,19,37,26,60,35,18,44,74,45,19,29,10]):
            self.box(474+i*10,132-h/2,5,h,2.5,self.ac if i%3 else '#9383d5')
        self.level(49,180,344)
        self.act(25,218,610,50)
        self.line([(43,314),(43,482)],self.rule,1.5)
        for i,(y,name,note) in enumerate([(307,'호출어를 말하세요','버튼을 눌러 등록하거나 바꿔요'),(421,'연결음 뒤에 명령하세요','예시  “계산기 열어 줘”'),(483,'작업이 끝나면','')]):
            self.dot(43,y,15,self.ac)
            self.text(43,y-1,str(i+1),16,'white',760,'m')
            self.text(71,y-1,name,18,b=700)
            self.text(631,y-1,note,14,self.sub,500,'r')
        self.slots(70,336,563,50)
        self.modes(70,509,563,68)
        self.auto(29,623,602)
        self.foot(29,695,602)

