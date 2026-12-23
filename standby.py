"""Optional taskbar reuse. A visible, active, unverified or replaced process is never adopted."""
import ctypes as c
from ctypes import wintypes as w
import os
import time
import windows_host as win
from task_watch import Store

win.USER.IsIconic.argtypes=[w.HWND]
win.USER.GetClassNameW.argtypes=[w.HWND,w.LPWSTR,c.c_int]

def only_taskbar(p):
    windows=win.top_windows(p)
    if len(windows)!=1 or not win.USER.IsIconic(windows[0]):
        return False
    buf=c.create_unicode_buffer(180)
    return bool(win.USER.GetClassNameW(windows[0],buf,len(buf))
                and buf.value.startswith("OpenAI.Skydive.Taskbar."))

def trusted(p):
    return (p.is_running() and win.legitimate(p) and win.package_parent(p)
            and win.session_id(p.pid)==win.session_id(os.getpid()) and win.unlocked())

def quiet(p):
    return (trusted(p) and only_taskbar(p) and win.mic_in_use() is not True
            and win.recording(p.pid) is False)

class Standby:
    def __init__(self):
        self.proc=None
        self.db=None
        self.snapshot=None
        self.paused=False
        self.next_check=0.
        self.hidden_since=None

    def attach(self,found):
        if len(found)!=1 or not quiet(found[0]):
            raise RuntimeError("작업표시줄에만 남아 있는 대기 상태가 아닙니다. 열린 작업은 건드리지 않았습니다.")
        self.forget()
        self.db=Store()
        self.db.owned_by(found[0].create_time())
        self.snapshot=self.db.read()
        if self.snapshot.blocked:
            self.forget()
            raise RuntimeError("진행 중인 작업이나 확인 요청이 있어 연결을 보류했습니다.")
        self.proc=found[0]
        self.next_check=time.monotonic()+.75

    def intact(self):
        return (self.proc is not None and quiet(self.proc)
                and self.db.read(force=True)==self.snapshot)

    def poll(self,now):
        if not self.proc or now<self.next_check:
            return None if self.paused else True
        self.next_check=now+.75
        if not self.proc.is_running():
            self.forget()
            return False
        if self.paused:
            if not self.manually_parked(self.proc,now,self.db.read(force=True)):
                return None
        elif not self.intact():
            # Never restore or close a session the user opened independently.
            self.paused=True
            self.hidden_since=None
            return None
        return True

    def take(self,cancel):
        if self.paused:
            raise RuntimeError('직접 열린 스카이다이브는 조작하지 않습니다.')
        if not self.proc:
            found=win.process_list()
            if not found:
                return None
            self.attach(found)
        try:
            p=self.proc
            if not p.is_running():
                return None
            if (cancel.is_set() or not self.intact() or win.process_list()!=[p]
                    or win.idle_action(6,p,cancel)!=0):
                raise RuntimeError("작업표시줄에 있는 같은 창인지 확인할 수 없습니다.")
            # A normal Windows activation reopens a clean input bar on the same
            # running process. Never follow the temporary activation broker.
            if (cancel.is_set() or not self.intact() or win.process_list()!=[p]
                    or not win._open_registered(cancel,lambda *args:None)):
                raise RuntimeError("작업표시줄의 스카이다이브를 활성화하지 못했습니다.")
            began=time.monotonic()
            while not cancel.wait(.035) and time.monotonic()-began<5:
                if not trusted(p) or self.db.read(force=True)!=self.snapshot:
                    break
                if not any(not win.USER.IsIconic(h) for h in win.top_windows(p)):
                    continue
                if win.process_list()!=[p]:
                    continue
                if not cancel.is_set() and trusted(p):
                    return p
            raise RuntimeError("기존 스카이다이브를 다시 열지 못했습니다. 작업표시줄에서 확인하세요.")
        finally:
            self.forget()

    def manually_parked(self,p,now,snap):
        # A user may minimize even before a first task or after a pause.
        # Never send a close or infer a success from this observation.
        if snap is None or snap.blocked or not only_taskbar(p) or not quiet(p):
            self.hidden_since=None
            return False
        if self.hidden_since is None:
            self.hidden_since=now
        if now-self.hidden_since<.55:
            return False
        if win.process_list()!=[p]:
            self.hidden_since=None
            return False
        self.attach([p])
        return True

    def park(self,p,confirm,cancel):
        if cancel.is_set() or not trusted(p) or not confirm() or cancel.is_set():
            return False
        if win.idle_action(5,p,cancel)!=0:
            return False
        deadline=time.monotonic()+2.5
        consecutive=0
        while time.monotonic()<deadline and not cancel.wait(.07):
            if not p.is_running():
                return False
            if not confirm():
                return False
            consecutive=consecutive+1 if quiet(p) else 0
            if consecutive>=3:
                self.attach([p])
                if not confirm():
                    self.forget()
                    return False
                return True
        return False

    def forget(self):
        self.paused=False
        self.hidden_since=None
        self.proc=None
        if self.db is not None:
            self.db.close()
            self.db=None
