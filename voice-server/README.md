# 음성 서버

스택찬 로봇이 듣고 말하는 서버다. [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)(MIT 라이선스) 공식 이미지 `server_0.9.9`를 그대로 쓰고, 이 폴더의 `custom/` 코드만 이미지 안에 연결한다. 원본 파일은 고치지 않는다. 답을 만드는 두뇌는 Hermes Agent의 API 서버다.

## 얹는 코드 (`custom/`)

| 파일 | 하는 일 |
|---|---|
| `asr/sherpa_ko.py` | 받아쓰기(sherpa-onnx)와 말한 사람 판정을 함께 돌린다 |
| `llm/hermes/hermes.py` | 두뇌 연결. 서버가 바로 할 일(볼륨·몸동작·공연·카메라)을 먼저 가르고, 맞장구를 낸 뒤 Hermes API로 넘긴다 |
| `stackchan/names.py` | 소유자 이름표·로봇 이름·부르는 말을 설정 맨 위 `owner`·`assistant` 칸에서 읽는다 |
| `stackchan/speaker.py` | 목소리 유사도로 이름표를 정해 사용자 말 앞에 붙인다 |
| `stackchan/gate.py` | 문지기. 등록한 목소리가 아니면 가벼운 말만 두뇌로 보낸다 |
| `stackchan/fillers.py` | 받아쓴 말을 규칙으로 보고 맞장구나 바로 답할 인사를 고른다 |
| `stackchan/hold.py` | 덜 끝난 말 조각을 들고 있다가 이어진 말 앞에 붙인다 |
| `stackchan/barge.py` | 로봇이 말하는 중 사람이 말하면 로봇 말을 먼저 멈춘다. 여러 사람이 있으면 멈추는 기준을 바꾼다 |
| `stackchan/rhythm.py` | 짧은 물음에 바로 답하고, 이어 듣기가 같은 말에 두 번 답하지 않게 한다. 턴마다 걸린 시간을 숫자로 남긴다 |
| `stackchan/prefix_fix.py`, `stackchan/terms.py` | 받아쓰기 바로잡기(맨 앞 부르는 말, 영어 용어집) |
| `stackchan/body.py` | 표정·고개·불빛, 몸 움직이기 요청, 카메라로 보기 |
| `stackchan/show.py` | 공연: 소리를 틀며 안무표대로 명령을 보낸다 |
| `stackchan/volume.py` | 말로 볼륨 바꾸기 |
| `stackchan/pacing.py`, `stackchan/hello.py` | 소리 보내기 여유(끊김 방지), 첫 인사 처리 |
| `stackchan/glyphs.py` | 로봇 글꼴에 없는 글자 모양 보내기 |
| `stackchan/devstat.py` | 로봇 상태(Wi-Fi·배터리·왕복 시간) 기록 |
| `stackchan/edge_guard.py` | 바깥 접속 문단속(등록한 기기에만 토큰). 기본 설정에서는 쓰지 않는다 |
| `tts/cache.py` | 맞장구·안내·공연 표시 문장은 미리 만든 소리로 바로 낸다 |
| `tts/azure.py` | 말하기(Azure Speech). 문장마다 따로 만들고 끝에 무음을 붙인다 |
| `tts/typecast.py` | 말하기(타입캐스트). 실패하면 `fallback` 말하기로 넘긴다 |
| `vllm/vision.py` | 로봇 카메라 사진 설명(Azure 배포 모델) |

`docker-compose.yml`이 이 파일들을 이미지 안의 제자리에 읽기 전용으로 연결한다. 어떤 것을 쓸지는 설정 파일의 `type`으로 고른다.

## 설치

준비물: Docker Compose, Hermes Agent(API 서버를 켠 상태), 이 저장소 펌웨어를 올린 스택찬([펌웨어 안내](../firmware/README.md)).

1. 모델을 받아 `models/` 아래에 둔다. 모델은 저장소에 넣지 않는다. 라이선스는 모델마다 다르니 받기 전에 원본 저장소에서 확인한다.

   | 쓰임 | 파일 | 받는 곳 |
   |---|---|---|
   | 받아쓰기 | `sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/` (압축을 푼 폴더) | [sherpa-onnx asr-models 릴리스](https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17.tar.bz2). 원본 모델: [SenseVoice](https://github.com/FunAudioLLM/SenseVoice) |
   | 말한 사람 판정 | `speaker/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx` | [sherpa-onnx speaker-recongition-models 릴리스](https://github.com/k2-fsa/sherpa-onnx/releases/tag/speaker-recongition-models)에서 같은 이름의 파일. 원본 모델: [3D-Speaker](https://github.com/modelscope/3D-Speaker) |

   말한 사람 판정을 쓰지 않으려면 설정의 `ASR.SherpaASR.speaker` 칸을 지운다. 그러면 문지기도 함께 꺼지고 누구 말이든 두뇌로 간다.

2. 설정 파일을 만든다.
   ```
   cp data/config.example.yaml data/.config.yaml
   chmod 600 data/.config.yaml
   ```
   `<...>` 자리를 채운다. 사람마다 다른 이름은 맨 위 `owner`·`assistant` 두 칸에서만 정한다. 지시문(`prompt`)은 범용 예시이니 자기 로봇에 맞게 고친다.

3. 이 폴더에 `.env`를 만들고 권한을 600으로 둔다. `.env`는 저장소에 넣지 않는다(`.gitignore`에 있다).
   ```
   BIND_ADDR=127.0.0.1            # 로봇이 붙을 이 컴퓨터의 내부망 주소로 바꾼다
   HERMES_NETWORK=<Hermes 컨테이너가 붙은 Docker 네트워크 이름>
   AZURE_OPENAI_ENDPOINT=<Azure 리소스 주소>
   AZURE_OPENAI_API_KEY=<Azure 키>
   # TYPECAST_API_KEY=<타입캐스트 키>   # 타입캐스트 말하기를 쓸 때만
   ```
   Docker 네트워크 이름은 `docker network ls`로 찾는다.

4. 소유자 목소리를 등록한다. 녹음 몇 개(조용한 곳에서 2~5초씩)로 등록 파일을 만든다. 등록 파일은 목소리 특징값이라 저장소에 넣지 않는다.
   ```
   uv run --no-project --with sherpa-onnx==1.13.8 --with numpy python tools/speaker_tool.py enroll <모델.onnx> data/speaker/enroll.json <이름표> <녹음.wav> [...]
   ```
   `<이름표>`는 설정의 `owner.name`과 같아야 한다. `speaker_tool.py score`로 자기 녹음의 점수를 보고 `accept`·`reject` 값을 맞춘다.

5. 서버를 띄운다.
   ```
   docker compose up -d
   docker compose logs -f
   ```

6. 로봇을 연결한다. 펌웨어를 빌드할 때 `CONFIG_OTA_URL`을 `http://<BIND_ADDR>:8003/xiaozhi/ota/`로 적는다(`../firmware/build-official-stackchan.sh` 참고). 설정의 `server.websocket`·`server.vision_explain`도 같은 주소로 맞춘다. 첫 접속 때 로봇은 OTA 응답으로 받은 토큰을 붙여 대화 연결을 연다.

## Hermes 연결

- 설정 `LLM.Hermes.base_url`은 Hermes API 서버 주소다. 같은 Docker 네트워크에 있으면 `http://hermes:8642/v1`처럼 컨테이너 이름으로 적는다. 컨테이너 이름이 다르면 고친다.
- `api_key`에는 Hermes 쪽 `API_SERVER_KEY` 값을 적는다. `model_name`은 Hermes에서 음성용으로 정한 모델 이름이다.
- 지시문 틀(`data/prompt-template.txt`)은 `{{base_prompt}}` 한 줄로 둔다. 시각처럼 요청마다 바뀌는 값을 넣으면 Hermes가 매번 새 대화로 본다.
- 음성 서버는 Hermes를 부르기만 한다. Hermes가 어떤 도구를 쓸 수 있는지는 Hermes 설정에서 정한다.

## 최소 권한

로봇 곁에서 말하는 사람은 누구나 서버에 말을 보낼 수 있다. 그래서 아래처럼 막아 둔다.

- 포트는 `.env`의 `BIND_ADDR` 주소에만 연다. 값을 비우면 이 컴퓨터 안(127.0.0.1)에서만 열린다. 공유기 포트 열기나 터널로 인터넷에 내놓지 않는다. 바깥 접속용 `edge_guard`는 기본 설정에서 꺼 두었다.
- 서버 기기 인증(`server.auth.enabled: true`)을 켠다. 토큰 없이 받을 기기(`allowed_devices`)에는 시험용 가짜 로봇만 둔다.
- 키는 설정 파일이 아니라 `.env`로 넘기고 `.env`와 `data/.config.yaml`의 권한을 600으로 둔다.
- 얹는 코드와 모델은 읽기 전용으로 연결하고, 컨테이너는 `no-new-privileges`로 권한 상승을 막는다.
- Hermes는 같은 Docker 네트워크로만 부른다. 음성용 모델이 쓸 수 있는 Hermes 도구는 로봇 곁의 누구에게나 허락해도 되는 것만 둔다. 문지기는 말을 걸러 줄 뿐 Hermes 권한을 대신하지 않는다.
- 문지기의 '모두에게 열기' 말(`open_phrases`)은 비워 두었다. 비어 있으면 열리지 않는다. 쓰려면 남이 짐작하기 어려운 말로 정한다.
- `delete_audio: true`로 두면 사람 말과 로봇 말의 소리 파일을 쓰고 나서 바로 지운다.

## 설정 안내

### 옛 펌웨어

이 저장소 펌웨어는 진단 도구를 `self.robot.status`라는 이름으로 내고, 서버(`custom/stackchan/devstat.py`)의 기본값도 같다. 진단 도구 이름이 다른 옛 펌웨어를 쓰면 설정 `LLM.Hermes` 칸에 `robot_status_tool: <그 펌웨어의 도구 이름>`을 적는다. 사진 도구 `self.camera.snapshot`이 없는 펌웨어면 `vision.via_chat: false`로 둔다.

### 타입캐스트 말하기

`TTS.CachedTTS.inner`를 아래처럼 바꾼다. 키는 환경 변수 `TYPECAST_API_KEY`로 받는다. `emotion`은 `smart`(앞사람 말을 보고 고름), `happy` 같은 감정 이름(세기는 `emotion_intensity`), 비움 중 하나다. `fallback`은 타입캐스트가 실패할 때(402 크레딧 부족, 429, 5xx, 연결 오류, 키 오류) 대신 말할 설정이다.

```yaml
inner:
  type: typecast
  voice_id: <타입캐스트 목소리 id>
  emotion: smart
  pause_ms: 250
  fallback: {type: azure, voice: ko-KR-SunHiNeural, rate: "+10%", pause_ms: 250, output_dir: tmp/}
  output_dir: tmp/
```

### 공연 안무표

곡마다 `data/show/<곡 id>.json`(안무표)과 `data/show/<곡 id>.wav`(소리)를 두고 설정 `show.songs`에 적는다. 저장소에는 가상 박자로 만든 안무표 두 개(`example.json`, `dance.json`)만 있고 소리 파일은 없다. 소리 파일이 없는 곡은 서버가 시작할 때 공연 목록에서 빠진다.

```json
{"id": "example", "length_ms": 6000, "events": [
  [0,    "face", {"emotion": "happy"}],
  [0,    "led",  {"r": 0, "g": 120, "b": 60}],
  [1000, "head", {"yaw": -40, "pitch": 15, "speed": 700}],
  [3000, "fx",   {"effect": "rainbow", "r": 0, "g": 0, "b": 0, "ms": 1000}]
]}
```

`events`는 시각(ms) 순서로 적는다. `head`는 `pitch`가 꼭 있어야 하고 `yaw`를 빼면 좌우는 그대로 둔다. 고개는 설정 `head_lead_ms`만큼 먼저 보낸다. `fx`는 펌웨어의 `self.robot.led_effect` 도구가 있어야 한다.

### 말 끼어들기와 대화 박자

로봇이 말하면서 듣는 펌웨어(듣기 방식 `realtime`)에서만 동작한다. 폰의 누르고 말하기(`manual`), 기존 `auto`, 얼굴 터치로 듣기를 끈 동안, 공연 중에는 기존 동작 그대로다. 설정 `ASR.SherpaASR` 칸에 아래를 적는다. 칸이 없으면 모두 꺼진 것과 같다.

```yaml
barge:
  enabled: true            # 사람 말소리가 이어지면 받아쓰기 전에 로봇 말을 먼저 멈춘다
  rhythm_enabled: true     # 짧은 물음에 바로 답하고, 이어 듣기가 같은 말에 두 번 답하지 않게 한다
  multi:
    enabled: true          # 다른 사람 목소리가 여럿 들리면 주변 말소리로는 멈추지 않는다
    sound_stop: false
```

- 다시 듣기 신호가 와도 서버가 이미 받은 소리는 보존한다. 로봇 목소리와 겹친 첫마디는 빠지거나 잘못 받아써질 수 있으며, 다시 인식해 되살리는 기능은 없다. 그 말도 이름표와 문지기를 거친다. 짧아도 직전 말의 소유자 이름표를 이어받지 않으므로, 끼어들어 멈췄다는 이유로 권한이 생기지 않는다.
- '그만', '잠깐'처럼 멈추라는 말만 하면 로봇은 멈추기만 하고 답하지 않는다. 로봇이 방금 하던 문장과 같은 말은 덜 지워진 로봇 소리로 보고 버린다.
- 여러 사람 상태에서는 등록한 소유자 목소리, 부르는 말(설정 `assistant.call_words`)로 시작하거나 끝나는 말, '그만'류로만 멈춘다. 부르는 말로 멈춘 말도 이름표는 판정 그대로 둔다.
- 이 기능이 새로 남기는 기록에는 숫자(말 길이, 걸린 초)와 이름표만 들어간다. 받아 적은 글과 소리는 남기지 않는다.

업데이트할 때는 `docker-compose.yml`, `custom/asr/sherpa_ko.py`, `custom/tts/cache.py`와 `custom/stackchan/`의 변경 파일과 새 파일을 모두 반영하고, 기존 `data/.config.yaml`은 덮어쓰지 않고 위 칸만 손으로 더한다. 기존 사용자는 설정 최상위에 `mcp_forward_speaker: false`도 넣는다. `sherpa_ko.py`와 `cache.py`는 파일 하나씩 연결했으므로 `docker compose up -d --force-recreate`로 컨테이너를 다시 만든다. 예시에서는 세 기능이 모두 켜져 있다. 문제를 진단할 때는 `enabled`만 켜고 로봇 말 멈춤을 확인한 뒤 `rhythm_enabled`, `multi.enabled`를 하나씩 켜 보면 원인을 나눠 보기 쉽다.

### 0.9.9로 옮길 때

- [업데이트와 복구 순서](../docs/setup.md)를 먼저 확인한다. 기기와 주고받는 음성은 Opus를 유지한다. 이 구성은 `sherpa_ko`를 쓰므로 공식 발표의 메모리 절감 폭을 그대로 기대할 수 없다.
- 0.9.9는 공식 Sherpa 디코더로 받아쓴다. 한국어 고정과 화자 판정은 유지한다. 서로 다른 연결은 동시에 받아쓰고, 같은 연결은 먼저 한 말의 화자 판정까지 마친 뒤 다음 말을 처리한다. `decode_in_thread`는 0.9.9에서 지정할 필요가 없다. 0.9.8에서만 이 값을 `true`로 두면 기존 전용 스레드로 처리한다.
- 0.9.9용 디코더를 호출할 때는 받아쓴 문장을 디버그 로그에 적지 않는다. 공식 서버의 다른 처리 단계에서는 대화 내용이 로그에 남을 수 있으므로 로그를 공유하기 전에 확인한다.
- 0.9.9는 다시 듣기를 시작할 때 처리 대기 중인 소리도 비운다. 끼어든 사람이 아직 말하고 있다면 같은 발화의 대기 음성을 지킨다. 화면을 눌러 듣기를 끄거나 다른 모드로 바꾸면 지난 말을 다시 살리지 않는다.
- `CachedTTS`(`type: cache`)는 0.9.9의 공식 문장 분리 규칙에서 숫자 사이의 `.`과 `:`도 보호한다. 0.9.8은 이 규칙이 없어 이전 보완 코드를 쓴다. `3.`으로 끝나는 조각은 다음 글자나 답변 종료 신호가 올 때까지 기다린다. `3.4`처럼 공백 없이 두 숫자가 이어지면 한 수로 본다. 음성 합성 모델을 `cache` 없이 직접 쓰면 이 처리를 거치지 않는다.
- 0.9.9의 MCP 접속점은 기본적으로 도구 호출에 인식한 화자 정보를 덧붙일 수 있다. 예시 설정의 `mcp_forward_speaker: false`는 화자 ID와 이름을 별도 메타데이터로 보내지 않도록 한다. 소유자 목소리 판정과 문지기는 그대로 사용한다.

## 제한

- 0.9.8과 0.9.9의 공식 코드를 불러 오프라인에서 시험했다. 개발 환경에서는 0.9.9 컨테이너에 실제 StackChan을 연결해 말로 답을 멈추는 것을 확인했다. 공개 예시를 이용한 신규 설치 전체나 외부 합성 모델의 발음과 지연을 검증한 것은 아니다.
- 받아쓰기·맞장구 규칙·볼륨 말 알아듣기는 한국어에 맞췄다.
- 문지기는 Azure 결정 모델을 부른다. 키나 주소가 없으면 문지기가 꺼지고 누구 말이든 두뇌로 간다.
- 목소리 판정은 틀릴 수 있다. 가족처럼 목소리가 비슷하면 점수가 겹친다.
- 서버 기본 인증만으로는 자기 로봇만 받게 할 수 없다. 로봇의 토큰 인증(`server.auth`)을 함께 쓴다.
- 말 끼어들기와 대화 박자는 가짜 소리와 가짜 모델로 시험했다. 실제 방의 울림, 마이크 거리, 기기의 에코 제거 성능에 따라 멈추는 기준(`barge.min_voice_ms`, `barge.guard_ms`)을 맞춰야 할 수 있다. 기기가 에코 제거(AEC)를 알려 오는 연결은 원본이 이미 끊으므로 겹쳐 끊지 않는다.
- 여러 사람 상태는 목소리 판정을 켠 경우(`speaker` 칸)에만 들어간다. 판정이 틀리면 소유자 말을 [다른 사람]으로 세거나 그 반대가 될 수 있다.

## 오프라인 시험

서버·로봇·외부 API 없이 돈다. 저장소 맨 위에서 실행한다.

```
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_public.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_fillers.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_show.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_speakable.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_terms.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_volume.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_typecast.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_prefix_fix.py
uv run -q --no-project --with pyyaml --with loguru --with requests python voice-server/tools/test_env.py
```

말 끼어들기, 대화 박자와 문장 나누기 시험은 원본 서버 코드를 불러 실행한다. [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server) v0.9.9(이전 판 비교는 v0.9.8)의 `main/xiaozhi-server/core` 폴더를 따로 받아 두고 그 경로를 `REF_CORE`로 알려 준다. 원본 코드는 이 저장소에 넣지 않는다. 경로를 찾지 못하면 시험이 안내를 보여 주고 종료 코드 2로 끝난다.

```
REF_CORE="<v0.9.9 core 폴더>" uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy python voice-server/tools/test_barge18.py
REF_CORE="<v0.9.9 core 폴더>" uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy python voice-server/tools/test_multi18.py
REF_CORE="<v0.9.9 core 폴더>" uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy python voice-server/tools/test_rhythm18.py
REF_CORE="<v0.9.9 core 폴더>" uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy python voice-server/tools/test_segments.py
```

| 시험 | 보는 것 |
|---|---|
| `test_public.py` | 설정 예시·compose·안무표 모양, 공개 목록에 개인 흔적이 없는지 |
| `test_fillers.py` | 예문이 기대한 맞장구 규칙으로 가는지 |
| `test_show.py` | 공연 부르는 말 판정, 가짜 로봇으로 안무표 진행·멈춤·볼륨 되돌리기 |
| `test_speakable.py` | 영어 'a.m.'·'p.m.' 읽기 고침 |
| `test_terms.py` | 용어집 바로잡기 |
| `test_volume.py` | 말로 볼륨 바꾸기 |
| `test_typecast.py` | 타입캐스트 요청 본문·감정·쉼·대신 말하기(가짜 연결) |
| `test_prefix_fix.py` | 맨 앞 부르는 말 바로잡기 |
| `test_env.py` | 도구가 쓰는 `.env` 읽기 |
| `test_segments.py` | 합성기에 넘길 소수·버전·금액·시각이 조각 경계에서 갈라지지 않는지, 남은 글·맞장구 처리 |
| `test_barge18.py` | 중단과 첫마디 보존, 화자 판정과 연결별 응답 순서, 취소·듣기 꺼짐·공연·잡음, 버전별 받아쓰기와 디버그 로그 |
| `test_multi18.py` | 여러 사람 상태 들어가기·풀기, 주변 말소리에 멈추지 않음, 소유자 목소리 빠른 멈춤, 부르는 말·'그만' |
| `test_rhythm18.py` | 짧은 물음 바로 답하기, 이어 듣기 두 번 답 막기, 멈춤·듣기 꺼짐 뒤 묵은 조각 버리기, 조각 이름표 합치기, 시간 기록 |

## 다른 도구 (`tools/`)

| 도구 | 하는 일 |
|---|---|
| `fake_robot.py <녹음> [...]` | 녹음 파일을 로봇처럼 서버에 보내고 단계별 시간을 잰다. 주소는 환경 변수 `XZ_URL` |
| `talk.html` | 브라우저에서 마이크로 서버와 대화한다 |
| `speaker_tool.py` | 목소리 등록, 점수 확인 |
| `glyphs_check.py` | 로봇 글꼴에 없는 글자를 찾는다 |

## 알아 둘 것

- 파일 하나로 연결한 코드(`asr/`, `tts/`, `vllm/`)나 compose를 고친 뒤에는 `docker compose up -d --force-recreate`로 다시 만든다. 폴더째 연결한 `stackchan/`, `llm/hermes/`와 `data/` 설정은 `docker compose restart`로 반영된다.
- 이 폴더를 옮기면 컨테이너를 다시 만든다. 서버가 도는 채로 폴더만 옮기면 재시작 때 Docker가 예전 자리에 빈 폴더를 만든다.
- 코드에는 사람 이름을 넣지 않는다. 이름은 설정 맨 위 두 칸에서 읽는다.
