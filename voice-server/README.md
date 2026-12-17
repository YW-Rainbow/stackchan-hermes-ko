# 음성 서버

스택찬 로봇이 듣고 말하는 서버다. [xiaozhi-esp32-server](https://github.com/xinnan-tech/xiaozhi-esp32-server)(MIT 라이선스) 공식 이미지 `server_0.9.8`을 그대로 쓰고, 이 폴더의 `custom/` 코드만 이미지 안에 연결한다. 원본 파일은 고치지 않는다. 답을 만드는 두뇌는 Hermes Agent의 API 서버다.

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

## 제한

- `server_0.9.8` 이미지에서만 맞춰 보았다. 다른 버전은 연결하는 파일 자리나 내부 함수가 다를 수 있다.
- 받아쓰기·맞장구 규칙·볼륨 말 알아듣기는 한국어에 맞췄다.
- 문지기는 Azure 결정 모델을 부른다. 키나 주소가 없으면 문지기가 꺼지고 누구 말이든 두뇌로 간다.
- 목소리 판정은 틀릴 수 있다. 가족처럼 목소리가 비슷하면 점수가 겹친다.
- 서버 기본 인증만으로는 자기 로봇만 받게 할 수 없다. 로봇의 토큰 인증(`server.auth`)을 함께 쓴다.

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

## 다른 도구 (`tools/`)

| 도구 | 하는 일 |
|---|---|
| `fake_robot.py <녹음> [...]` | 녹음 파일을 로봇처럼 서버에 보내고 단계별 시간을 잰다. 주소는 환경 변수 `XZ_URL` |
| `talk.html` | 브라우저에서 마이크로 서버와 대화한다 |
| `speaker_tool.py` | 목소리 등록, 점수 확인 |
| `glyphs_check.py` | 로봇 글꼴에 없는 글자를 찾는다 |

## 알아 둘 것

- 파일 하나로 연결한 코드(`asr/`, `tts/`, `vllm/`)나 compose를 고친 뒤에는 `docker compose up -d`로 다시 만든다. 폴더째 연결한 `stackchan/`, `llm/hermes/`와 `data/` 설정은 `docker compose restart`로 반영된다.
- 이 폴더를 옮기면 컨테이너를 다시 만든다. 서버가 도는 채로 폴더만 옮기면 재시작 때 Docker가 예전 자리에 빈 폴더를 만든다.
- 코드에는 사람 이름을 넣지 않는다. 이름은 설정 맨 위 두 칸에서 읽는다.
