"""Voice and manual launch use the same monitored session."""
from queue import Queue
from threading import Event, Thread
import time
import sqlite3
import traceback
import winsound

import numpy as np
import psutil

from listener import Models, Audio, AudioInterrupted, Followup, Presence, verify, norm
from task_watch import Store, Guard
import windows_host as win
import wake_slots as slots
from standby import Standby

REASONS = {'short':'말소리가 짧거나 작습니다.', 'speaker':'스피커와 같은 소리라 제외했습니다.',
           'other':'등록한 목소리와 다릅니다.'}


def trace(event):
    """Device-local status only. No captured sound, transcription, or biometric data."""
    try:
        win.LOCATION.mkdir(parents=True,exist_ok=True)
        f=win.LOCATION/'status.log'
        if f.exists() and f.stat().st_size>48000:
            f.replace(f.with_suffix('.previous'))
        with f.open('a',encoding='utf8') as log:
            log.write(time.strftime('%Y-%m-%d %H:%M:%S  ')+event+'\n')
    except OSError:
        pass


class Controller:
    def __init__(self):
        self.models = None
        self.messages = Queue()
        self.cancel = Event()
        self.finish=Event()
        self.accepted=self.save_count=0
        self.delay=1.0
        self.first_wait=10.0
        self.worker = None
        self.session = False
        self.level = 0
        self.manual = Event()
        self.quick = False
        self.idle = Standby()
        self.ready = False

    def info(self,title,detail=''):
        trace(title)
        self.messages.put(('state',title,detail))

    def finish_enrollment(self):
        if self.accepted and not self.cancel.is_set() and not self.finish.is_set():
            self.save_count=self.accepted
            self.finish.set()

    def start(self,mode):
        if self.worker is not None and self.worker.is_alive():
            return
        self.cancel.clear()
        self.finish.clear()
        self.accepted=self.save_count=0
        self.manual.clear()
        if mode=='direct':
            self.manual.set()
            mode='live'
        self.worker = Thread(target=self.run,args=(mode,),daemon=True)
        self.worker.start()

    def run(self,mode):
        try:
            trace('모드 '+('개인 호출어 등록' if isinstance(mode,tuple) else mode))
            self.info('준비 중','이 PC에서 한국어 호출어와 목소리 모델을 불러옵니다.')
            if self.models is None:
                self.models = Models()
            if self.cancel.is_set():
                return
            if isinstance(mode,tuple):
                with Audio() as a:
                    self.messages.put(('device',a.devices,''))
                    slots.enroll(self,a,*mode)
                return
            if mode in ('live','direct'):
                self.personal=slots.Personal()
                store = Store()
                try:
                    store.read()
                finally:
                    store.close()
                found=win.process_list()
                if found:
                    if not self.quick:
                        raise RuntimeError('열린 스카이다이브가 있습니다. 작업표시줄에만 있다면 ②를 선택하세요. ①은 먼저 Quit Skydive로 닫아 주세요.')
                    self.idle.attach(found)
            owner = None if mode=='enroll' else win.owner()
            if mode in ('live','direct') and not self.cancel.is_set():
                from voice_bridge import installed
                if installed():
                    self.info('음성 도우미 연결 중','등록한 전용 프로그램을 불러옵니다.')
                else:
                    self.info('Windows 승인 대기','VoiceButton.exe 실행을 한 번 승인하세요. 감지 중에는 다시 묻지 않습니다.')
                win.prepare_voice(self.cancel)
                if self.cancel.wait(.02 if installed() else .55):
                    return
            reconnecting=False
            while not self.cancel.is_set():
                try:
                    with Audio() as a:
                        reconnecting=False
                        self.messages.put(('device',a.devices,''))
                        if not self.cancel.is_set():
                            self.listen(mode,a,owner)
                    break
                except (AudioInterrupted,OSError) as error:
                    if mode!='live' or self.session or (not isinstance(error,AudioInterrupted) and not reconnecting and not self.ready):
                        raise
                    self.ready=False
                    self.manual.clear()
                    if not reconnecting:
                        self.info('마이크 다시 연결 중','입력이 끊겼습니다. 장치를 확인하고 자동으로 다시 시도합니다.')
                    reconnecting=True
                    if self.cancel.wait(.8):
                        break
        except Exception as e:
            if self.cancel.is_set():
                return
            self.messages.put(('error','확인이 필요합니다',self.describe(e)))
            self.note_error(e)
        finally:
            self.idle.forget()
            win.release_voice()
            self.session = False
            self.ready = False
            self.level = 0
            trace('감지 종료')
            self.messages.put(('end',mode,''))

    def describe(self,e):
        msg = str(e) if isinstance(e, RuntimeError) else "소리 장치, 목소리 등록 또는 작업 상태 파일을 확인하세요."
        if isinstance(e,(sqlite3.Error,psutil.Error)):
            msg = '스카이다이브 상태를 안전하게 확인할 수 없습니다. 직접 종료해 주세요.'
        if self.session and not isinstance(e,win.LaunchError):
            msg += ' 자동 종료를 중단했습니다. 스카이다이브가 켜져 있으면 직접 닫아 주세요.'
        return msg

    def note_error(self,e):
        trace('오류 '+type(e).__name__)
        # Exception type and code location only. Never record file contents, voices or text.
        try:
            win.LOCATION.mkdir(parents=True,exist_ok=True)
            frame = traceback.extract_tb(e.__traceback__)[-1]
            (win.LOCATION/'error.txt').write_text(
                f'{time.ctime()} {type(e).__name__} {frame.name} line {frame.lineno}',encoding='utf8')
        except Exception:
            pass

    def recover(self,e):
        """One failed call must not turn listening off. Never touches the open window."""
        if self.cancel.is_set():
            return False
        if not win.voice_ready():
            # The installed component reconnects silently. The portable edition
            # would need a new Windows approval, so it stops as before.
            from voice_bridge import installed
            if not installed():
                return False
            try:
                win.prepare_voice(self.cancel)
            except Exception:
                return False
        self.idle.forget()
        self.note_error(e)
        trace('이번 실행 보류 · 감지 유지')
        self.messages.put(('warn','실행 보류 · 계속 듣는 중',self.describe(e)))
        return True

    def listen(self,mode,a,owner):
        samples = []
        personal=getattr(self,'personal',None) if mode=='live' else None
        words=' · '.join(personal.names if personal else slots.DEFAULT)
        self.models.reset()
        def prompt():
            if mode=='enroll':
                self.info('목소리 등록 중','조용한 곳에서 평소 목소리로 “스카이다이브”라고 한 번 말하세요.')
            else:
                self.info('작업표시줄 대기 · 마이크 꺼짐' if self.idle.proc else '호출 대기 중',
                          words+' 중 하나로 부르세요. 연결음 뒤에 명령하세요.')
                self.ready = True
        prompt()
        last = time.monotonic()
        voiced=gap=0
        hint_at=last-8
        while not self.cancel.is_set():
            if mode=='enroll' and self.finish.is_set() and samples:
                if self.cancel.is_set():return
                win.save_owner(norm(np.mean(samples[:self.save_count],axis=0)))
                self.info('목소리 등록 완료','이제 음성 호출을 켜고 원하는 호출어를 말해 보세요.')
                return
            x = a.frame()
            self.level = a.level
            now = time.monotonic()
            if x is None:
                self.models.reset()
                voiced=gap=0
                continue
            if self.idle.proc:
                state=self.idle.poll(now)
                if state is None:
                    if self.ready:
                        self.ready=False
                        self.manual.clear()
                        self.models.reset()
                        voiced=gap=0
                        self.info('자동 조작 보류','직접 열린 창을 닫고 마이크가 꺼지면 다시 호출을 기다립니다.')
                    continue
                if not self.ready:
                    self.manual.clear()
                    self.models.reset()
                    a.flush()
                    prompt()
                    continue
                if state is False:
                    self.info('호출 대기 중','작업표시줄에서 종료됐습니다. 호출할 때 다시 엽니다.')
            if now-last >= 12 and mode=='enroll':
                self.info('다시 말해 주세요','마이크 표시가 움직이는지 확인하고 “스카이 다이브”를 또렷하게 말하세요.')
                last = now
            manual=mode=='live' and self.manual.is_set()
            if manual:
                self.manual.clear()
                self.info('바로 실행 요청','호출어를 기다리지 않고 연결합니다.')
                verdict,vec='manual',None
            else:
                hit=self.models.keyword(x)
                if personal and not personal.permits('long'):
                    hit=False
                custom=None
                if a.voices[-1]:
                    gap=0
                    voiced+=1
                else:
                    gap+=1
                retry=False
                short=False
                clip=None
                if gap==7:
                    if not hit and mode=='live' and 6<=voiced<=103:
                        clip=a.samples(min(2.25,(voiced+gap+18)/50))
                        if personal and personal.enabled:
                            custom=personal.match(self.models,clip,a.reference())
                        if custom is None and voiced<=75:
                            kind=self.models.isolated(clip)
                            if personal and kind and personal.enabled:
                                custom=personal.match(self.models,clip,a.reference(),kind)
                            hit=bool(kind) and (not personal or personal.permits(kind))
                            short=kind in ('sky','dive')
                        hit=hit or custom is not None
                        if hit:
                            self.models.reset()
                    retry=not hit and 14<=voiced<=103 and (not personal or personal.permits('long'))
                    voiced=0
                if retry:
                    hit=self.models.retry(clip if clip is not None else a.samples(2.2))
                    if not hit and now-hint_at>6:
                        self.info('호출어 대기 중',words+' 중 하나로 불러 주세요.')
                        hint_at=now
                if not hit:
                    if gap==7:
                        self.models.reset()
                        # Keep a brief lead-in if VAD split the first consonant.
                        while len(a.buf)>16:
                            a.buf.popleft()
                    continue
                trace('호출어 검출'+(' (짧은 호출)' if short else ' (재확인)' if retry else ''))
                check_audio=clip if short else a.samples(2.2 if retry else 1.9)
                if custom is not None:
                    trace(f'개인 호출어 {custom+1}번 확인')
                    verdict,vec='mine',None
                else:
                    verdict, vec = verify(self.models,check_audio,a.reference(),owner,True,short)
                    if personal and verdict=='other' and hit and not short:
                        custom=personal.match(self.models,check_audio,a.reference(),'long')
                        if custom is not None:
                            verdict='mine'
                            trace(f'개인 호출어 {custom+1}번 확인')
            voiced=gap=0
            if self.cancel.is_set():
                break
            if verdict not in ('mine','manual'):
                a.flush()
                self.models.reset()
                trace('제외 '+verdict)
                self.info('호출 제외',REASONS[verdict]+' 계속 듣고 있습니다.')
                last = now
                continue
            if mode=='enroll':
                if samples and float(norm(np.mean(samples,axis=0))@vec)<.46:
                    self.info('다시 말해 주세요','앞서 등록한 목소리와 다릅니다. 같은 분이 말씀해 주세요.')
                    continue
                samples.append(vec)
                self.accepted=len(samples)
                self.info('잘 들었습니다','한 번 더 말하거나 지금 저장하세요.')
                if self.cancel.wait(.6):
                    return
                a.flush()
                self.models.reset()
                prompt()
                last = time.monotonic()
            elif mode=='live':
                self.ready = False
                self.manual.clear()
                self.session = True
                failed=False
                try:
                    self.run_session(a,owner,manual)
                except Exception as error:
                    if not self.recover(error):
                        raise
                    failed=True
                self.session = False
                if self.cancel.wait(.6):
                    return
                self.models.reset()
                a.flush()
                if failed:
                    self.ready = True
                    hint_at = time.monotonic()
                else:
                    prompt()

    def run_session(self,a,owner,manual=False):
        self.info('바로 실행 중' if manual else '호출 인식 · 실행 중','스카이다이브의 첫 실행에는 시간이 걸릴 수 있습니다.')
        db = Store()
        try:
            g = Guard(db.read(),delay=self.delay)
            if self.cancel.is_set():
                return
            requested=time.monotonic()
            proc=self.idle.take(self.cancel) if self.quick or self.idle.proc else None
            warm=proc is not None
            if not warm:
                proc = win.start(self.cancel,self.info)
            if not proc:
                return
            db.owned_by(proc.create_time())
            trace(('작업표시줄 복귀' if warm else '실행 창 발견')+f' · {time.monotonic()-requested:.3f}초')
            if warm:
                # This entry opens the editor without resuming the last voice session.
                if self.cancel.wait(.09) or not proc.is_running():
                    return
                if win.process_list()!=[proc] or db.read(force=True).newest!=g.baseline:
                    raise RuntimeError("다른 작업이나 창이 나타나 마이크 시작을 보류합니다.")
            activation=win.enable_voice(proc,self.cancel)
            trace('음성 전환 '+str(activation)+f' · {time.monotonic()-requested:.3f}초')
            if warm and activation not in ('마이크 버튼 요청 완료','이미 연결됨','마이크 상태 재확인','다른 음성 사용 중') and win.recording(proc.pid) is not True:
                raise RuntimeError('복귀한 스카이다이브에서 마이크 버튼을 확인하지 못했습니다.')
            # Don't equate a shortcut or UIA request with an active voice session.
            consecutive=0
            for _ in range(134):
                if self.cancel.wait(.045):
                    return
                if not proc.is_running():
                    raise RuntimeError('스카이다이브가 연결 도중 종료됐습니다. ChatGPT에서 음성 설정을 확인하세요.')
                consecutive=consecutive+1 if win.recording(proc.pid) is True else 0
                if consecutive>=2:
                    break
            if consecutive>=2:
                trace(f'실행 요청부터 녹음 확인까지 {time.monotonic()-requested:.3f}초')
                self.info('스카이다이브 연결됨',f'지금 말씀하세요. {self.first_wait:g}초 동안 명령이 없으면 닫습니다.')
                winsound.MessageBeep(winsound.MB_OK)
            else:
                trace('마이크 연결 미확인')
                self.messages.put(('warn','음성 연결 확인 필요','마이크가 켜지지 않았다면 스카이다이브의 음성 버튼을 직접 누르세요.'))
            a.flush()
            self.monitor(proc,db,g,a,owner)
        finally:
            db.close()

    def await_exit(self,proc):
        # Some Store builds remove the windows before finishing process teardown.
        # Only observe the same process. No repeat close, click or termination.
        deadline=time.monotonic()+5
        while not self.cancel.is_set() and time.monotonic()<deadline:
            if not proc.is_running():
                return True
            if self.cancel.wait(.10):
                return False
        return not self.cancel.is_set() and not proc.is_running()

    def verify_owner(self,pid):
        answer=Event()
        self.messages.put(('remaining',pid,answer))
        deadline=time.monotonic()+4.7
        while time.monotonic()<deadline and not self.cancel.is_set():
            if answer.wait(.08):
                return True
        return False

    def close_unused(self,proc,db,g):
        """No command arrived. Ask the app to close normally and never force it."""
        def unused():
            s=db.read(force=True)
            return s.newest<=g.baseline and not s.blocked
        if not unused() or self.cancel.is_set():
            return False
        self.info('명령 없음 · 닫는 중','들린 명령이 없어 스카이다이브를 닫습니다.')
        if self.quick and self.idle.park(proc,unused,self.cancel):
            self.info('작업표시줄 대기 확인','명령이 없어 상단 창과 스카이다이브 마이크를 껐습니다.')
            return True
        if win.close_owned(proc,unused,self.cancel) or (unused() and self.await_exit(proc)):
            self.info('완전 종료 확인','명령이 없어 스카이다이브를 닫았습니다. 다시 부를 수 있습니다.')
            return True
        return False

    def monitor(self,proc,db,g,a,owner):
        follow = Followup()
        next_poll = 0
        last_label = None
        last_good = time.monotonic()
        snap = None
        began = last_good
        self.idle.hidden_since=None
        voice = Presence()
        quiet_from = began      # last sign of a command
        unused_from = began     # start of this wait, for the noise limit
        limit = self.first_wait
        typed = None
        may_close = True
        muted_from = None       # Skydive itself is not recording
        next_mic = 0
        locked = False
        lost_at = None
        next_open = 0
        while not self.cancel.is_set():
            deaf = False
            try:
                if lost_at is not None and time.monotonic()>=next_open:
                    next_open = time.monotonic()+max(3,g.delay+2)
                    a.reopen()
                    self.messages.put(('device',a.devices,''))
                    next_open = 0
                if lost_at is None or not next_open:
                    x = a.frame()
                    if lost_at is not None:
                        lost_at = None
                        quiet_from = unused_from = time.monotonic()
                        last_label = None
                        self.info('마이크 다시 연결됨','작업 상태를 계속 확인합니다.')
                else:
                    deaf = True
            except (AudioInterrupted,OSError,RuntimeError):
                deaf = True
                if lost_at is None:
                    lost_at = time.monotonic()
                    self.info('마이크 다시 연결 중','작업 상태는 계속 확인합니다. 장치 연결을 확인하세요.')
                    last_label = None
                    next_open = lost_at+.4
                elif not next_open:
                    next_open = time.monotonic()+3
            if deaf:
                if self.cancel.wait(.05):
                    return
                follow = Followup()
                x = a if time.monotonic()-lost_at>=5 else None
            self.level = 0 if deaf else a.level
            now = time.monotonic()
            if x is None:
                follow = Followup()
                g.reset_timer()
                next_poll = 0
                quiet_from = now
                if not deaf:
                    continue
            if now>=next_poll:
                next_poll = now+.08
                if not proc.is_running():
                    self.info('직접 종료 확인','잠시 후 다시 호출할 수 있습니다.')
                    return
                try:
                    snap = db.read()
                    last_good = now
                except sqlite3.Error:
                    snap = None
                    if now-last_good>3:
                        raise
                locked = not win.unlocked()
                if (self.quick and now-began>.6 and not self.cancel.is_set()
                        and self.idle.manually_parked(proc,now,snap)):
                    self.info('작업표시줄 복귀 확인','상단 창이 닫혀 다시 호출을 기다립니다.')
                    return
            recent_success = (snap and snap.finished and snap.task>g.baseline
                              and snap.key!=g.retired)
            mine,maybe = False,False
            if locked and snap and (recent_success or snap.newest<=g.baseline):
                # A locked screen cannot be closed safely. Decide again after unlock.
                g.reset_timer()
                quiet_from = unused_from = now
                if last_label!='locked':
                    self.info('화면 잠김 · 종료 대기','잠금을 풀면 상태를 다시 확인하고 닫습니다.')
                    last_label = 'locked'
                continue
            if deaf:
                pass
            elif recent_success:
                mine,maybe = follow.update(now,a,self.models,owner)
            else:
                follow = Followup()
            ready = g.observe(snap,now,mine=mine,candidate=maybe)
            if mine:
                quiet_from = unused_from = now
            if snap is None or snap.blocked or snap.newest>g.baseline:
                quiet_from = unused_from = now
                muted_from = None
            elif may_close:
                if now>=next_mic:
                    next_mic = now+.25
                    if win.recording(proc.pid) is False:
                        if muted_from is None:
                            muted_from = now
                    elif muted_from is not None:
                        muted_from = None
                        quiet_from = unused_from = now
                        if last_label=='muted':
                            self.info('스카이다이브 연결됨',f'지금 말씀하세요. {limit:g}초 동안 명령이 없으면 닫습니다.')
                            last_label = None
                # Skydive stops its own microphone when it needs an answer, such as the
                # weekly limit notice. Leave the window up so the person can read it.
                if muted_from is not None and now-muted_from<max(60,limit):
                    quiet_from = unused_from = now-limit
                    if now-muted_from>=1.5 and last_label!='muted':
                        self.messages.put(('warn','스카이다이브 확인 필요','스카이다이브가 마이크를 껐습니다. 위쪽 창에 사용량 안내나 Continue 버튼이 있는지 확인하세요.'))
                        trace('스카이다이브가 마이크를 끔')
                        last_label = 'muted'
                    continue
                stamp = win.typing_stamp(proc)
                if stamp is not None and typed is not None and stamp!=typed:
                    quiet_from = now
                typed = stamp
                # Background talk alone cannot keep an unused session open forever.
                strict = now-unused_from>max(60,3*limit)
                if not deaf and voice.update(now,a,self.models,owner,strict):
                    quiet_from = now
                if now-quiet_from>=limit:
                    if self.close_unused(proc,db,g):
                        return
                    if self.cancel.is_set():
                        break
                    quiet_from = unused_from = time.monotonic()
                    if db.read(force=True).newest<=g.baseline and win.unlocked():
                        may_close = False
                        last_label = None
                        self.messages.put(('warn','직접 닫아 주세요','명령이 없어 닫으려 했지만 스카이다이브가 닫히지 않았습니다.'))
                    continue
            if ready and not self.cancel.is_set():
                latest = db.read(force=True)
                if not g.confirm(latest):
                    g.reset_timer()
                    next_poll = 0
                    continue
                if self.cancel.is_set():
                    break
                if self.quick and self.idle.park(proc,lambda:g.confirm(db.read(force=True)),self.cancel):
                    self.info('작업표시줄 대기 확인','상단 창과 스카이다이브 마이크가 꺼졌습니다.')
                    return
                closed=win.close_owned(proc,lambda: g.confirm(db.read(force=True)),self.cancel,self.verify_owner)
                if not closed and not self.cancel.is_set() and g.confirm(db.read(force=True)):
                    self.info('종료 확인 중','스카이다이브가 완전히 닫히는지 확인합니다.')
                    closed=self.await_exit(proc)
                if closed:
                    self.info('완전 종료 확인','스카이다이브 프로세스가 종료됐습니다. 잠시 후 다시 호출할 수 있습니다.')
                    return
                if self.cancel.is_set():
                    break
                if not g.confirm(db.read(force=True)):
                    g.reset_timer()
                    next_poll = 0
                    continue
                if not win.unlocked():
                    locked = True
                    continue
                raise RuntimeError('윈도우가 종료 요청을 거부했거나 앱이 계속 실행 중입니다.')
            if g.since is not None:
                label = (('음성 작업 완료' if snap.spoken_end else '작업 성공')+f' · {g.delay:g}초 대기','추가 명령을 말씀하시면 종료를 보류합니다.')
            elif g.wait_for_task:
                label = ('추가 음성 감지','등록된 목소리입니다. 다음 작업의 성공을 기다립니다.')
            elif snap is None:
                label = ('상태 확인 중','완료가 확인되기 전에는 종료하지 않습니다.')
            elif snap.task>g.baseline and snap.reason=='paused':
                label = ('작업 일시정지','자동 종료하지 않습니다. 추가 지시가 없다면 직접 종료하세요.')
            elif snap.task>g.baseline and snap.status=='done' and not snap.finished:
                label = ('완료 여부 확인 필요','성공을 확인하지 못했습니다. 작업이 끝났으면 스카이다이브를 직접 닫아 주세요.')
            elif snap.newest>g.baseline:
                label = ('스카이다이브 작업 중','성공 표시를 기다립니다. 말이 없어도 진행 중에는 종료하지 않습니다.')
            elif now-began>22:
                label = ('첫 작업 확인 대기','작업이 기록되지 않으면 종료되지 않습니다. 마이크와 스카이다이브 상태를 확인하세요.')
                if last_label != label:
                    self.messages.put(('warn',*label))
                    last_label = label
                    continue
            else:
                continue
            if last_label!=label:
                if label[0]=='작업 일시정지':
                    trace(label[0])
                    self.messages.put(('notice',*label))
                else:
                    self.info(*label)
                last_label = label
