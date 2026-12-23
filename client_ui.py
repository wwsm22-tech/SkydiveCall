"""Small Tk surface. Only the Tk thread may change the UI or start a session."""
import ctypes as c
from ctypes import wintypes as w
from queue import Queue, Empty
import time
import threading
import tkinter as tk
from tkinter import messagebox,simpledialog
from PIL import ImageTk, Image,ImageDraw
from design import View,Page,NAMES,SIZES,COLORS
import login_start
import windows_host as win
import wake_slots as slots
import voice_bridge

K=win.KERNEL
K.CreateEventW.argtypes=[c.c_void_p,w.BOOL,w.BOOL,w.LPCWSTR]
K.CreateEventW.restype=w.HANDLE
K.SetEvent.argtypes=[w.HANDLE]
K.WaitForSingleObject.argtypes=[w.HANDLE,w.DWORD]
K.CloseHandle.argtypes=[w.HANDLE]
def event():
    return K.CreateEventW(None,False,False,r'Local\SkydiveCallKR.Show.v1')
def reveal_existing():
    h=event()
    if h:
        K.SetEvent(h)
        K.CloseHandle(h)

def logo():
    im=Image.new('RGBA',(64,64))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((0,0,63,63),16,fill='#1d5ec4')
    d.polygon([(8,25),(54,10),(36,54),(28,35)],fill='white')
    d.line([(26,36),(47,16)],'#1d5ec4',3)
    return im

class Tray:
    def __init__(self):
        self.cmd=Queue()
        self.active=threading.Event()
        self.quitting=threading.Event()
        self.icon=None
        self.thread=threading.Thread(target=self.run,daemon=True)
        self.thread.start()
    def run(self):
        try:
            import pystray
            def item(label,cmd,default=False):
                return pystray.MenuItem(label,lambda icon,it:self.cmd.put(cmd),default=default)
            menu=pystray.Menu(item('도우미 열기','open',True),item('음성 호출 켜기','live'),
                              item('감지 중지','stop'),pystray.Menu.SEPARATOR,item('도우미 완전 종료','quit'))
            self.icon=pystray.Icon('SkydiveCallKR',logo(),'스카이다이브 호출 도우미',menu)
            def setup(icon):
                icon.visible=True
                self.active.set()
                if self.quitting.is_set():icon.stop()
            self.icon.run(setup)
        except Exception:
            self.cmd.put('open')
        finally:
            self.active.clear()
    def close(self):
        self.quitting.set()
        if self.active.is_set():self.icon.stop()
        self.thread.join(timeout=1.0)

PREF=win.LOCATION/'design.txt'
def preference():
    try:
        n=int(PREF.read_text(encoding='ascii'))
        if n in range(5):return n
    except (ValueError,OSError):pass
    return 1

DELAY=win.LOCATION/'wait-seconds.txt'
def seconds(value):
    from decimal import Decimal,InvalidOperation
    try:
        d=Decimal(str(value).strip())
        if d.is_finite() and Decimal('0.1')<=d<=86400 and d*10==int(d*10):
            return float(d)
    except (InvalidOperation,ValueError,OverflowError):pass
    raise ValueError('0.1초부터 86400초 사이로 입력하세요. 소수 첫째 자리까지 쓸 수 있습니다.')

def read_delay():
    try:return seconds(DELAY.read_text(encoding='ascii'))
    except (ValueError,OSError):return 1.0

FIRST=win.LOCATION/'first-wait-seconds.txt'
FIRST_MIN=10.0
def first_seconds(value):
    try:n=seconds(value)
    except ValueError:n=0
    if n<FIRST_MIN:raise ValueError('10초부터 86400초 사이로 입력하세요. 10초보다 짧게는 바꿀 수 없습니다.')
    return n

def read_first_wait():
    try:return first_seconds(FIRST.read_text(encoding='ascii'))
    except (ValueError,OSError):return FIRST_MIN

TIPS={
    'timer':'작업이 완료된 뒤 다음 명령을 기다리는 시간입니다.',
    'direct':'호출어를 생략하고 스카이다이브 마이크를 켭니다.',
    'live':'이 PC에서 내 호출어를 기다립니다. X로 숨겨도 계속됩니다.',
    'stop':'도우미만 멈춥니다. 진행 중인 스카이다이브는 그대로 둡니다.',
    'auto':'로그인하면 도우미가 함께 켜집니다. 다시 누르면 해제됩니다.',
    'mode0':'작업 완료 후 스카이다이브를 끕니다. 다음 호출 때 새로 엽니다.',
    'mode1':'작업 완료 후 마이크를 끄고 앱을 남겨 빠르게 다시 엽니다.',
    'theme':'다섯 가지 화면 중 원하는 디자인을 고르세요.',
    'more':'기본 목소리 변경, 창 숨기기, 도우미 완전 종료',
    'help':'첫 사용 방법과 마이크 안내를 확인하세요.',
    'detail':'여기를 누르면 자세한 상태 설명과 최근 기록이 보입니다.',
    'enroll':'원하는 만큼 말하고 저장하세요. 음성 원본은 남기지 않습니다.'}

HELP=[
('1    내 목소리 등록','한 번씩 말하고 인식 횟수를 확인하세요. 충분하면 ‘저장하고 끝내기’를 누르세요. 5회를 권하지만 한 번부터 저장할 수 있습니다. 호출어 버튼마다 다른 말을 정할 수 있습니다.'),
('2    불러서 시작하기','‘음성 호출 켜기’를 누르고 원하는 호출어를 하나만 말하세요. 연결음이 들리면 “계산기 열어 줘”처럼 명령하세요. ‘바로 실행’은 호출어를 건너뜁니다.'),
('3    작업이 끝나면','‘추가 명령 대기’ 옆 시간을 눌러 바꿀 수 있습니다. 작업 완료 후 설정한 시간 안에 추가 지시가 없으면 선택한 방식으로 닫습니다. ‘완전 종료’는 앱까지 끄고, ‘작업표시줄 대기’는 마이크를 끈 뒤 다음 호출에 앱을 다시 씁니다. 일시정지나 확인 요청 중에는 직접 확인하세요. 연결 후 명령이 없으면 10초 뒤 닫습니다. 설정에서 더 길게 바꿀 수 있습니다.'),
('4    창 닫기와 완전 종료','X는 창만 숨깁니다. 시계 옆 종이비행기 아이콘을 누르면 다시 열립니다. 오른쪽 클릭 → 도우미 완전 종료로 끝내세요. 감지 중지나 도우미 종료만으로 이미 진행 중인 스카이다이브 작업은 닫히지 않습니다.'),
('마이크와 개인정보','호출 대기 중에는 도우미가 이 PC에서 마이크와 재생음을 비교합니다. 등록 특징은 암호화해 저장합니다. 연결 후에는 스카이다이브에 화면과 음성이 공유될 수 있고 한도가 사용됩니다.')]

class Surface:
    def setup_ui(self,root,desktop):
        self.theme=preference()
        self.fixed=voice_bridge.installed()
        self.logic.delay=read_delay()
        self.logic.first_wait=read_first_wait()
        self.signin=False
        try:self.signin=login_start.enabled()
        except (OSError,ValueError):pass
        self.device='감지 중지 상태입니다.'
        self.note=''; self.headline=''
        self.last_view=None
        self.hover=None;self.selected=None;self.down=None
        self.names=[];self.registered=[];self.known=False
        self.tray=Tray() if desktop else None
        self.signal=event() if desktop else None
        self.taskbar=tk.BooleanVar(value=(win.LOCATION/'taskbar-mode').is_file())
        self.logic.quick=self.taskbar.get()
        self.mark=ImageTk.PhotoImage(logo())
        root.iconphoto(True,self.mark)
        root.title('스카이다이브 호출 도우미  1.5.3'+('' if self.fixed else ' 휴대용'))
        root.resizable(False,False)
        root.protocol('WM_DELETE_WINDOW',self.hide)
        self.canvas=tk.Canvas(root,highlightthickness=0,bd=0,takefocus=1)
        self.canvas.pack(fill='both',expand=True)
        self.canvas.bind('<Button-1>',self.press)
        self.canvas.bind('<ButtonRelease-1>',self.click)
        self.canvas.bind('<Motion>',self.over)
        self.canvas.bind('<Leave>',lambda e:self.focusmark(None))
        root.bind('<Tab>',lambda e:self.step(-1 if e.state&1 else 1))
        root.bind('<Return>',lambda e:self.action(self.selected))
        root.bind('<space>',lambda e:self.action(self.selected))
        root.bind('<F1>',lambda e:self.help())
        root.bind('<Escape>',lambda e:self.hide())
        root.bind('<Control-q>',lambda e:self.leave())
        self.buttons()
        if self.known:self.show('음성 호출 꺼짐','‘음성 호출 켜기’를 누르고 호출어를 말하세요.')
        else:self.show('목소리를 등록하세요','목소리를 등록한 뒤 호출어로 불러 보세요.')
        self.tick()

    def buttons(self):
        self.known=win.PROFILE.exists()
        self.names=[];self.registered=[];self.counts=[]
        for i in range(3):
            try:s=slots.read(i)
            except RuntimeError:s=None
            self.names.append(s[0] if s else slots.DEFAULT[i])
            self.registered.append(bool(s))
            self.counts.append(len(s[1]) if s else 0)
    def show(self,title,detail):
        self.headline=title;self.note=detail
        if (self.mode=='enroll' or isinstance(self.mode,tuple)) and title in ('목소리 등록 완료','다시 시도'):
            self.reveal()
        self.log.append(time.strftime('%H:%M:%S')+'    '+title)
        self.log=self.log[-12:]

    def state(self):
        idle=bool(self.mode=='live' and self.logic.ready and not self.logic.session and not self.logic.cancel.is_set())
        title=self.headline
        text=self.note
        if idle and (title.startswith('작업표시줄 대기') or title in ('호출어 대기 중','호출 대기 중','① 완전 종료','② 작업표시줄 대기')):
            title='호출 대기 중'
            text='“'+self.names[0]+'”라고 부르고 연결음 뒤에 말씀하세요.'
        if not self.known and not self.mode and not self.headline.startswith('확인'):
            title='목소리를 등록하세요'
            text='아래 ‘목소리 등록’을 누르고 안내에 따라 말하세요.'
        if not self.mode:status='도우미 감지 꺼짐'
        elif self.logic.session:status='스카이다이브 연결 상태 확인 중' if title!='스카이다이브 연결됨' else '스카이다이브 마이크 켜짐'
        elif idle and self.logic.idle.proc and not self.logic.idle.paused:status='도우미만 듣는 중  ·  스카이다이브 마이크 꺼짐'
        elif idle:status='도우미가 호출어를 듣고 있습니다'
        elif self.logic.idle.paused:status='자동 조작 보류 중'
        else:status='도우미 작동 중'
        if not self.ready:status='먼저 ChatGPT에서 스카이다이브를 설정하세요'
        elif not self.mode:status='연결 시 음성과 화면이 OpenAI에 공유될 수 있습니다.'
        training=(self.mode[1] if isinstance(self.mode,tuple) else ('스카이다이브' if self.mode=='enroll' else ''))
        if training:
            status='등록 중'
            if title.endswith('등록 중'):
                title='지금 말씀하세요'
                text='한 번씩 또렷하게 말하고 인식 횟수를 확인하세요.'
            if self.logic.finish.is_set():title,text='저장 중','잠시 기다려 주세요.'
        return View(self.theme,title,text,idle,bool(self.mode),self.known,not self.mode or idle,
                    self.taskbar.get(),self.signin,tuple(self.names),tuple(self.registered),status,
                    '필요' in title or '오류' in title or '보류' in title,
                    self.logic.delay,training,self.logic.accepted,self.logic.finish.is_set() or self.logic.cancel.is_set(),
                    '도우미만 켜고 호출을 기다립니다.' if self.fixed else '로그인 후 직접 감지를 켜세요.')

    def paint(self):
        v=self.state()
        if v!=self.last_view:
            self.page=p=Page(v).render()
            self.scale=min(self.root.winfo_fpixels('1i')/96,
                           (self.root.winfo_screenheight()-98)/p.h,
                           (self.root.winfo_screenwidth()-26)/p.w)
            z=self.scale
            dims=(round(z*p.w),round(z*p.h))
            self.canvas.config(width=dims[0],height=dims[1],bg=p.bg)
            self.background=ImageTk.PhotoImage(p.im.resize(dims,Image.Resampling.LANCZOS))
            self.canvas.delete('all')
            self.canvas.create_image(0,0,anchor='nw',image=self.background)
            self.levelbar=self.canvas.create_rectangle(0,0,0,0,fill=p.ac,outline='')
            self.hover=None
            if self.selected not in p.hit:self.selected=None
            self.last_view=v
            self.focusmark(self.selected)
        x,y,width,_=self.page.meter
        z=self.scale
        self.canvas.coords(self.levelbar,x*z,y*z,(x+width*self.logic.level/100)*z,(y+4)*z)

    def at(self,e):
        x,y=e.x/self.scale,e.y/self.scale
        return next((key for key,(l,t,wid,h) in self.page.hit.items() if l<=x<l+wid and t<=y<t+h),None)
    def focusmark(self,key):
        self.canvas.delete('mark')
        self.hover=key
        self.canvas.config(cursor='hand2' if key else '')
        if key in self.page.hit:
            x,y,wid,h=self.page.hit[key]; z=self.scale
            tip=TIPS.get(key)
            if key.startswith('slot'):
                i=int(key[-1])
                tip=('기존 '+str(self.counts[i])+'회 등록  ·  ' if self.counts[i] else '')+'이름을 정하고 원하는 만큼 말한 뒤 저장하세요.'
            if tip and 'log' in self.page.hit:
                p=self.page
                x1,y1,ww,hh=p.hit['log']
                right=x1+ww
                left=365 if self.theme==2 else 20
                self.canvas.create_rectangle(left*z,y1*z,right*z,(y1+hh)*z,fill=p.bg,outline='',tags='mark')
                self.canvas.create_text((left+4)*z,(y1+hh/2)*z,text=tip,font=('맑은 고딕',-round(14*z)),anchor='w',
                    width=(right-left-4)*z,fill=p.ink,tags='mark')
            self.canvas.create_line((x+9)*z,(y+h-2)*z,(x+wid-9)*z,(y+h-2)*z,
                                    width=max(2,round(2*z)),fill=self.page.ac,tags='mark')
    def step(self,d):
        keys=list(self.page.hit)
        i=keys.index(self.selected) if self.selected in keys else (-1 if d>0 else 0)
        self.selected=keys[(i+d)%len(keys)]
        self.focusmark(self.selected)
        return 'break'
    def press(self,e):self.down=self.at(e)
    def click(self,e):
        k=self.at(e)
        if k and self.down==k:
            self.down=None;self.selected=None
            self.action(k)
    def over(self,e):
        k=self.at(e)
        if k!=self.hover:self.focusmark(k)
    def change(self,i):
        self.theme=i
        self.paint()
        self.root.update_idletasks()
        try:
            PREF.parent.mkdir(exist_ok=True,parents=True)
            PREF.write_text(str(i),encoding='ascii')
        except OSError:messagebox.showwarning('디자인','이번 실행에만 적용합니다.')
        x=self.root.winfo_x();y=self.root.winfo_y()
        if x+self.root.winfo_width()>self.root.winfo_screenwidth() or y+self.root.winfo_height()>self.root.winfo_screenheight()-50:
            self.root.geometry('+30+30')
    def popup_menu(self,key,items):
        m=tk.Menu(self.root,tearoff=False,font=('맑은 고딕',11))
        for label,cmd in items:
            if cmd:m.add_command(label=label,command=cmd)
            else:m.add_separator()
        x,y,wid,h=self.page.hit[key]
        try:m.tk_popup(self.root.winfo_rootx()+round((x-80)*self.scale),self.root.winfo_rooty()+round((y+h)*self.scale))
        finally:m.grab_release()
    def action(self,k):
        if not k or self.closing or k not in self.page.hit:return
        if k=='theme':
            self.popup_menu(k,[(('✓  ' if i==self.theme else '     ')+str(i+1)+'   '+n,lambda i=i:self.change(i)) for i,n in enumerate(NAMES)])
        elif k=='more':
            self.popup_menu(k,[('장치와 최근 기록',self.history),('기본 목소리 다시 등록' if self.known else '목소리 등록',self.enroll),
                               ('등록 정보 지우기',self.clear),('',None),
                               (f'명령 없으면 닫기    {self.logic.first_wait:g}초',lambda:self.root.after(20,self.first_menu)),('사용 방법    F1',self.help),
                               ('창 숨기기    Esc',self.hide),('도우미 완전 종료    Ctrl+Q',self.leave)])
        elif k=='help':self.help()
        elif k=='auto':self.toggle_login()
        elif k=='timer':
            choices=[(f'{s}초',lambda s=s:self.set_delay(s)) for s in (1,2,3,5,10,30)]
            self.popup_menu(k,choices+[('직접 입력…',lambda:self.set_delay(None))])
        elif k=='finish':self.logic.finish_enrollment()
        elif k=='cancel':
            self.logic.cancel.set()
            self.show('등록 취소','저장하지 않았습니다. 기존 등록을 유지합니다.')
        elif k=='stop':self.stop()
        elif k=='enroll':self.enroll()
        elif k in ('log','detail'):self.history()
        elif k in ('live','direct'):self.begin(k)
        elif k.startswith('slot'):self.edit_slot(int(k[-1]))
        elif k.startswith('mode'):
            self.taskbar.set(k[-1]=='1')
            self.choose_mode()
        self.paint()
    def enroll(self):
        if self.mode:
            messagebox.showinfo('목소리 등록','감지 중지를 누른 뒤 등록하세요.')
        else:self.begin('enroll')

    def set_delay(self,value):
        if value is None:
            value=simpledialog.askstring('추가 명령 대기 시간','작업 완료 후 몇 초 기다릴까요?\n예를 들어 2.5를 입력하면 2.5초 동안 기다립니다.',initialvalue=f'{self.logic.delay:g}',parent=self.root)
            if value is None:return
        try:
            delay=seconds(value)
            DELAY.parent.mkdir(parents=True,exist_ok=True)
            tmp=DELAY.with_suffix('.tmp')
            tmp.write_text(str(delay),encoding='ascii')
            tmp.replace(DELAY)
            self.logic.delay=delay
            if self.logic.session:messagebox.showinfo('시간 변경','다음 작업부터 적용합니다.',parent=self.root)
        except (OSError,ValueError) as exc:messagebox.showwarning('시간을 저장하지 못했습니다',str(exc),parent=self.root)
    def first_menu(self):
        choices=[(('✓  ' if s==self.logic.first_wait else '     ')+f'{s}초',lambda s=s:self.set_first_wait(s)) for s in (10,20,30,60,120)]
        self.popup_menu('more',choices+[('     직접 입력…',lambda:self.set_first_wait(None))])
    def set_first_wait(self,value):
        if value is None:
            value=simpledialog.askstring('명령 없으면 닫기','스카이다이브가 열린 뒤 명령이 없을 때 몇 초 후 닫을까요?\n10초보다 길게만 정할 수 있습니다. 말하는 동안에는 닫지 않습니다.',initialvalue=f'{self.logic.first_wait:g}',parent=self.root)
            if value is None:return
        try:
            wait=first_seconds(value)
            FIRST.parent.mkdir(parents=True,exist_ok=True)
            tmp=FIRST.with_suffix('.tmp')
            tmp.write_text(str(wait),encoding='ascii')
            tmp.replace(FIRST)
            self.logic.first_wait=wait
            if self.logic.session:messagebox.showinfo('시간 변경','다음 호출부터 적용합니다.',parent=self.root)
        except (OSError,ValueError) as exc:messagebox.showwarning('시간을 저장하지 못했습니다',str(exc),parent=self.root)
    def notify(self,title,detail):
        if self.tray and self.tray.active.is_set():
            try:self.tray.icon.notify(detail,title)
            except Exception:pass
    def toggle_login(self):
        enabling=not self.signin
        if enabling and not messagebox.askyesno('Windows 로그인 시 자동 시작',
                ('로그인하면 도우미를 시계 옆에서 시작할까요?\n\n목소리가 등록되어 있으면 이 PC에서 마이크와 재생 소리로 호출을 기다립니다. 스카이다이브는 호출할 때만 열립니다.' if self.fixed else
                 '로그인하면 도우미 창을 열까요?\n\n음성 호출은 직접 켜 주세요. Windows가 전용 프로그램 실행 승인을 요청할 수 있습니다.')+'\n\n이 스위치를 다시 누르면 자동 시작이 해제됩니다.',parent=self.root):
            return
        try:
            login_start.set_enabled(enabling)
            self.signin=login_start.enabled()
        except (OSError,ValueError) as ex:
            messagebox.showwarning('자동 시작을 바꾸지 못했습니다',str(ex),parent=self.root)

    def guide(self,title,groups):
        p=self.page
        panel=tk.Toplevel(self.root)
        panel.title(title)
        panel.configure(bg=p.bg)
        panel.transient(self.root)
        panel.resizable(False,False)
        k=self.scale
        for name,desc in groups:
            tk.Label(panel,text=name,font=('맑은 고딕',11,'bold'),bg=p.bg,fg=p.ac,anchor='w').pack(fill='x',padx=24,pady=(11,1))
            tk.Label(panel,text=desc,font=('맑은 고딕',10),bg=p.bg,fg=p.ink,anchor='w',wraplength=round(520*k),justify='left').pack(fill='x',padx=24)
        tk.Button(panel,text='닫기',bg=p.ac,fg=p.on,relief='flat',padx=22,pady=5,command=panel.destroy,font=('맑은 고딕',10,'bold')).pack(pady=12)
        panel.bind('<Escape>',lambda e:panel.destroy())
        panel.update_idletasks()
        panel.geometry('+%d+%d'%(max(0,(panel.winfo_screenwidth()-panel.winfo_width())//2),max(0,(panel.winfo_screenheight()-panel.winfo_height()-30)//2)))
        panel.grab_set()
    def history(self):
        self.guide('장치와 기록',[('현재 상태',self.headline+'\n'+self.note),
          ('입력과 출력 장치',self.device),('최근 기록','\n'.join(reversed(self.log[-7:]))),
          ('등록 상태','기본 목소리 '+('등록 완료' if self.known else '미등록')+'   ·   호출어 '+str(sum(self.registered))+'개 등록\n'+'     '.join(n+' '+str(k)+'회' for n,k in zip(self.names,self.counts)))])
    def help(self):self.guide('스카이다이브 호출 도우미 사용 방법',HELP)

    def reveal(self):
        if self.closing:return
        self.root.deiconify()
        self.root.lift()
        self.canvas.focus_set()
    def hide(self):
        if self.closing:return
        if self.tray and self.tray.active.is_set():
            self.root.withdraw()
        else:self.root.iconify()
    def on_login(self):
        if self.closing:return
        if self.mode or not self.known or not voice_bridge.installed() or not self.ready:
            self.reveal()
            return
        self.begin('live')
        self.hide()
    def background_tick(self):
        if self.signal and K.WaitForSingleObject(self.signal,0)==0:self.reveal()
        if self.tray:
            if self.tray.active.is_set():
                title='스카이다이브 도우미 · '+('등록 중' if isinstance(self.mode,tuple) or self.mode=='enroll' else '감지 꺼짐' if not self.mode else '작업 중' if self.logic.session else '호출 대기' if self.logic.ready else '준비 중')
                try:
                    if self.tray.icon.title!=title:self.tray.icon.title=title
                except OSError:pass
            while True:
                try:cmd=self.tray.cmd.get_nowait()
                except Empty:break
                if cmd=='quit':self.root.after_idle(self.leave)
                elif cmd=='open':self.reveal()
                elif cmd=='stop' and self.mode:self.stop()
                elif cmd=='live':
                    if not self.known or self.mode:self.reveal()
                    else:self.begin('live')
            if not self.tray.thread.is_alive() and self.root.state()=='withdrawn' and not self.closing:
                self.reveal()
    def cleanup(self):
        if self.signal:
            K.CloseHandle(self.signal);self.signal=None
        if self.tray:self.tray.close()

