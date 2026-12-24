# 설치와 구조

[처음 화면](../README.md) · 설치와 구조 · [답이 늦을 때](response-speed.md) · [엉뚱하게 반응할 때](listening.md) · [고개·눈·입·불빛과 공연](body.md)

이 문서는 저장소가 공식 소스, 패치, 개인 설정을 어떻게 구분하는지 설명하고, 처음 설치부터 공식 업데이트를 따라가는 방법까지 안내합니다. 명령 하나하나는 [음성 서버 안내](../voice-server/README.md)와 [펌웨어 안내](../firmware/README.md)에 있습니다.

## Hermes에게 설치와 관리를 맡기려면

[README의 설치 요청문](../README.md)을 평소 쓰는 Hermes에 전달하세요. Hermes가 작업 사본에서 [설치·운영 지침](../skills/stackchan-hermes-ko/SKILL.md)을 직접 읽으면 첫 설치에 별도 스킬 등록은 필요하지 않습니다.

이후 대화에서도 스킬을 쓰려면 내용을 먼저 검토하세요. 저장소가 공개된 뒤 기본 브랜치가 `main`이라면 기존 Hermes의 터미널에서 다음 명령으로 등록할 수 있습니다. 다른 브랜치를 쓰면 URL의 `main`을 바꿉니다.

```bash
hermes skills install https://raw.githubusercontent.com/YW-Rainbow/stackchan-hermes-ko/main/skills/stackchan-hermes-ko/SKILL.md
hermes skills list
```

목록에서 `stackchan-hermes-ko`를 확인하고 새 대화에서 “StackChan 스킬로 응답이 늦는 원인을 확인해 줘”처럼 요청합니다. 이 명령은 스킬만 등록합니다. 음성 서버 설치나 로봇 펌웨어 변경은 별도 작업입니다. [Hermes 스킬 공식 안내](https://hermes-agent.nousresearch.com/docs/user-guide/features/skills)

## 저장소는 공식 소스를 넣지 않고 패치와 추가 코드만 넣습니다

이 저장소의 파일은 세 가지로 구분됩니다. 공식 소스는 저장소에 넣지 않고, 사용자가 빌드하거나 서버를 띄울 때 공식 저장소에서 받습니다. 그래서 공식 소스가 바뀌어도 이 저장소에서 바뀐 부분만 다시 맞추면 됩니다.

| 구분 | 들어 있는 곳 | 누가 만드는가 |
|---|---|---|
| 공식 소스 | 펌웨어는 m5stack/StackChan의 고정 커밋과 그 저장소가 받는 xiaozhi-esp32, 음성 서버는 xiaozhi-esp32-server 공식 이미지 `server_0.9.9` | 원본 저장소 |
| 이 저장소의 패치와 추가 코드 | `firmware/official-overlay/`의 패치와 그림 얼굴 스킨, `voice-server/custom/`의 서버 코드, `faces/sample/`의 얼굴 조각 생성기 | 이 저장소 |
| 개인 설정 | `voice-server/data/.config.yaml`, `voice-server/.env`, 목소리 등록 파일, 받은 모델, 펌웨어의 `sdkconfig.defaults.local` | 설치하는 사람. 저장소에 넣지 않습니다 |

- 펌웨어 패치는 `firmware/tools/apply-picture-overlay.sh`가 정해진 순서로 적용합니다. 순서는 이 스크립트의 `STEPS`에 적혀 있고, 패치마다 하는 일은 [패치 목록](../firmware/official-overlay/README.md)에 있습니다.
- 음성 서버는 공식 이미지 안의 파일을 고치지 않습니다. `voice-server/docker-compose.yml`이 `custom/` 파일을 이미지 안의 정해진 위치에 읽기 전용으로 연결하고, 설정 파일의 `type` 값으로 어떤 코드를 쓸지 고릅니다.
- 사람마다 다른 이름은 설정 맨 위 `owner`와 `assistant` 두 칸에서만 정합니다. 서버 코드는 이름을 이 두 칸에서 읽습니다.
- 개인 설정 파일은 `.gitignore`에 들어 있습니다. 저장소를 포크해서 고칠 때도 이 파일들은 올라가지 않습니다.

## 설치는 음성 서버, 펌웨어, 목소리 등록 순서로 합니다

준비물은 Docker Compose를 쓸 수 있는 컴퓨터나 NAS, API 서버를 켠 Hermes Agent, USB-C로 연결할 PC, StackChan(CoreS3) 로봇입니다.

1. 음성 서버 컴퓨터에 받아쓰기 모델과 목소리 판정 모델을 받습니다. 받는 곳은 [음성 서버 안내](../voice-server/README.md)의 '설치'에 있습니다. 모델은 저장소에 들어 있지 않습니다.
2. `voice-server/data/config.example.yaml`을 `data/.config.yaml`로 복사하고 `<...>` 자리를 채웁니다. 키와 주소는 `voice-server/.env`에 적고, 두 파일의 권한을 600으로 바꿉니다.
3. `docker compose up -d`로 서버를 띄우고 `docker compose logs -f`로 오류가 없는지 봅니다.
4. 펌웨어를 빌드합니다. 처음에는 `firmware/build-picture-sample.sh`로 샘플 빌드가 끝까지 되는지 확인합니다. 이 빌드는 서버 주소가 `example.invalid`라서 대화는 되지 않습니다.
5. [펌웨어 안내](../firmware/README.md)에 따라 `sdkconfig.defaults.local`에 본인의 `CONFIG_OTA_URL`과 `CONFIG_USE_DEVICE_AEC=y`를 지정합니다. 샘플 설정이 남지 않도록 다시 빌드하고 결과를 확인합니다.
6. 로봇에 올리기 전에 지금 펌웨어 전체를 백업합니다. 백업 파일에는 Wi-Fi 비밀번호와 서버 정보가 들어 있으므로 공유하지 않는 편이 안전합니다. 올리기와 되돌리기 명령은 [펌웨어 안내](../firmware/README.md)의 '로봇에 올리기'에 있습니다.
7. 로봇 마이크로 소유자 목소리를 녹음해 등록합니다. 다른 마이크로 등록하면 같은 사람이어도 점수가 낮게 나올 수 있습니다. 자세한 이유는 [엉뚱하게 반응할 때](listening.md)에 있습니다.

## Hermes는 같은 Docker 네트워크에서 OpenAI 호환 API로 연결합니다

음성 서버의 `custom/llm/hermes/hermes.py`는 xiaozhi 서버의 OpenAI 호환 연결을 이어받아 Hermes API 서버에 답을 stream으로 요청합니다.

| 설정 (`LLM.Hermes`) | 넣을 값 |
|---|---|
| `base_url` | Hermes API 서버 주소. 같은 Docker 네트워크면 `http://hermes:8642/v1`처럼 컨테이너 이름으로 적습니다 |
| `api_key` | Hermes 쪽 `API_SERVER_KEY` 값 |
| `model_name` | Hermes에서 음성용으로 정한 모델 이름 |
| `reasoning_effort` | 이 로봇의 요청에만 싣는 생각 단계. 기본 예시는 `low`이고, 지우면 Hermes 설정을 따릅니다 |
| `timeout` | 연결 3초, 읽기 90초가 기본 예시입니다 |

- `.env`의 `HERMES_NETWORK`에 Hermes 컨테이너가 붙은 Docker 네트워크 이름을 적습니다. 이름은 `docker network ls`로 찾습니다.
- 지시문 틀 `data/prompt-template.txt`는 `{{base_prompt}}` 한 줄만 남깁니다. xiaozhi 서버의 기본 틀은 요청마다 현재 시각을 지시문에 넣는데, 그러면 Hermes가 요청마다 새 대화로 보고 앞 대화의 캐시를 쓰지 못합니다.
- 음성 서버는 Hermes를 부르기만 합니다. 음성용 모델이 어떤 도구를 쓸 수 있는지는 Hermes 설정에서 정합니다. 로봇 곁의 누구나 말을 걸 수 있으므로, 누구에게 허락해도 되는 도구만 고르는 편이 안전합니다.

## 얼굴은 같은 크기의 그림 8장으로 바꿉니다

얼굴 그림을 바꾸는 방법은 [샘플 얼굴 안내](../faces/sample/README.md)의 '자기 얼굴로 바꾸기'에 있습니다.

1. `faces/sample/` 폴더를 `faces/` 아래 새 폴더로 통째로 복사합니다.
2. 같은 파일 이름으로 320×240 PNG 8장을 그립니다. 모든 그림의 배경과 얼굴 윤곽은 `base.png`와 같아야 하고 눈과 입만 달라야 합니다.
3. 복사한 폴더에서 `node --test`를 돌려 눈·입 영역과 이음새를 확인합니다.
4. `make_skin.mjs`로 펌웨어 쪽 `assets` 폴더에 조각을 만들고 다시 빌드합니다.

그림 조각은 압축하지 않은 RGB565 자료라서, 눈과 입 영역이 크거나 서로 다른 그림이 많으면 펌웨어 앱 크기도 커집니다.

## 기존 사용자가 개선판 18로 업데이트하려면

| 고를 범위 | 달라지는 점 |
|---|---|
| 서버만 | 음성 서버가 0.9.9로 바뀌고, 숫자 읽기와 화자 정보 전송 설정이 바뀝니다. 이전 펌웨어에서는 말로 끼어들기가 켜지지 않습니다 |
| 서버와 기기 | 로봇이 말하면서 들을 수 있어 말로 끼어들 수 있습니다. 서버를 먼저 바꾸고 기기를 바꿉니다 |

답을 말로 멈출 수 있어도 로봇 목소리와 겹친 첫마디는 빠질 수 있습니다. [듣기 안내](listening.md#대화-도중에-말로-끼어들려면)에서 동작과 한계를 먼저 확인하세요.

### 먼저 보관할 것

아래 파일에는 키, 서버 주소, Wi-Fi 정보가 들어 있을 수 있으므로 비공개 폴더에 보관합니다.

- **서버**: 지금 쓰는 `docker-compose.yml`, `custom/`, `data/`, `.env`와 `server_0.9.8` 이미지
- **기기까지 바꿀 때**: 펌웨어 빌드에 쓴 `sdkconfig`와 `sdkconfig.defaults.local`, 이전 빌드 폴더. 이전 빌드 폴더가 있어야 Windows 도구의 `되돌리기.bat`을 준비할 수 있습니다

### 서버 업데이트

1. 별도 사본에서 `voice-server/docker-compose.yml`의 이미지 태그와 `voice-server/custom` 변경을 반영합니다. 기존 `data/.config.yaml`은 새 예시로 덮어쓰지 않습니다.
2. 기존 `data/.config.yaml`에서 다음을 확인합니다.
   - 설정 최상위에 `mcp_forward_speaker: false`를 넣습니다. `ASR`이나 `server` 안에 넣지 않습니다. 외부 MCP 접속점에 화자 이름과 ID를 덧붙이는 기능을 끄는 설정입니다.
   - 말로 끼어들려면 [새 예시](../voice-server/data/config.example.yaml)의 `ASR.SherpaASR` 아래 `barge`를 병합하고, `assistant.call_words`와 소유자 목소리 등록을 확인합니다.
   - `decode_in_thread`가 있으면 그대로 둡니다. 0.9.9에서는 필요 없지만 0.9.8로 돌아갈 때 씁니다.
3. [오프라인 시험](../voice-server/README.md#오프라인-시험)을 먼저 실행합니다.
4. 진행 중인 대화를 마치고 서버를 전환합니다. 전환하는 동안 로봇의 연결이 끊어집니다. Hermes 같은 에이전트에게 맡겼다면 전환을 승인한 뒤 실행하게 하세요.

   ```sh
   cd voice-server
   docker compose config --quiet
   docker compose pull xiaozhi-esp32-server
   docker compose up -d --force-recreate
   docker compose ps
   docker compose logs --tail 100
   ```

   받아쓰기 코드는 파일 단위로 연결되어 있어 컨테이너를 새로 만들어야 반영됩니다. 로그에는 대화 내용이 남을 수 있으므로 로컬에서만 확인합니다.

### 기기 업데이트

1. 새 공식 소스 사본에 18번까지 패치를 적용합니다. 17번까지 적용한 소스에 이어서 적용하지 않습니다.
2. 기존 개인 스킨과 자기 서버 주소를 반영하고 `CONFIG_USE_DEVICE_AEC=y`를 켜서 [빌드](../firmware/README.md#자기-서버-주소로-빌드하기)합니다. `example.invalid` 샘플 빌드로는 대화할 수 없습니다.
3. 본체 옆면 USB-C로 연결하고 기기 전체를 백업합니다. 대상 기기를 확인한 뒤 앱을 올립니다. Windows에서는 공식 esptool을 따로 준비해 [배치파일](../firmware/pc/README.md)을 쓸 수 있고, 다른 환경에서는 [펌웨어 안내](../firmware/README.md#로봇에-올리기)를 따릅니다. 에이전트에게 맡겼다면 기기에 쓰기 전에 승인합니다.
4. 화면을 눌러 대화를 시작합니다. 긴 답 도중 “잠깐만”, 새 질문, 주변 대화, 화면 터치로 듣기 중단을 각각 시험합니다. 답이 멈췄는지와 첫마디까지 받아썼는지는 따로 확인하세요.

### 문제가 생기면 되돌리는 순서

앞 단계에서 해결되면 다음 단계는 하지 않습니다.

1. **끼어들기만 문제라면** `data/.config.yaml`의 `ASR.SherpaASR.barge.enabled`를 `false`로 바꾸고 `voice-server/`에서 `docker compose restart`를 실행합니다.
2. **서버가 문제라면** 보관한 `server_0.9.8`용 Compose 파일, `custom/`, 설정을 함께 되돌리고 `docker compose up -d --force-recreate`로 컨테이너를 다시 만듭니다.
3. **기기도 바꿨고 문제가 남는다면** 이전 앱을 다시 설치합니다. Windows의 `되돌리기.bat`은 이전 빌드를 미리 묶어 둔 경우에만 쓸 수 있습니다.
4. **앱을 바꿔도 해결되지 않는다면** 백업해 둔 플래시 전체를 복원합니다. 앱만 바꾸는 3번과 달리 Wi-Fi 설정까지 백업 시점으로 돌아갑니다. [펌웨어 안내](../firmware/README.md#로봇에-올리기)의 전체 복원 명령을 직접 확인하고 실행하세요.

되돌린 뒤에는 소유자와 미등록 화자의 접근 범위를 가상 정보로 다시 확인하세요.

## 공식 업데이트는 직접 확인하고 맞지 않는 패치만 다시 만듭니다

이 저장소에는 자동 업데이트와 웹 설치 화면이 없습니다. 공식 펌웨어나 서버 이미지가 새로 나오면 설치한 사람이 아래 순서로 확인합니다.

### 펌웨어

1. 새 공식 소스를 받은 폴더에 `firmware/tools/apply-picture-overlay.sh check <공식 저장소>`를 돌립니다. 이 명령은 사본에 패치를 적용해 보고 실제 소스는 건드리지 않습니다.
2. 공식 커밋이나 xiaozhi-esp32 커밋이 기준과 다르면 적용 도구가 주의 문구를 냅니다. 이때 `check`에서 실패한 패치만 새 소스에 맞춰 다시 만듭니다.
3. 모두 통과하면 `apply`로 적용하고 빌드합니다. 기준 커밋은 `firmware/build-picture-sample.sh`와 [펌웨어 안내](../firmware/README.md)의 '출처와 기준 버전'에 적혀 있으니 함께 바꿉니다.
4. 로봇에 올리기 전에 백업을 다시 받습니다.

### 음성 서버

1. `voice-server/docker-compose.yml`의 이미지 태그 `server_0.9.9`를 새 태그로 바꿉니다.
2. 새 이미지 안에 `custom/` 파일을 연결하는 위치(`core/providers/...`, `core/stackchan`)가 그대로 있는지 확인합니다. 위치나 내부 함수 이름이 바뀌면 연결한 코드가 불러지지 않습니다.
3. [음성 서버 안내](../voice-server/README.md)의 오프라인 시험을 모두 돌리고, `voice-server/tools/fake_robot.py`로 녹음 파일을 보내 단계별 시간을 확인합니다.
4. 문제가 생기면 교체 전의 이미지 태그·코드·설정을 함께 되돌리고 `docker compose up -d --force-recreate`로 다시 만듭니다.

## AI 코딩 도구로 고칠 때는 고칠 파일과 시험을 함께 알려 줍니다

Claude Code 같은 AI 코딩 도구에 고칠 일을 맡길 때는 아래처럼 알려 주면 공식 소스를 건드리지 않고 이 저장소 안에서만 고치게 할 수 있습니다.

- 고칠 위치를 정확히 알려 줍니다. 말 규칙과 숫자는 대부분 `voice-server/data/.config.yaml`에서 바뀌므로 코드보다 설정을 먼저 고치게 합니다.
- 공식 이미지 안의 파일과 공식 펌웨어 소스는 고치지 말라고 적습니다. 펌웨어를 고쳐야 하면 새 패치 파일로 만들고 `apply-picture-overlay.sh`의 `STEPS`에 넣게 합니다.
- 고친 뒤 돌릴 시험을 함께 적습니다. 음성 서버 시험 목록은 [음성 서버 안내](../voice-server/README.md)의 '오프라인 시험'에, 얼굴 조각 시험은 `node --test faces/sample/`에 있습니다.
- 키, 서버 주소, 목소리 등록 파일은 AI 코딩 도구에 보여 주지 않는 편이 안전합니다. `.env`와 `data/.config.yaml` 대신 `config.example.yaml`을 보고 일하게 합니다.

맡길 때 쓸 수 있는 말의 예입니다.

> `voice-server/data/config.example.yaml`의 `filler_rules`에 '배고파'가 들어간 말이면 "에구 저런."을 내는 규칙을 하나 더해 줘. 코드는 고치지 말고, `voice-server/tools/test_fillers.py`에 예문을 넣어서 시험까지 돌려 줘. 시험이 통과하면 같은 규칙을 내 `data/.config.yaml`에 옮겨 적는 방법을 알려 줘.

`test_fillers.py`는 `config.example.yaml`을 읽습니다. 그래서 규칙을 예시 파일에서 먼저 시험하고, 통과한 규칙을 자기 설정 파일에 옮기는 순서가 편합니다.

> 공연할 때 고개가 박자보다 늦어. `voice-server/custom/stackchan/show.py`가 `head_lead_ms`를 어떻게 쓰는지 읽고, 설정 값만 바꿔서 맞출 수 있는지 먼저 알려 줘.
