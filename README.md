# stackchan-hermes-ko

한국어 | [English](README.en.md)

![노트북 옆에서 웃는 표정을 짓는 StackChan](docs/stackchan.jpg)

**지금 쓰는 Hermes Agent에 몸을 만들어 주세요.**

제 목소리는 제가 직접 관리하는 환경에서 분석하고 싶었습니다. 그래서 StackChan에 기본으로 설치된 프로그램과 제조사의 음성 서버를 쓰지 않고, 공식 소스 코드를 수정해 로봇을 제 NAS에 연결했습니다.

이 저장소를 이용하면 자신의 NAS나 PC에 Docker로 음성 서버를 설치해 한국어를 받아쓰고 누가 말했는지 구분할 수 있습니다. 평소 쓰던 Hermes Agent가 받아쓴 내용을 바탕으로 답합니다. 외부 AI 모델을 사용하면 대화 내용이 해당 서비스로 전송될 수 있습니다. 로봇이 읽을 답변은 사용자가 선택한 외부 음성 합성 서비스로 보냅니다.

## Hermes에게 설치를 맡기려면

이미 Hermes를 쓰고 있다면 아래 내용을 평소 대화창에 붙여 넣으세요. 아직 설치하지 않았다면 [Hermes 공식 안내](https://hermes-agent.nousresearch.com/docs/)를 먼저 참고하세요.

> https://github.com/YW-Rainbow/stackchan-hermes-ko 를 내려받아 `AGENTS.md`와 `skills/stackchan-hermes-ko/SKILL.md`를 먼저 읽어 줘. 지금 쓰는 너를 내 StackChan에 연결하고 싶어. 기존 설정을 보존하고 내 환경에서 할 수 있는 설치와 시험을 진행해 줘. 직접 해야 하는 단계만 안내해 줘. 키는 채팅으로 묻지 말고, 기존 설정 교체나 로봇에 쓰기 전에는 내 확인을 받아 줘.

Hermes가 Docker를 직접 실행할 수 없다면 설정을 준비하고, 사용자가 NAS나 PC에서 실행할 명령을 안내합니다. 로봇 연결과 목소리 등록에는 사용자가 참여합니다. 리포를 받는 것만으로 서버나 스킬이 자동 설치되지는 않습니다.

- **Hermes Agent**: [설치](docs/setup.md)부터 [개인 설정과 업데이트](skills/stackchan-hermes-ko/SKILL.md)까지 안내합니다.
- **이미 이 저장소로 StackChan을 쓰고 있다면**: [개선판 18](#개선판-18)에서 업데이트할 범위를 고르세요.
- **OpenClaw 등 다른 에이전트**: [재사용할 부분과 연결부 수정 방법](docs/other-agents.md)을 참고하세요. 직접 연동은 검증하지 않았습니다.

## 시연 영상을 볼 수 있습니다

🔊 음소거를 해제하고 StackChan의 목소리를 들어보세요.

https://github.com/user-attachments/assets/bb8ee31d-f10e-45dc-8169-d8f5207e16e6

[▶ StackChan 시연 영상 보기 (YouTube Shorts)](https://youtube.com/shorts/72ZBuH_VsA0?si=UL2eASvVkIaO4ygm)

영상 속 얼굴 그림과 목소리는 만든 사람의 개인 설정입니다. 이 저장소는 아래 샘플 얼굴을 제공하고, 목소리는 설치하는 사람이 고릅니다.

![공개 샘플 얼굴 8가지 표정](faces/sample/preview.png)

## 로봇이 하는 일

- 대화 중에는 화면을 다시 누르지 않고 말로 끼어들 수 있습니다. 답을 듣다가 “잠깐만”이라고 하면 로봇이 말을 멈춥니다. 여러 사람이 함께 있을 때는 [주변 말소리에 덜 반응하도록 설정](docs/listening.md)할 수 있습니다.
- 로봇은 사람 말을 서버로 보내고, Hermes Agent가 기억과 도구를 써서 답을 만듭니다. 로봇은 듣고 말하는 일만 맡습니다.
- 음성 서버는 한국어 말을 받아쓰고 한국어로 답을 읽습니다. 받아쓰기 모델은 GPU가 없는 저전력 NAS에서도 돌아갑니다.
- 사람이 말을 마치면 서버가 받아쓴 말에 맞는 맞장구를 미리 만든 소리로 먼저 냅니다. 그동안 Hermes가 답을 만들고, 서버는 답을 문장마다 소리로 바꿔 이어 읽습니다.
- 서버가 목소리로 말한 사람을 구분합니다. 등록한 소유자의 말은 모두 Hermes로 보내고, 다른 사람의 말은 인사나 잡담처럼 가벼운 말만 보냅니다.
- 공연, 춤, 볼륨 바꾸기, 인사, 고개 움직이기는 Hermes를 거치지 않고 서버가 바로 처리합니다. 공연할 때는 곡의 박자에 맞춰 고개, 표정, 불빛을 바꿉니다.
- 사람이 "이거 뭐야?"라고 물으면 서버가 로봇 카메라로 사진을 찍어 설명을 받고, Hermes가 그 설명으로 답합니다. 서버는 사진을 저장하지 않습니다.
- 사람이 영어로만 말하면 로봇도 영어로 답합니다.

## 개선판 18

원래 StackChan이 대답하는 도중에도 말로 끼어들 수 있었습니다. 한국어 대화와 다양한 표정, 춤 동작을 구현할 당시에는 메모리가 빠듯했습니다. 그때는 말로 끼어드는 기능을 끄고 화면을 눌러 로봇의 말을 끊도록 했습니다.

메모리 사용량을 줄이고 나서 말로 끼어드는 기능을 다시 살렸습니다. 화면을 눌러 대화를 시작하면 그다음부터는 로봇이 대답하는 도중에도 바로 다음 질문을 할 수 있습니다.

소수, 금액, 시각을 읽다가 숫자 중간에서 문장이 나뉘는 문제도 줄였습니다.

| 지금 상황 | 할 일 |
|---|---|
| 처음 설치합니다 | [음성 서버, 펌웨어, 목소리 등록 순서로 설치](docs/setup.md#설치는-음성-서버-펌웨어-목소리-등록-순서로-합니다)합니다. 개선판 18이 함께 들어갑니다 |
| 이미 쓰고 있고 서버만 바꿉니다 | [서버만 업데이트](docs/setup.md#서버-업데이트)합니다. 숫자 읽기와 화자 정보 전송 설정이 바뀌고, 말로 끼어들기는 켜지지 않습니다 |
| 이미 쓰고 있고 말로 끼어들고 싶습니다 | 서버를 바꾼 뒤 [기기도 업데이트](docs/setup.md#기기-업데이트)합니다. Windows에서는 자기 서버 주소로 빌드한 펌웨어와 공식 esptool을 준비한 뒤 [배치파일](firmware/pc/README.md)을 쓸 수 있습니다 |
| 업데이트한 뒤 문제가 생겼습니다 | [되돌리는 순서](docs/setup.md#문제가-생기면-되돌리는-순서)를 따릅니다 |

- **첫마디는 빠질 수 있습니다.** 말로 답을 멈추는 것과 끼어든 말을 처음부터 알아듣는 것은 다릅니다. 로봇 목소리와 겹친 첫마디는 빠지거나 잘못 받아써질 수 있고, 빠진 첫마디를 다시 인식해 되살리는 기능은 없습니다. 그럴 때는 답이 멈춘 뒤 질문을 처음부터 다시 말해 주세요.
- 개선판 18은 이 저장소의 18번 패치까지 적용한 구성을 부르는 이름이며, 공식 버전 번호가 아닙니다. 바탕은 공식 펌웨어 v1.6.2와 음성 서버 `server_0.9.9`입니다. 자세한 내용은 [변경 기록](CHANGELOG.md)에 있습니다.

## 실제 사용 환경

음성 서버는 GPU가 없는 Synology NAS(Intel Celeron J4125)에서 Docker로 실행했습니다. NAS에는 기본 RAM 2GB에 8GB를 추가해 총 10GB를 사용했습니다. 이는 [응답 시간을 측정한 환경](docs/response-speed.md)이며, 최소 요구 사양은 아닙니다.

## 구성도

```mermaid
flowchart LR
  R["StackChan 로봇<br/>(CoreS3, 이 저장소 패치를 적용한 펌웨어)"]
  subgraph S["음성 서버 (xiaozhi-esp32-server 이미지 + custom 코드)"]
    V["말 끝 판단<br/>Silero VAD"] --> A["받아쓰기<br/>SenseVoice"]
    V --> P["말한 사람 판정<br/>CAM++"]
    A --> D{"서버가 바로<br/>처리할 말인가"}
    P --> G
    D -- "공연·춤·볼륨·고개·카메라" --> B["몸 움직이기·공연"]
    D -- "그 밖의 말" --> G["문지기<br/>소유자가 아니면 가벼운 말만"]
    G --> F["맞장구<br/>미리 만든 소리"]
    T["말하기<br/>문장마다 소리로 바꿈"]
  end
  H["Hermes Agent<br/>기억·도구·스킬"]
  R -- "WebSocket: 말소리" --> V
  G -- "OpenAI 호환 API" --> H
  H -- "답을 문장 단위로 stream" --> T
  F --> R
  T --> R
  B -- "표정·고개·불빛 명령" --> R
```

## 안내 문서

| 문서 | 내용 |
|---|---|
| [설치와 구조](docs/setup.md) | 공식 소스, 패치, 개인 설정을 구분하는 방법, 설치 순서, Hermes 연결, 얼굴 바꾸기, 공식 업데이트 따라가기, AI 코딩 도구로 고치기 |
| [답이 늦을 때](docs/response-speed.md) | 맞장구와 본답, 받아쓰기와 말하기, 저전력 NAS에서 지연을 줄인 방법과 바꿀 설정 값 |
| [엉뚱하게 반응할 때](docs/listening.md) | 덜 끝난 말, 잘못 받아쓴 이름, 다른 사람 목소리와 로봇 자기 목소리, 소유자만 쓰게 하는 설정 |
| [고개·눈·입·불빛과 공연](docs/body.md) | 서보, 입 모양, 표정, 불빛을 다듬은 방법과 곡의 박자에 동작을 맞추는 방법 |
| [음성 서버](voice-server/README.md) | 서버 설치, 설정, 최소 권한, 오프라인 시험 |
| [펌웨어](firmware/README.md) | 공식 펌웨어 빌드, 패치 적용, 로봇에 올리기와 되돌리기 |
| [패치 목록](firmware/official-overlay/README.md) | 패치마다 하는 일과 그림 얼굴 스킨 |
| [샘플 얼굴](faces/sample/README.md) | 얼굴 조각 만들기와 자기 얼굴로 바꾸기 |
| [효과음](firmware/sfx/README.md) | 효과음 합성과 펌웨어에 넣는 방법 |

## 쓰기 전에 알아야 할 제약

- 음성 서버는 `server_0.9.9`를 사용합니다. 공식 0.9.8과 0.9.9의 코드로 [대화와 숫자 읽기 시험](voice-server/README.md)을 했습니다. 개발 환경에서는 0.9.9 서버에 실제 StackChan을 연결해 말로 답을 멈추는 것을 확인했습니다. 이 저장소의 예시 설정과 샘플 펌웨어로 설치부터 대화까지 시험한 것은 아닙니다. 펌웨어는 공식 StackChan v1.6.2를 기준으로 합니다.
- Windows 설치 도구는 Linux의 PowerShell 7에서 가짜 장치로만 시험했습니다. Windows PowerShell 5.1과 실제 USB 연결에서는 아직 확인하지 못했습니다.
- 자동 업데이트와 웹 설치 화면은 없습니다. 설치하는 사람이 직접 서버를 띄우고 펌웨어를 빌드해 로봇에 올립니다.
- 받아쓰기, 맞장구 규칙, 볼륨 말 알아듣기는 한국어에 맞췄습니다.
- 공식 펌웨어의 호출어 기능은 한국어를 지원하지 않습니다. 이 구성은 호출어를 끄고 화면을 터치해 대화를 시작합니다.
- 말하기, 사진 설명, 문지기 판단에는 Azure 클라우드 서비스를 씁니다. 키가 없으면 문지기가 꺼지고 누구의 말이든 Hermes로 갑니다. 말하기는 타입캐스트로 바꿀 수 있습니다.
- 목소리 판정은 편의 기능입니다. 가족처럼 목소리가 비슷하면 판정이 틀릴 수 있고, 소유자 목소리를 녹음해 틀면 통과할 수 있습니다. Hermes에서 음성용 모델이 쓸 수 있는 도구는 로봇 곁의 누구에게 허락해도 되는 것만 고르는 편이 안전합니다.
- 서버를 인터넷에 직접 내놓는 구성은 권하지 않습니다. 기본 설정은 서버 포트를 내부망 주소에만 엽니다.
- 로봇 메뉴와 설정 화면의 글자는 영어이고, 펌웨어 글꼴에는 한글이 없습니다.
- 공연 곡 소리와 곡에서 안무표를 만드는 도구는 들어 있지 않습니다. 저장소에는 가상 박자로 만든 안무표 두 개만 있습니다.

## 바탕이 된 프로젝트와 라이선스

원조 'スタックチャン / Stack-chan'은 Shinya Ishikawa(ししかわ) 님이 공개한 오픈소스 로봇입니다. 이 저장소는 M5Stack의 공식 StackChan 펌웨어와 아래 프로젝트를 바탕으로 만들었습니다.

### 참고한 오픈소스 프로젝트

| 프로젝트 | 라이선스 | 이 저장소에서 쓰는 방식 |
|---|---|---|
| [m5stack/StackChan](https://github.com/m5stack/StackChan) | `firmware/` 폴더는 MIT (`firmware/LICENSE`). 저장소 맨 위에는 LICENSE 파일이 없습니다 | 펌웨어의 바탕. 소스는 넣지 않고, 패치에 원본 코드 일부가 들어 있습니다 |
| [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) | MIT | 펌웨어의 음성 대화 부분. 패치에 원본 코드 일부가 들어 있습니다 |
| [78/esp-ml307](https://github.com/78/esp-ml307) | Apache-2.0 | 펌웨어 통신 부품. `firmware/official-overlay/esp-ml307-psram-tasks.patch`에 원본 코드 일부가 들어 있습니다 |
| [xinnan-tech/xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) | MIT | 음성 서버. 공식 이미지를 그대로 쓰고 `voice-server/custom/` 코드만 연결합니다 |
| [NousResearch/hermes-agent](https://github.com/NousResearch/hermes-agent) | MIT | 두뇌. 따로 설치하며 이 저장소에는 들어 있지 않습니다 |
| [dax8it/nous-girl-stackchan](https://github.com/dax8it/nous-girl-stackchan) | MIT. 캐릭터 그림은 MIT에서 제외됩니다 | 로봇, 음성 서버, Hermes API를 잇는 구성 방식을 참고했습니다 |
| [espressif/esp-idf](https://github.com/espressif/esp-idf) | Apache-2.0 | 펌웨어 빌드 도구. 들어 있지 않습니다 |
| [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Apache-2.0 | 받아쓰기와 목소리 판정을 실행하는 도구. 들어 있지 않습니다 |
| [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT (LICENSE 파일 기준) | 말 끝 판단. 음성 서버 이미지에 든 것을 씁니다 |
| [stack-chan/stack-chan](https://github.com/stack-chan/stack-chan) | Apache-2.0 | 원조 Stack-chan. 코드를 가져오지 않았습니다 |

### 이 저장소의 라이선스

이 프로젝트를 위해 새로 작성한 코드와 문서, 자체 합성한 [로봇 알림음](firmware/sfx/README.md), [둥근 로봇 샘플 이미지](faces/sample/)에는 [MIT 라이선스](LICENSE)를 적용합니다. 샘플 이미지는 OpenAI 이미지 생성 도구로 만들고 눈과 입을 따로 조합했습니다.

패치에 포함된 원본 코드는 각 프로젝트의 라이선스를 따릅니다. [원본 라이선스 사본](LICENSES)에는 StackChan, xiaozhi-esp32, esp-ml307의 고지를 수록했습니다. 이 프로젝트는 esp-ml307의 통신 작업이 외부 메모리를 쓰도록 패치를 제공합니다.

### 별도로 받는 음성 모델

[설치 안내](voice-server/README.md)에 따라 따로 받는 SenseVoice 받아쓰기 모델과 CAM++ 화자 판정 모델은 이 저장소에 포함되지 않습니다. 각 모델의 사용과 재배포에는 해당 모델의 라이선스가 적용됩니다.
