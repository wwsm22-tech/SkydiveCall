# 스카이다이브 호출 도우미

Windows에서 목소리로 스카이다이브를 열고, 작업이 끝나면 설정한 시간 뒤 닫는 비공식 한국어 도우미입니다. OpenAI와 제휴한 제품이 아닙니다.

일반 사용자는 **Releases**에 첨부된 **SkydiveCall-1.5.3-win-x64.zip** 파일을 사용하세요. GitHub가 자동으로 만드는 Source code ZIP은 개발용입니다.

## 사용 방법

1. 스카이다이브를 직접 열어 한 번 사용하고 종료하세요.
2. 실행용 ZIP을 모두 풀고 SkydiveCall.exe를 엽니다. Python이나 별도 모델 설치는 필요 없습니다.
3. 목소리를 등록하고 호출어를 정하세요. 음성 호출을 켜면 전용 구성 요소가 Windows 승인을 요청할 수 있습니다.
4. 호출어를 말한 뒤 연결음이 들리면 명령하세요. 작업이 성공하면 지정한 시간 후 완전 종료하거나 작업표시줄에 대기합니다. 명령이 없으면 마지막 말소리에서 10초 뒤 닫습니다.

[사용 안내](먼저%20읽어주세요.txt)에서 권한, 자동 종료 조건, 사용량과 개인정보 안내를 확인하세요. 마이크와 재생 장치, 스카이다이브 사용 권한, 한국어 글꼴이 필요합니다. Windows 10 22H2 x64에서 시험한 휴대용 버전입니다. 로그인 자동 시작을 켜도 감지는 수동으로 시작합니다.

## 소스에서 빌드

Windows x64, Python 3.12 x64, .NET Framework 4.x의 64비트 C# 컴파일러와 PowerShell을 사용합니다. 새 경로에서 아래 명령을 실행하세요.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\build.ps1 -Python (Resolve-Path .\.venv\Scripts\python.exe).Path
.\.venv\Scripts\python.exe -B -m unittest -q
```

build.ps1은 공개 모델을 HTTPS로 내려받아 크기와 SHA-256을 확인합니다. VoiceButton.exe를 컴파일한 뒤 voice_bridge.py의 해시를 갱신하고 PyInstaller로 패키징합니다. 새로 만든 dist/SkydiveCall 전체가 실행 폴더입니다. 배포 실행 파일에는 모델이 포함됩니다. 소스에는 개인 자료, 음성 샘플, 별도 관리자 설치기와 모델 가중치를 넣지 않습니다.

## 점검 범위

실행 파일의 --check는 음성 모델 로드, 전용 구성 요소와의 연결, Windows 암호화, 트레이 모듈 불러오기와 UI 생성을 확인합니다. 실제 음성 호출이나 스카이다이브 작업을 시작하지 않습니다. 자동 시험은 테스트 전용 설정과 모의 작업을 이용합니다.

## 라이선스

자체 코드는 [MIT 라이선스](LICENSE.txt)로 공개합니다. 외부 구성 요소와 음성 모델은 각 원저작자의 조건을 따릅니다. [구성 요소와 출처](licenses/NOTICES.txt)를 참고하세요.

동작 방식은 [hang-glider](https://github.com/GonzaSalomon/hang-glider)(MIT)와 [Skygate](https://github.com/initiator1/skygate)(MIT)를 참고했습니다.
