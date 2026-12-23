# SkydiveCall · 스카이다이브 호출 도우미

[![누적 다운로드 · Total downloads](https://img.shields.io/github/downloads/wwsm22-tech/SkydiveCall/total?style=for-the-badge&color=blue)](https://github.com/wwsm22-tech/SkydiveCall/releases) [![스타 · GitHub stars](https://img.shields.io/github/stars/wwsm22-tech/SkydiveCall?style=for-the-badge)](https://github.com/wwsm22-tech/SkydiveCall/stargazers)

[Windows 64비트 다운로드 · Download for Windows x64](https://github.com/wwsm22-tech/SkydiveCall/releases/download/v1.5.3/SkydiveCall-1.5.3-win-x64.zip)　·　[English](#english)

두 손을 다 쓰고 있을 때도 마우스를 잡지 않고 스카이다이브를 부르고 싶어서 만들었습니다. “스카이”라고 부르고, 연결음이 나면 “계산기 열어 줘”처럼 말하면 됩니다. 일이 끝나면 매번 직접 끄러 갈 필요도 없고요.

저한테 편한 방식으로 만들었으니 **여러분도 마음대로 고쳐서 써 보세요.** 호출어를 바꾸거나, 기다리는 시간을 늘리거나, 아예 다른 기능을 붙여도 좋습니다. 수정한 코드를 나눌 때는 [MIT 라이선스](LICENSE.txt)와 저작권 표시를 함께 남겨 주세요.

## 할 수 있는 일

- **내 목소리로 부르기** · 호출어를 세 개까지 정할 수 있습니다. 평소처럼 여러 번 말하고 충분하다 싶을 때 저장하세요.
- **마이크 자동 연결** · 호출을 인식하면 스카이다이브를 열고 마이크를 켭니다. 호출어를 건너뛰려면 ‘바로 실행’을 누르세요.
- **작업이 끝나면 닫기** · 작업 성공 후 다음 명령을 기다리는 시간은 기본 1초입니다. 더 길게 바꿀 수 있고, 완전히 종료하거나 다음 호출을 위해 작업표시줄에 남겨 둘 수 있습니다.
- **잘못 불렀을 때** · 첫 명령이 없으면 기본 10초 뒤 닫습니다. 이 시간은 작업 후 대기 시간과 따로 정합니다. 스카이다이브가 먼저 마이크를 끄면 안내를 읽을 수 있도록 최소 60초간 기다립니다. 사용량 안내의 Continue는 직접 선택하세요.
- **백그라운드에서 사용하기** · X를 누르면 시계 옆 아이콘으로 숨습니다. 다섯 가지 디자인 중 하나를 고르고 Windows 로그인 시 자동 시작을 설정할 수 있습니다. 휴대용 버전은 로그인 후 음성 감지를 직접 켜 주세요.

## 처음 사용하기

1. Windows에서 스카이다이브를 직접 열어 음성 설정을 마치고 한 번 사용한 뒤 종료하세요.
2. [릴리스](https://github.com/wwsm22-tech/SkydiveCall/releases/tag/v1.5.3)에서 **SkydiveCall-1.5.3-win-x64.zip**을 받아 모두 풀고 **SkydiveCall.exe**를 여세요. Python이나 음성 모델을 따로 설치할 필요가 없습니다.
3. ‘목소리 등록’을 누르고 안내에 따라 등록하세요. ‘내 호출어’에서 원하는 말을 정한 뒤 ‘음성 호출 켜기’를 누르세요. 감지를 시작할 때마다 Windows가 전용 구성 요소인 VoiceButton.exe 실행 승인을 요청할 수 있습니다.
4. 호출어를 말하고 연결음이 나면 명령하세요. 스카이다이브가 조작하는 동안 마우스와 키보드는 잠시 놓아 주세요.

이 프로그램은 OpenAI와 제휴하지 않은 비공식 도우미입니다. 한국어 글꼴, 마이크, 소리 출력 장치와 스카이다이브 사용 권한이 필요합니다. Windows 10 22H2 x64에서 시험했습니다.

호출 대기 중에는 이 PC에서 마이크 입력과 재생음을 비교합니다. 도우미는 음성 원본을 저장하지 않습니다. 연결 후에는 스카이다이브가 음성과 화면을 OpenAI에 보낼 수 있고 사용량이 발생합니다. [권한과 자동 종료 안내](먼저%20읽어주세요.txt)도 읽어 주세요.

## English

I built this because I wanted to call Skydive when both my hands were busy. I can say “스카이” (Sky), wait for the chime, and ask it to open the calculator. When the job is done, I don’t have to reach for the mouse to close it.

**Feel free to fork it and make it your own.** Change the wake words, adjust the timing, or build something new on top of it. Please keep the copyright notice and [MIT license](LICENSE.txt) when you share the code.

### What it does

- Register up to three wake words in your own voice. Repeat each one as many times as you like, then save.
- Open Skydive and start its microphone by voice, or use the **바로 실행** button to skip the wake word.
- After a successful task, wait for a follow-up command, then quit Skydive or leave it in the taskbar for a faster restart. The default wait is one second.
- Set a separate timeout for accidental activations. It defaults to ten seconds without a first command. If Skydive turns off its own mic, the helper waits at least a minute so you can read any prompt. It never clicks **Continue** on a usage notice for you.
- Close the window with **X** to keep the helper in the system tray. Pick one of five themes or launch the helper at sign-in. In the portable edition, start listening manually after signing in.

### Getting started

1. Open Skydive on Windows, complete voice setup, try a task, then quit Skydive.
2. Download **SkydiveCall-1.5.3-win-x64.zip** from [Releases](https://github.com/wwsm22-tech/SkydiveCall/releases/tag/v1.5.3), extract the whole folder, and run **SkydiveCall.exe**. Python and the voice models are bundled.
3. Choose **목소리 등록** to enroll your voice, set your wake words under **내 호출어**, then click **음성 호출 켜기** to start listening. Windows may ask you to approve VoiceButton.exe each time you start listening.
4. Say a wake word, wait for the chime, then give your command. Leave the mouse and keyboard idle while Skydive works.

This unofficial helper is independent of OpenAI. The interface is in Korean. You need Korean fonts, a microphone, an audio output device, and access to Skydive. Tested on Windows 10 22H2 x64.

Wake detection compares microphone input with playback locally. The helper does not save raw audio. Once connected, Skydive may share audio and screen content with OpenAI and consume your usage allowance. Third-party components and models retain [their own licenses](licenses/NOTICES.txt).

## 소스에서 빌드 · Building from source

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
