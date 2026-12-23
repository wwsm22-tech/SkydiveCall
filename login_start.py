"""Explicit per-user sign-in preference. No elevation or background service."""
from pathlib import Path
import sys
import winreg

RUN=r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME="SkydiveCallKR"

def command():
    exe=Path(sys.executable).resolve()
    if not getattr(sys,'frozen',False) or exe.name.lower()!='skydivecall.exe':
        raise ValueError('설치된 SkydiveCall.exe에서 설정해 주세요.')
    line=f'"{exe}" --login'
    if len(line.encode('utf-16-le'))>520:
        raise ValueError('자동 시작에 등록하기에는 프로그램 경로가 너무 깁니다.')
    return line

def read():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,RUN,0,winreg.KEY_QUERY_VALUE) as key:
            return winreg.QueryValueEx(key,NAME)
    except FileNotFoundError:
        return None

def enabled():
    current=read()
    return current is not None and current==(command(),winreg.REG_SZ)

def set_enabled(enable):
    line=command()
    old=read()
    if old is not None and old!=(line,winreg.REG_SZ):
        raise ValueError('다른 설치 경로가 이미 등록돼 있습니다. 기존 도우미에서 자동 시작을 꺼 주세요.')
    if enable==bool(old):
        return
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER,RUN,0,winreg.KEY_SET_VALUE|winreg.KEY_QUERY_VALUE) as key:
        if enable:
            winreg.SetValueEx(key,NAME,0,winreg.REG_SZ,line)
        elif winreg.QueryValueEx(key,NAME)==old:
            winreg.DeleteValue(key,NAME)
    if enabled()!=enable:
        raise OSError('Windows에 자동 시작 설정을 저장할 수 없습니다.')

