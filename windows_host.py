"""Windows adapters. Only the voice and close component can request elevation."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import os
import subprocess
import time
import winreg
import psutil
import numpy as np
from capture_state import recording

USER = c.WinDLL('user32', use_last_error=True)
KERNEL = c.WinDLL('kernel32', use_last_error=True)
CRYPT = c.WinDLL('crypt32', use_last_error=True)
SHELL_ID = r"shell:AppsFolder\OpenAI.Codex_2p2nqsd0c76g0!Skydive"
LOCATION = Path(os.environ['LOCALAPPDATA']) / 'SkydiveCallKR'
PROFILE = LOCATION / 'owner.bin'
MIC_KEY = (r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager"
           r"\ConsentStore\microphone\OpenAI.Codex_2p2nqsd0c76g0")
USER.GetForegroundWindow.restype = w.HWND
USER.GetWindowThreadProcessId.argtypes = [w.HWND, c.POINTER(w.DWORD)]
USER.IsWindowVisible.argtypes = [w.HWND]
USER.PostMessageW.argtypes = [w.HWND,w.UINT,w.WPARAM,w.LPARAM]
USER.GetAsyncKeyState.restype = c.c_short
USER.OpenInputDesktop.restype = w.HANDLE
USER.CloseDesktop.argtypes = [w.HANDLE]
KERNEL.LocalFree.argtypes = [c.c_void_p]
KERNEL.CreateMutexW.restype = w.HANDLE
KERNEL.CreateMutexW.argtypes = [c.c_void_p, w.BOOL, w.LPCWSTR]
ENUM = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def single_instance():
    handle = KERNEL.CreateMutexW(None, False, r"Local\SkydiveCallKR.v1")
    return handle if c.get_last_error() != 183 else None


class Blob(c.Structure):
    _fields_ = [('size', w.DWORD),('data', c.c_void_p)]


def protect(data, decrypt=False):
    func = CRYPT.CryptUnprotectData if decrypt else CRYPT.CryptProtectData
    raw = c.create_string_buffer(data)
    src, out = Blob(len(data),c.addressof(raw)),Blob()
    if not func(c.byref(src),None,None,None,None,1,c.byref(out)):
        raise c.WinError(c.get_last_error())
    try:
        return c.string_at(out.data,out.size)
    finally:
        KERNEL.LocalFree(out.data)


def save_owner(v):
    LOCATION.mkdir(parents=True,exist_ok=True)
    tmp = PROFILE.with_suffix('.new')
    try:
        tmp.write_bytes(protect(v.astype('<f4').tobytes()))
        tmp.replace(PROFILE)
    finally:
        tmp.unlink(missing_ok=True)


def clear_profile():
    for n in (1,2,3):
        for ext in ('bin','new'):
            (LOCATION/f'phrase-{n}.{ext}').unlink(missing_ok=True)
    PROFILE.with_suffix('.new').unlink(missing_ok=True)
    PROFILE.unlink(missing_ok=True)


def owner():
    v = np.frombuffer(protect(PROFILE.read_bytes(),True),dtype='<f4')
    if v.size != 192 or not .99 < np.linalg.norm(v) < 1.01:
        raise ValueError('목소리를 다시 등록해 주세요.')
    return v


def unlocked():
    desk = USER.OpenInputDesktop(0,False,0x0100)
    if desk:
        USER.CloseDesktop(desk)
        return True
    return False


def mic_in_use():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, MIC_KEY) as key:
            return (winreg.QueryValueEx(key,'LastUsedTimeStart')[0] > 0
                    and winreg.QueryValueEx(key,'LastUsedTimeStop')[0] == 0)
    except OSError:
        return None


def process_list():
    return [p for p in psutil.process_iter(['name'])
            if (p.info['name'] or '').casefold() == 'skydive.exe']


def legitimate(p):
    exe = Path(p.exe())
    root = Path(os.environ['ProgramFiles']) / 'WindowsApps'
    try:
        parts = exe.relative_to(root).parts
    except ValueError:
        return False
    return (len(parts)==5 and parts[0].lower().startswith('openai.codex_')
            and parts[0].lower().endswith('__2p2nqsd0c76g0')
            and [i.casefold() for i in parts[1:]] ==
            ['app','resources','skydive','skydive.exe'])


def pid(hwnd):
    out = w.DWORD()
    USER.GetWindowThreadProcessId(hwnd,c.byref(out))
    return out.value


def top_windows(p):
    found = []
    @ENUM
    def visit(hwnd,unused):
        if pid(hwnd)==p.pid and USER.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    USER.EnumWindows(visit,0)
    return found


class LaunchError(RuntimeError):
    """The Windows shell did not accept the launch request."""


def session_id(process_id):
    sid=w.DWORD()
    if not KERNEL.ProcessIdToSessionId(process_id,c.byref(sid)):
        raise RuntimeError('실행한 윈도우 세션을 확인할 수 없어 조작을 보류했습니다.')
    return sid.value


class LastInput(c.Structure):
    _fields_=[('size',w.UINT),('tick',w.DWORD)]


def input_stamp():
    # Only a timestamp. Don't collect keys, pointer positions, or screen content.
    item=LastInput(c.sizeof(LastInput),0)
    if not USER.GetLastInputInfo(c.byref(item)):
        raise LaunchError('마지막 입력 시각을 확인할 수 없어 안전하게 중지했습니다.')
    return item.tick


def typing_stamp(p):
    """Last input time while the Skydive window itself is in front, otherwise None."""
    try:
        front=USER.GetForegroundWindow()
        return input_stamp() if front and pid(front)==p.pid else None
    except LaunchError:
        return None


def package_parent(p):
    try:
        parent=p.parent()
        return (parent is not None and parent.is_running()
                and Path(parent.exe()) == Path(p.exe()).parents[2]/'ChatGPT.exe'
                and session_id(parent.pid)==session_id(p.pid))
    except psutil.Error:
        return False


def _open_registered(cancel,info):
    # Activate the registered Start menu entry, not the executable alias.
    if cancel.is_set():
        return False
    try:
        os.startfile(SHELL_ID)
    except OSError as exc:
        if exc.winerror in (5,1223):
            raise LaunchError('윈도우에서 실행이 취소되거나 거부됐습니다.') from exc
        if cancel.is_set() or process_list() or not unlocked():
            return False
        info('시작 메뉴 연결 재시도','윈도우 탐색기를 통해 같은 앱 항목을 엽니다.')
        if cancel.is_set():
            return False
        try:
            subprocess.Popen([str(Path(os.environ['WINDIR'])/'explorer.exe'), SHELL_ID],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError as nested:
            raise LaunchError('스카이다이브 시작 메뉴를 열지 못했습니다. 윈도우 오류 '+str(nested.winerror)) from nested
    return True


def start(cancel, info):
    if cancel.is_set():
        return None
    stamp=input_stamp()
    if not unlocked():
        raise LaunchError('잠금 화면에서는 열 수 없습니다.')
    if mic_in_use() is True:
        raise LaunchError('ChatGPT 마이크가 이미 사용 중입니다. 먼저 사용 중인 음성을 끝내 주세요.')
    info('시작 메뉴로 실행 요청','윈도우에 등록된 스카이다이브를 엽니다.')
    sid=session_id(os.getpid())
    if process_list():
        raise LaunchError('이미 열린 스카이다이브는 건드리지 않습니다. 먼저 직접 종료해 주세요.')
    before=set(psutil.pids())
    if input_stamp()!=stamp:
        raise LaunchError('다른 입력이 감지돼 실행을 보류했습니다. 키보드와 마우스를 잠깐 멈추고 다시 불러 주세요.')
    requested=time.time()
    if not _open_registered(cancel,info):
        if cancel.is_set():
            return None
        raise RuntimeError('앱 상태가 변경돼 실행을 중단했습니다. 이미 열린 창은 그대로 둡니다.')
    # The shell can launch a broker. Never follow explorer/ChatGPT PIDs.
    # Only a single fresh package instance in this Windows session is eligible.
    end=time.monotonic()+12
    candidate=None
    while time.monotonic()<end and not cancel.wait(.03 if candidate else .055):
        if not unlocked():
            raise RuntimeError('화면이 잠겨 음성 연결을 보류했습니다.')
        found=process_list()
        # Store activation can run a short-lived Skydive.exe broker first.
        # Never select a PID until it owns a visible window. Keep all identity
        # checks on the UI process and never switch after selecting a window.
        if candidate is None:
            found=[item for item in found if top_windows(item) and item.is_running()]
            if not found:
                continue
        elif len(found)>1:
            found=[item for item in found if top_windows(item) and item.is_running()]
        if len(found)!=1:
            raise RuntimeError('새 창 하나를 확인할 수 없어 자동 조작을 보류했습니다.')
        p=found[0]
        try:
            valid=(p.pid not in before and p.create_time()>=requested
                   and session_id(p.pid)==sid and p.is_running() and legitimate(p))
        except psutil.NoSuchProcess:
            if candidate is None:
                continue
            raise
        if not valid:
            if candidate is None and not p.is_running():
                continue
            raise RuntimeError('요청한 스카이다이브 창인지 확인할 수 없어 조작하지 않았습니다.')
        if candidate is None:
            if input_stamp()!=stamp:
                raise RuntimeError('실행 중 다른 입력이 감지돼 자동 조작을 보류했습니다. 다음 호출 시 창이 열릴 때까지 마우스와 키보드를 잠시 멈춰 주세요.')
            if not package_parent(p):
                raise RuntimeError('ChatGPT에서 시작한 스카이다이브인지 확인할 수 없어 자동 조작을 보류했습니다.')
            candidate=p
            continue
        if p!=candidate or not candidate.is_running():
            raise RuntimeError('스카이다이브 실행 대상이 바뀌어 조작을 보류했습니다.')
        if top_windows(candidate):
            if cancel.is_set():
                return None
            if input_stamp()!=stamp:
                raise RuntimeError('창이 열리는 동안 다른 입력이 감지돼 자동 조작을 보류했습니다. 창이 열릴 때까지 마우스와 키보드를 잠시 멈춰 주세요.')
            info('음성 연결 중','스카이다이브의 마이크 버튼을 확인합니다.')
            return candidate
    if cancel.is_set():
        return None
    raise RuntimeError('12초 동안 스카이다이브 창이 열리지 않았습니다. ChatGPT에서 처음 설정을 마쳤는지 확인하세요.')


BUTTON=Path(__file__).resolve().with_name("VoiceButton.exe")
_bridge=None

def prepare_voice(cancel):
    global _bridge
    from voice_bridge import Bridge
    release_voice()
    try:
        _bridge=Bridge(cancel)
    except OSError as exc:
        if exc.winerror in (5,1223):
            raise LaunchError('Windows 승인이 취소되거나 거부됐습니다. 스카이다이브를 열지 않았습니다.') from exc
        raise LaunchError('전용 프로그램 연결 실패. Windows 오류 '+str(exc.winerror)) from exc
    return _bridge.pid

def release_voice():
    global _bridge
    if _bridge:
        _bridge.close()
        _bridge=None


def voice_ready():
    return _bridge is not None and bool(_bridge.pipe)


def idle_action(op,p,cancel):
    if op not in (5,6) or not _bridge or not p.is_running() or not legitimate(p):
        return 24
    return _bridge.call(op,p,cancel,unlocked)


def button_request(p,cancel):
    """Ask only the new process's enabled, accessible voice-start control."""
    if not BUTTON.is_file():
        return 33
    if cancel.is_set() or not p.is_running():
        return 24
    if _bridge:
        return _bridge.call(1,p,cancel,unlocked)
    return 33


def enable_voice(p, cancel):
    if cancel.is_set() or not p.is_running() or not legitimate(p) or not unlocked():
        return '활성화 취소'
    if recording(p.pid) is True:
        return '이미 연결됨'
    if mic_in_use() is True:
        return '다른 음성 사용 중'
    code=button_request(p,cancel)
    if code==0:
        return '마이크 버튼 요청 완료'
    if code==10 or mic_in_use() is True:
        return '마이크 상태 재확인'
    return f'추가 조작 보류({code})'


def close_owned(p, confirm, cancelled, verify_owner=None):
    if not p.is_running():
        return True
    if not legitimate(p) or not unlocked():
        return False
    windows = top_windows(p)
    if not windows:
        return False
    if _bridge:
        # Try Quit Skydive, then WM_CLOSE, then only the same remaining process.
        for operation,grace in ((4,4.5),(2,3.5),(3,2.)):
            if not p.is_running():
                return True
            if (cancelled.is_set() or not unlocked() or not legitimate(p)
                    or not confirm() or cancelled.is_set() or not unlocked()):
                return not p.is_running()
            if operation==3 and recording(p.pid) is not False:
                return False
            if operation==3:
                # A shell request does not provide an attributable child handle.
                if not verify_owner or not verify_owner(p.pid):
                    return not p.is_running()
                if (cancelled.is_set() or not p.is_running() or not legitimate(p)
                        or recording(p.pid) is not False or not confirm()):
                    return not p.is_running()
            code=_bridge.call(operation,p,cancelled,unlocked)
            if operation==4 and code==41:
                continue
            if code!=0:
                return not p.is_running()
            deadline=time.monotonic()+grace
            while p.is_running() and time.monotonic()<deadline and not cancelled.wait(.05):
                pass
        return not p.is_running()
    for h in windows:
        if cancelled.is_set() or not p.is_running() or pid(h)!=p.pid or not confirm():
            return not p.is_running()
        if not p.is_running() or pid(h)!=p.pid or not unlocked() or cancelled.is_set():
            return not p.is_running()
        if USER.PostMessageW(h,0x0010,0,0):   # WM_CLOSE, no kill or mute fallback
            if cancelled.wait(.12):
                break
    try:
        p.wait(timeout=2.6)
        return True
    except (psutil.TimeoutExpired,psutil.AccessDenied):
        return not p.is_running()
