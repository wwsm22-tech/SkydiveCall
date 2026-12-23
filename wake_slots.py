"""Local per-phrase enrollment. Audio is never written to disk."""
from pathlib import Path
import io
from itertools import combinations

import numpy as np
import windows_host as win
from listener import norm,trim,amplify,speech_window,echo_score,SR

DEFAULT=('스카이','다이브','스카이다이브')
KINDS=('sky','dive','long')

def path(i):
    if i not in range(3):
        raise ValueError('invalid slot')
    return win.LOCATION/f'phrase-{i+1}.bin'

def features(clip):
    # Time-normalized log band energies. No phase or waveform.
    x=trim(amplify(speech_window(clip)))
    if len(x)<3600 or len(x)>SR*2.05:
        return None
    frames=np.lib.stride_tricks.sliding_window_view(x,400)[::160]
    power=abs(np.fft.rfft(frames*np.hanning(400),512))**2
    edges=np.round(np.geomspace(4,246,25)).astype(int)
    bands=np.stack([power[:,a:b].mean(1) for a,b in zip(edges,edges[1:])],axis=1)
    bands=np.log(bands+max(1e-9,float(bands.max())*.00005))
    bands-=bands.mean(1,keepdims=True)
    bands-=.65*bands.mean(0)
    grid=np.linspace(0,len(bands)-1,32)
    y=np.array([np.interp(grid,np.arange(len(bands)),row) for row in bands.T]).T
    y/=np.maximum(np.linalg.norm(y,axis=1,keepdims=True),1.e-6)
    return y.astype('float32')

def similarity(a,b):
    corr=a@b.T
    # Tolerate small speed changes at the beginning and end.
    mask=abs(np.arange(32)[:,None]-np.arange(32))>3
    corr[mask]=-1
    return float(.5*(corr.max(0).mean()+corr.max(1).mean()))

def read(i):
    f=path(i)
    if not f.exists():
        return None
    try:
        with np.load(io.BytesIO(win.protect(f.read_bytes(),True)),allow_pickle=False) as saved:
            name,emb,shape=str(saved['label']),saved['speaker'],saved['shape']
            if not (emb.ndim==2 and len(emb)>0 and emb.shape==(len(emb),192)
                    and shape.shape==(len(emb),32,24)
                    and np.isfinite(emb).all() and np.isfinite(shape).all()):
                raise ValueError()
            return name,emb,shape
    except Exception as exc:
        raise RuntimeError(f'{i+1}번 호출어 등록을 읽을 수 없습니다. 다시 등록해 주세요.') from exc

def save(i,label,samples):
    if not samples:raise ValueError('먼저 한 번 말해 주세요.')
    win.LOCATION.mkdir(exist_ok=True,parents=True)
    data=io.BytesIO()
    np.savez(data,label=label,speaker=np.stack([x[0] for x in samples]),shape=np.stack([x[1] for x in samples]))
    dest=path(i)
    tmp=dest.with_suffix('.new')
    try:
        tmp.write_bytes(win.protect(data.getvalue()))
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)

def titles():
    return [(read(i) or (DEFAULT[i],))[0] for i in range(3)]

def enroll(c,a,i,label):
    accepted=[]
    c.info('잠시 준비 중','주변 소리를 확인합니다. 등록 중 표시가 뜨면 말씀하세요.')
    if c.cancel.wait(.6):
        return
    a.flush()
    while not c.cancel.is_set():
        if c.finish.is_set():break
        c.info(f'{i+1}번 호출어 등록 중', '한 번씩 말하고, 충분히 모이면 저장하세요.')
        gap=voiced=total=0
        while not c.cancel.is_set() and not c.finish.is_set():
            frame=a.frame()
            c.level=a.level
            if frame is None:
                gap=voiced=total=0
                continue
            if a.voices[-1]:
                voiced+=1
                gap=0
            else:
                gap+=1
            if voiced:
                total+=1
            if total>116 or (voiced>=6 and gap>=9):
                break
            if gap>10:
                gap=voiced=total=0
        if c.cancel.is_set():
            return
        if c.finish.is_set():break
        x=a.samples(min(2.25,(total+17)/50))
        code=features(x)
        reason=None
        if code is None or total>116:
            reason='호출어만 짧고 또렷하게 한 번 말해 주세요.'
        elif echo_score(trim(amplify(x)),a.reference())>=.19:
            reason='스피커와 같은 소리가 들립니다. 영상을 잠시 멈춰 주세요.'
        else:
            v=c.models.embedding(amplify(speech_window(x)))
            if v is None:
                reason='조금 더 또렷하게 말해 주세요.'
            elif accepted and max(float(old@v) for old,_ in accepted)<.40:
                reason='앞서 등록한 목소리와 다릅니다. 같은 분이 다시 말씀하세요.'
            elif accepted and max(similarity(code,other) for _,other in accepted)<.43:
                reason='같은 호출어를 다시 말씀해 주세요.'
            else:
                accepted.append((v,code))
        c.accepted=len(accepted)
        if c.finish.is_set():
            break
        if reason:
            c.info('다시 시도',reason)
        else:
            c.info('잘 들었습니다','한 번 더 말하거나 지금 저장하세요.')
        if c.cancel.wait(1.4 if reason else .6):
            return
        a.flush()

    if c.finish.is_set() and not c.cancel.is_set() and accepted:
        taken=accepted[:c.save_count]
        if not taken:return
        save(i,label,taken)
        if not win.PROFILE.exists():
            win.save_owner(norm(np.mean([v for v,_ in taken],axis=0)))
        c.info(f'{i+1}번 등록 완료',f'“{label}”을 {len(taken)}회 등록했습니다.')

def representatives(templates):
    # Bound live matching cost on long sessions, including both endpoints.
    if len(templates)<=16:return templates
    return templates[np.linspace(0,len(templates)-1,16,dtype=int)]

class Personal:
    def __init__(self):
        self.slots=[read(i) for i in range(3)]
        self.names=[s[0] if s else DEFAULT[i] for i,s in enumerate(self.slots)]
        self.enabled=any(s is not None for s in self.slots)
        self.limits=[]
        for s in self.slots:
            if not s:
                self.limits.append(1.)
                continue
            subset=representatives(s[2])
            sims=[similarity(x,y) for x,y in combinations(subset,2)] or [.90]
            self.limits.append(max(.79,min(.935,float(np.median(sims))+.01)))

    def permits(self,kind):
        return kind in KINDS and DEFAULT[KINDS.index(kind)] in self.names

    def match(self,m,clip,reference,word=None):
        if not self.enabled:
            return None
        shape=features(clip)
        if shape is None:
            return None
        if echo_score(trim(amplify(clip)),reference)>=.19:
            return None
        voice=m.embedding(amplify(speech_window(clip)))
        if voice is None:
            return None
        best=None
        for i,s in enumerate(self.slots):
            if not s:
                continue
            name,speakers,templates=s
            speaker=float(voice@norm(speakers.mean(0)))
            if speaker<.44:
                continue
            scores=sorted(similarity(shape,t) for t in representatives(templates))
            acoustic=sum(scores[-2:])/min(len(scores),2)
            known=word in KINDS and DEFAULT[KINDS.index(word)]==name
            if (known and acoustic>=.51) or (speaker>=.52 and acoustic>=self.limits[i]):
                if best is None or speaker+acoustic>best[0]:
                    best=(speaker+acoustic,i)
        return None if best is None else best[1]
