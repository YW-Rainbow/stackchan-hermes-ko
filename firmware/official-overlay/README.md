# 공식 펌웨어 위에 얹는 층

공식 `m5stack/StackChan`의 `firmware/` 위에 적용하는 패치와 스킨 소스입니다. 적용 순서와 각 패치를 적용할 폴더는 `../tools/apply-picture-overlay.sh`의 `STEPS`가 정본입니다. 기준 버전은 `../README.md`의 '출처와 기준 버전'에 있습니다.

## 패치

| 순서 | 파일 | 적용할 폴더 | 하는 일 |
|---|---|---|---|
| 1 | `picture-skin.patch` | 저장소 뿌리 | 그림 얼굴 스킨을 켜는 설정 `CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE`(기본 꺼짐)와 스킨 연결 |
| 2 | `device.patch` | 저장소 뿌리 | 상태 불빛 6개, 감정 색, 불빛 효과 도구 `self.robot.led_effect`, 쓰다듬으면 분홍 불빛, 대화가 끝나고 120초 조용하면 잠들기, 대기 움직임 Low 단계 완화, 얼굴 8세트 표정, 진단 도구 `self.robot.status` |
| 3 | `xiaozhi-chat.patch` | `firmware/xiaozhi-esp32` | 호출어 끄기, 대화를 끝내는 터치는 듣기만 멈추고 연결 유지, 잠들 때 연결 닫기 |
| 4 | `esp-ml307-psram-tasks.patch` | `firmware/components` | 통신 부품 받기 작업의 스택을 PSRAM에 두기(아래) |
| 5 | `12-photo-ram-sfx.patch` | `firmware` | 효과음(`../sfx/`), 사진 압축 작업 버퍼를 PSRAM 먼저, SIM 음성 안내 빼기 |
| 6 | `13-no-wakenet.patch` | `firmware` | 호출어 엔진을 만들지 않아 메모리 아끼기 |
| 7 | `14-snapshot.patch` | `firmware` | 마지막 사진을 JPEG로 만들어 대화 연결로 서버에 돌려주기 |
| 8 | `15-servo-timing.patch` | `firmware` | 대화 중에도 20ms마다 고개를 실제 지난 시간만큼 움직이기 |
| 9 | `16-lipsync.patch` | `firmware` | 스피커로 내보내는 소리 크기로 입 모양 고르기 |
| 10 | `17-faces.patch` | `firmware` | 화난 얼굴, 어지러운 얼굴(말하는 동안 7색 불빛) 더하기 |
| 11 | `18-device-aec.patch` | `firmware` | StackChan에서도 기기 반향 제거를 선택할 수 있게 합니다. 실제 사용 여부는 `CONFIG_USE_DEVICE_AEC`로 정합니다 |

- 기기 쪽에 더한 코드는 `namespace sc_picture_ext`에 둡니다. 공식 코드에 이미 `stackchan::addon`(`json/json_helper.h`, `addons/neon_light/neon_light.h`)이 있어서 `addon`이라는 이름을 쓰면 `head_pet.h`·`stackchan_display.cc`에서 'reference to addon is ambiguous' 빌드 오류가 납니다.
- `esp-ml307-psram-tasks.patch`: 대화 연결(wss)이 열린 채 두 번째 https 연결(사진 올리기)을 열 때, 내부 RAM이 조각나 `Failed to create receive task`가 나던 문제를 고칩니다. 관리 부품을 직접 고치면 해시 검사에 걸리므로 적용 도구가 `managed_components/78__esp-ml307`을 `components/78__esp-ml307`로 복사한 뒤 사본에 적용합니다(빌드는 'Using component placed at …'로 사본을 씁니다). 받기 작업은 끝나면 멈춰 있고 `Disconnect()`가 `vTaskDeleteWithCaps`로 지웁니다. 작업이 스스로 지우면 IDF가 내부 RAM에 정리 작업을 만들다 실패할 때 abort 합니다. 받기 작업 안에서는 저장장치에 쓰지 않습니다(MCP 도구와 서버 메시지 처리는 메인 작업으로 넘깁니다).
- 적용 도구는 효과음 5개를 복사하고 `gen_lang.py`로 `lang_config.h`를 다시 만듭니다(`../sfx/README.md`).

## 그림 얼굴 스킨 (`main/stackchan/avatar/skins/picture/`)

공식 얼굴은 왼눈·오른눈·입 부품의 값(열림 정도, 위치, 표정)을 바꿔 가며 도형으로 그립니다. 이 스킨은 같은 값을 받아 미리 만든 그림 조각을 고릅니다.

- 바탕 1장(320×240) 위에 표정별 눈 조각과, 입 모양·표정별 입 조각을 얹습니다.
- 공식 동작(깜빡임, 말할 때 입, 쓰다듬기, 흔들림, 가만히 있을 때 표정)은 고치지 않습니다. 그 동작들이 부품에 주는 값을 그림 조각으로 바꿔 보여 줍니다.
- 음성 대화 화면의 얼굴에만 씁니다. 다른 앱(아바타 따라 하기, 춤, 리모컨)은 공식 얼굴 그대로입니다.
- 그림 조각은 `assets/picture_assets.{c,h}`에 둡니다. 공개 샘플은 `faces/sample/make_skin.mjs`가 만듭니다. `picture_assets.h`가 없을 때만 `legacy_assets.h`(선택 파일, 이 공개본에는 없음)를 찾습니다.

| 공식 동작이 주는 값 | 그림 얼굴이 고르는 조각 |
|---|---|
| 표정(기본·기쁨·화남·슬픔·의심·졸림 등) | 표정별 눈 조각과 입 조각 |
| 눈 열림 30 이하(깜빡임은 25) | 감은 눈 |
| 눈 위치가 좌우로 10 이상(가만히 있을 때 표정) | 곁눈(왼쪽·오른쪽) |
| 눈 숨김(흔들림) | 감은 눈 |
| 입 열림 0~11 / 12~34 / 35~49 / 50~64 / 65 이상 | 표정의 다문 입 / 반 / 이 / 오 / 아 |

## 손으로 적용하기

`../build-picture-sample.sh`가 아래 1~4를 한 번에 합니다.

1. 공식 저장소를 받고 `firmware/`에서 `python3 fetch_repos.py`로 의존 저장소를 받습니다. 관리 부품을 받으려면 `idf.py reconfigure`를 한 번 합니다.
2. `../tools/apply-picture-overlay.sh check <공식 저장소>`가 통과하면 `apply`를 합니다.
3. 그림 조각을 만듭니다: `node faces/sample/make_skin.mjs <공식 firmware>/main/stackchan/avatar/skins/picture/assets [미리보기.png]`.
4. `sdkconfig.defaults.local`에 `CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE=y`와 `CONFIG_USE_DEVICE_AEC=y`를 넣고 [빌드 안내](../README.md)를 따릅니다. 기존 `sdkconfig`를 그대로 쓰면 설정이 반영되지 않을 수 있습니다.

공식 펌웨어가 새로 나오면 새 소스에 `check`를 먼저 돌리고, 맞지 않는 패치만 새 소스에 맞춰 다시 만듭니다.
