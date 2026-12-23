# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all

datas = [(f'models/{name}', 'models') for name in (
    '3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx',
    'gtcrn_simple.onnx', 'tokens.txt','wake.txt','shortwords.txt','encoder.int8.onnx',
    'decoder.int8.onnx','joiner.int8.onnx','README.md')]
datas.append(('VoiceButton.exe','.'))
binaries = []
hiddenimports = ['pystray._win32']
tmp_ret = collect_all('sherpa_onnx')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('pyaudiowpatch')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]


a = Analysis(
    ['call_app.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    module_collection_mode={'pystray':'py'},
    noarchive=False,
    optimize=0,
)
# Windows 10+ already includes the Universal CRT.
a.binaries = [b for b in a.binaries if not b[0].lower().startswith('api-ms-win-') and b[0].lower() != 'ucrtbase.dll']
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    icon='plane.ico',
    name='SkydiveCall',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='SkydiveCall',
)
