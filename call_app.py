"""Windows desktop entry. Starts with both audio streams off."""
import ctypes
import sys
import time
import tkinter as tk
from tkinter import messagebox, simpledialog
import wake_slots as slots
from pathlib import Path
from queue import Empty
import threading

import windows_host as win
from control import Controller
from task_watch import Store

from client_ui import Surface, reveal_existing
import login_start


def devices_ready():
    db=None
    try:
        db=Store()
        db.read()
        return True
    except Exception:
        return False
    finally:
        if db: db.close()


class App(Surface):
    def __init__(self, root,desktop=False):
        self.root = root
        self.logic = Controller()
        self.mode = None
        self.pending_slot=None
        self.resume=False
        self.closing=False
        self.ready = devices_ready()
        self.log=[]
        self.setup_ui(root,desktop)

    def edit_slot(self,i):
        if self.mode=='live' and self.logic.ready and not self.logic.session and self.pending_slot is None:
            self.resume=True
            self.pending_slot=i
            self.logic.cancel.set()
            return
        if self.mode or self.closing:
            return
        try:
            current=slots.read(i)
        except RuntimeError:
            current=None
        value=simpledialog.askstring(f'{i+1}번 호출어 등록',
                '원하는 호출어를 입력하고 확인을 누르세요.\n원하는 만큼 한 번씩 말하고 ‘저장하고 끝내기’를 누르세요.\n음성 원본은 저장하지 않습니다.',
                initialvalue=current[0] if current else slots.DEFAULT[i],parent=self.root)
        if value:
            value=' '.join(value.split())
            others=[]
            for n in range(3):
                if n==i:
                    continue
                try:
                    data=slots.read(n)
                except RuntimeError:
                    data=None
                others.append((data[0] if data else slots.DEFAULT[n]).replace(' ','').casefold())
            if not 2<=len(value.replace(' ',''))<=9 or not value.replace(' ','').isalnum() or len(value)>12:
                messagebox.showwarning('호출어 확인','한글, 영문, 숫자로 2~9자를 입력하세요. 네 글자 안팎을 권합니다.')
            elif value.replace(' ','').casefold() in others:
                messagebox.showwarning('중복 호출어','다른 버튼에 있는 호출어입니다.')
            else:
                self.begin((i,value))
                return
        if self.resume:
            self.resume=False
            self.root.after(200,lambda:self.begin('live'))

    def choose_mode(self):
        if self.logic.session:
            self.taskbar.set(self.logic.quick)
            return
        self.logic.quick=self.taskbar.get()
        try:
            win.LOCATION.mkdir(parents=True,exist_ok=True)
            setting=win.LOCATION/'taskbar-mode'
            if self.logic.quick:
                setting.write_text("2",encoding="ascii")
            else:
                setting.unlink(missing_ok=True)
        except OSError:
            self.show('선택한 설정은 이번에만 적용됩니다','설정 파일 저장에 실패했습니다.')
            return
        self.show('② 작업표시줄 대기' if self.logic.quick else '① 완전 종료',
                  '작업 후 마이크와 상단 창을 닫고 같은 앱을 재사용합니다.' if self.logic.quick else
                  '다음 작업이 끝나면 프로그램까지 종료합니다.')

    def begin(self,mode):
        if self.closing: return
        if mode=='direct' and self.mode and self.logic.ready:
            self.logic.manual.set()
            return
        if self.mode: return
        self.ready=devices_ready()
        self.logic.quick=self.taskbar.get()
        self.mode='live' if mode=='direct' else mode
        self.buttons()
        self.logic.start(mode)

    def stop(self):
        self.resume=False
        self.pending_slot=None
        self.logic.cancel.set()
        self.show('감지 중지','열려 있는 스카이다이브는 직접 닫아 주세요. 진행 중인 일을 중단하지 않습니다.')

    def clear(self):
        if self.mode:
            return messagebox.showinfo('등록 정보','감지를 중지한 후 지울 수 있습니다.')
        if (win.PROFILE.exists() or win.PROFILE.with_suffix('.new').exists() or any(slots.path(i).exists() for i in range(3))) and messagebox.askyesno('목소리 등록 해제','기본 목소리와 세 버튼에 등록한 모든 호출어 및 목소리 특징을 삭제할까요?'):
            try:
                win.clear_profile()
            except OSError:
                return messagebox.showwarning('목소리 등록 해제','파일을 지우지 못했습니다. 다시 시도하세요.')
            self.buttons()
            self.show('등록 해제 완료','다시 사용하려면 목소리를 등록하세요.')

    def leave(self):
        if self.closing:return
        if self.logic.session:self.reveal()
        if self.logic.session and not messagebox.askokcancel('도우미 종료','스카이다이브가 열려 있으면 직접 종료해야 합니다. 도우미를 닫을까요?'):
            return
        self.logic.cancel.set()
        self.closing=True
        self.root.withdraw()
        self.wait_shutdown()

    def wait_shutdown(self):
        if self.logic.worker and self.logic.worker.is_alive():
            self.root.after(80,self.wait_shutdown)
        else:
            self.cleanup()
            self.root.destroy()

    def tick(self):
        try:
            while True:
                kind,t,d=self.logic.messages.get_nowait()
                if kind=='remaining' and not self.logic.cancel.is_set():
                    self.reveal()
                    popup=tk.Toplevel(self.root)
                    popup.title('남아 있는 스카이다이브 확인')
                    popup.attributes('-topmost',True)
                    tk.Label(popup,text=f'스카이다이브({t})가 아직 남아 있습니다.\n이번에 도우미로 연 앱이 맞을 때만 4초 내에 눌러 주세요.\n저장하지 않은 기록은 사라질 수 있습니다.',padx=22,pady=12).pack()
                    tk.Button(popup,text='도우미로 연 앱이 맞습니다 · 강제 종료',
                              command=lambda a=d,p=popup:(a.set(),p.destroy())).pack(pady=8)
                    popup.after(4100,popup.destroy)
                elif kind=='device':
                    self.device=t
                elif kind=='end':
                    if self.logic.cancel.is_set() and (isinstance(t,tuple) or t=='enroll'):
                        self.show('등록 취소','기존 등록을 그대로 유지했습니다.')
                    self.mode=None
                    self.buttons()
                    self.device='감지 중지 상태입니다.'
                    if self.pending_slot is not None and not self.closing:
                        index=self.pending_slot
                        self.pending_slot=None
                        self.root.after(120,lambda i=index:self.edit_slot(i))
                    elif isinstance(t,tuple) and self.resume and not self.closing:
                        self.resume=False
                        self.root.after(650,lambda:self.begin('live'))
                    elif self.logic.cancel.is_set() and t!='enroll' and not isinstance(t,tuple):
                        self.show('감지 중지','진행 중인 스카이다이브가 있다면 직접 종료하세요.')
                else:
                    if self.logic.cancel.is_set() and kind!='error':
                        continue
                    self.show(t,d)
                    if kind in ('error','warn'):
                        self.root.deiconify()
                        self.root.bell()
                    if kind=='notice':
                        # A tray message does not take focus away from the paused task.
                        self.root.bell()
                        self.notify(t,d)
                    if kind=='error':
                        self.root.after(5,lambda msg=d:messagebox.showwarning('자동 실행 중지',msg,parent=self.root))
        except Empty:
            pass
        self.background_tick()
        self.paint()
        self.root.after(70,self.tick)


def check():
    from listener import Models
    import pystray._win32
    m=Models()
    assert m.sv.dim==192
    import subprocess
    assert subprocess.run([str(win.BUTTON),'--check'],creationflags=subprocess.CREATE_NO_WINDOW,timeout=5).returncode==0
    from voice_bridge import BUTTON, EXPECTED
    import hashlib
    assert hashlib.sha256(BUTTON.read_bytes()).hexdigest()==EXPECTED
    if getattr(sys,'frozen',False):
        from voice_bridge import Bridge
        from threading import Event
        bridge=Bridge(Event(),test_only=True)
        bridge.close()
    assert win.protect(win.protect(b'check'),True)==b'check'
    if win.PROFILE.exists():
        assert win.owner().size == m.sv.dim
    r=tk.Tk()
    a=App(r)
    r.update_idletasks()
    print('UI',r.winfo_reqwidth(),r.winfo_reqheight(),'screen',r.winfo_screenwidth(),r.winfo_screenheight(),flush=True)
    r.destroy()


if __name__=='__main__':
    ctypes.windll.user32.SetProcessDPIAware()
    if sys.argv[1:]==['--check-installed']:
        from threading import Event
        from voice_bridge import installed,Bridge
        if not installed():
            sys.exit(10)
        try:
            b=Bridge(Event())
            b.close()
        except Exception as error:
            win.LOCATION.mkdir(parents=True,exist_ok=True)
            (win.LOCATION/'setup-error.txt').write_text(str(error),encoding='utf8')
            sys.exit(11)
        sys.exit(0)
    if '--check' in sys.argv:
        # Offline smoke test. No microphone, speaker capture, app launch or messages.
        check()
    else:
        login=sys.argv[1:]==['--login']
        if login:
            try:
                if not login_start.enabled():sys.exit(0)
            except (OSError,ValueError):
                sys.exit(0)
        mutex=win.single_instance()
        if mutex:
            root=tk.Tk()
            if login:root.withdraw()
            app=App(root,desktop=True)
            if login:root.after(1800,app.on_login)
            if sys.argv[1:]==['--listen-taskbar']:
                app.taskbar.set(True)
                app.choose_mode()
            if sys.argv[1:] in (['--listen-taskbar'],['--listen']):
                root.after(500,lambda:app.begin('live'))
            root.mainloop()
        elif not login:
            reveal_existing()
