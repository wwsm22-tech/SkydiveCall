"""Local restricted channel to the dedicated Windows helper."""
import ctypes as c
from ctypes import wintypes as w
import os
import secrets
import hashlib
import struct
import subprocess
import sys
import time
from pathlib import Path

K=c.WinDLL('kernel32',use_last_error=True)
S=c.WinDLL('shell32',use_last_error=True)
H,D,P,T=w.HANDLE,w.DWORD,c.c_void_p,w.LPCWSTR
class Execute(c.Structure):
    _fields_=[('cbSize',D),('fMask',D),('hwnd',H),('verb',T),('file',T),
              ('params',T),('cwd',T),('show',c.c_int),('instance',H),('item',P),
              ('cls',T),('key',H),('hotkey',D),('icon',H),('process',H)]

S.ShellExecuteExW.argtypes=[c.POINTER(Execute)]
K.CreateNamedPipeW.argtypes=[T,D,D,D,D,D,D,P]
K.CreateNamedPipeW.restype=H
K.CreateFileW.argtypes=[T,D,D,P,D,D,H]
K.CreateFileW.restype=H
K.ConnectNamedPipe.argtypes=[H,P]
K.GetNamedPipeClientProcessId.argtypes=[H,c.POINTER(D)]
K.GetProcessId.argtypes=[H]
K.CloseHandle.argtypes=[H]
K.WaitForSingleObject.argtypes=[H,D]
K.ReadFile.argtypes=K.WriteFile.argtypes=[H,P,D,c.POINTER(D),P]
BUTTON=Path(__file__).resolve().with_name('VoiceButton.exe')

EXPECTED='9fd5b98cc1937be4d5975827d5b4ffe85f2549e41c65cf457c515b3e86d1bb2e'

LOCATION=Path(os.environ["ProgramFiles"])/"SkydiveCallKR"
TASK="SkydiveCallKR VoiceButton"
K.OpenProcess.argtypes=[D,w.BOOL,D]
K.OpenProcess.restype=H
K.QueryFullProcessImageNameW.argtypes=[H,D,w.LPWSTR,c.POINTER(D)]

def installed():
    # Only the exact copy that was registered uses the installed component.
    # Any other folder on the same PC runs as the portable edition.
    if not getattr(sys,"frozen",False):
        return False
    try:
        config=(LOCATION/"host.txt").read_text(encoding="utf-8-sig").splitlines()
        return len(config)==3 and Path(config[1])==Path(sys.executable)
    except (OSError,ValueError):
        return False

class Bridge:
    def __init__(self,cancel,*,test_only=False):
        self.pipe=self.proc=None
        if BUTTON.is_symlink():
            raise RuntimeError('전용 프로그램 경로가 변경됐습니다.')
        lock=K.CreateFileW(str(BUTTON),0x80000000,1,None,3,0,None)
        if lock==H(-1).value:
            raise c.WinError(c.get_last_error())
        try:
            self._connect(cancel,test_only)
        finally:
            K.CloseHandle(lock)

    def _connect(self,cancel,test_only):
        scheduled=installed() and not test_only
        name='SkydiveCall_'+(format(os.getpid(),"032x") if scheduled else secrets.token_hex(16))
        if not BUTTON.is_file():
            raise RuntimeError('VoiceButton.exe가 없습니다.')
        if hashlib.sha256(BUTTON.read_bytes()).hexdigest()!=EXPECTED:
            raise RuntimeError('VoiceButton.exe가 배포본과 달라 실행하지 않았습니다.')
        pipe=K.CreateNamedPipeW('\\\\.\\pipe\\'+name,0x80003,9,1,4096,4096,0,None)
        if pipe==H(-1).value:
            raise c.WinError(c.get_last_error())
        self.pipe=pipe
        try:
            K.ConnectNamedPipe(pipe,None)
            if scheduled:
                self._on_demand(cancel)
                return
            x=Execute(c.sizeof(Execute),0x140,None,'open' if test_only else 'runas',
                      str(BUTTON),f'--bridge {name} {os.getpid()}',str(BUTTON.parent),0)
            if not S.ShellExecuteExW(c.byref(x)):
                raise c.WinError(c.get_last_error())
            self.proc=x.process
            if not self.proc:
                raise RuntimeError('전용 프로그램을 시작하지 못했습니다.')
            self.pid=K.GetProcessId(self.proc)
            admin=self.read(10,cancel)
            peer=D()
            if not self.pid or not K.GetNamedPipeClientProcessId(pipe,c.byref(peer)) or peer.value!=self.pid:
                raise RuntimeError('전용 프로그램을 확인하지 못했습니다.')
            self.admin=admin==1
            if not test_only and not self.admin:
                raise RuntimeError('마이크와 종료 전용 프로그램에 Windows 승인이 필요합니다.')
        except BaseException:
            self.close()
            raise

    def _on_demand(self,cancel):
        # The task has a fixed Program Files image, no triggers or user arguments.
        target=LOCATION/"VoiceButton.exe"
        config=(LOCATION/"host.txt").read_text(encoding="utf-8-sig").splitlines()
        if (len(config)!=3 or Path(config[1])!=Path(sys.executable)
                or hashlib.sha256(target.read_bytes()).hexdigest()!=EXPECTED
                or hashlib.sha256(Path(sys.executable).read_bytes()).hexdigest().upper()!=config[2]):
            raise RuntimeError("설치된 전용 프로그램과 버전이 다릅니다. 권한 설정을 업데이트하세요.")
        result=subprocess.run([str(Path(os.environ["WINDIR"])/"System32"/"schtasks.exe"),
                                "/Run","/TN",TASK],creationflags=subprocess.CREATE_NO_WINDOW,
                               stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10)
        if result.returncode:
            raise RuntimeError("등록된 음성 전용 프로그램을 시작할 수 없습니다. 권한 설정을 확인하세요.")
        self.admin=self.read(10,cancel)==1
        peer=D()
        if not self.admin or not K.GetNamedPipeClientProcessId(self.pipe,c.byref(peer)):
            raise RuntimeError("전용 프로그램의 권한을 확인하지 못했습니다.")
        self.pid=peer.value
        self.proc=K.OpenProcess(0x1000,False,self.pid)
        size=D(32768)
        buf=c.create_unicode_buffer(size.value)
        if (not self.proc or not K.QueryFullProcessImageNameW(self.proc,0,buf,c.byref(size))
                or Path(buf.value)!=target):
            raise RuntimeError("권한 프로그램이 설치된 위치와 다릅니다.")

    def read(self,timeout,cancel,allowed=lambda:True):
        end=time.monotonic()+timeout
        n=D()
        value=c.c_ubyte()
        while not cancel.is_set() and time.monotonic()<end and allowed():
            if K.ReadFile(self.pipe,c.byref(value),1,c.byref(n),None):
                if n.value==1:
                    return value.value
            elif c.get_last_error() not in (232,536):
                raise c.WinError(c.get_last_error())
            if self.proc and K.WaitForSingleObject(self.proc,0)==0:
                raise RuntimeError('마이크 전용 프로그램과의 연결이 끊겼습니다.')
            cancel.wait(.025)
        raise RuntimeError('전용 프로그램 연결이 취소되었거나 응답이 지연됩니다.')

    def call(self,op,p,cancel,allowed):
        if op not in (1,2,3,4,5,6) or not self.pipe:
            raise RuntimeError('마이크 전용 프로그램을 다시 시작해 주세요.')
        data=struct.pack('<Bid',op,p.pid,p.create_time())
        n=D()
        if cancel.is_set() or not allowed():
            return 24
        try:
            if not K.WriteFile(self.pipe,data,len(data),c.byref(n),None) or n.value!=len(data):
                raise c.WinError(c.get_last_error())
            return self.read(5,cancel,allowed)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.pipe:
            K.CloseHandle(self.pipe)
            self.pipe=None
        if self.proc:
            K.CloseHandle(self.proc)
            self.proc=None
