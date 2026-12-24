# 펌웨어: 그림 얼굴 StackChan

M5Stack의 공식 StackChan 펌웨어 위에 패치 층을 얹어, 도형으로 그리던 얼굴을 미리 그린 그림 조각으로 바꾸고 불빛·효과음·대화 동작을 더하는 폴더입니다. 공식 소스는 이 저장소에 넣지 않고, 빌드할 때 공식 저장소에서 받은 소스에 패치를 적용합니다.

## 출처와 기준 버전

| 원본 | 쓰는 곳 | 기준 버전 |
|---|---|---|
| [m5stack/StackChan](https://github.com/m5stack/StackChan) `firmware/` (MIT) | 패치를 적용할 공식 펌웨어 | 커밋 `28b9f0c8bd6acd81cb3c70f1a93c3e373b39d400`(펌웨어 v1.6.2) |
| [78/xiaozhi-esp32](https://github.com/78/xiaozhi-esp32) (MIT) | 공식 `firmware/repos.json`이 받는 음성 대화 부분 | 커밋 `49b4380b3faa0ceadd28a3e78aaf0f311c46c57e` |
| [espressif/esp-idf](https://github.com/espressif/esp-idf) | 빌드 도구(SDK) | `release/v6.1` |
| `78__esp-ml307` | 공식 빌드가 ESP 부품 저장소에서 받는 통신 부품. `idf.py reconfigure`가 `managed_components/`에 받는다 | 공식 의존성 파일이 정한 버전 |

패치 파일은 위 원본 코드의 일부를 담고 있으므로 각 원본의 라이선스를 따릅니다. 이 층에서 새로 쓴 스킨 소스(`official-overlay/main/…/picture/`)는 MIT입니다.

## 폴더 구성

- `build-picture-sample.sh`: 공개 샘플 얼굴로 처음부터 끝까지 빌드합니다(아래 '빌드').
- `build-official-stackchan.sh`: ESP-IDF 경로를 잡고 `idf.py`를 부릅니다. 위 스크립트가 이 스크립트로 빌드합니다.
- `tools/apply-picture-overlay.sh`: 패치 층을 정해진 순서로 적용합니다. 순서는 이 파일의 `STEPS`가 정본입니다.
- `official-overlay/`: 패치와 그림 얼굴 스킨 소스. 각 패치가 하는 일은 `official-overlay/README.md`에 있습니다.
- `sfx/`: 효과음 5개와 합성 코드(`sfx/README.md`).
- 얼굴 그림과 조각 생성기는 `../faces/sample/`에 있습니다. 자기 얼굴을 만드는 방법도 그 폴더의 README에 있습니다.

## 준비

한 폴더(아래 `ESP_HOME`)에 다음 세 가지를 둡니다. Linux에서 빌드했고, Node.js 22 이상과 Python 3이 필요합니다.

```sh
export ESP_HOME=$HOME/esp            # 원하는 폴더
git clone -b release/v6.1 --recursive https://github.com/espressif/esp-idf.git "$ESP_HOME/esp-idf"
export IDF_PATH="$ESP_HOME/esp-idf" IDF_TOOLS_PATH="$ESP_HOME/tools"
python3 "$IDF_PATH/tools/idf_tools.py" install --targets=esp32s3 xtensa-esp-elf esp-rom-elfs cmake ninja
python3 "$IDF_PATH/tools/idf_tools.py" install-python-env
git clone https://github.com/m5stack/StackChan.git "$ESP_HOME/StackChan"
git -C "$ESP_HOME/StackChan" checkout 28b9f0c8bd6acd81cb3c70f1a93c3e373b39d400
```

ESP-IDF의 `install.sh`·`export.sh`를 그대로 쓰면 빌드에 쓰지 않는 디버거(openocd)가 `libusb`를 찾지 못해 멈추는 환경이 있습니다. 그래서 위처럼 필요한 도구만 설치하고, `build-official-stackchan.sh`가 경로를 직접 잡습니다.

## 빌드

```sh
ESP_HOME=$HOME/esp bash firmware/build-picture-sample.sh
```

스크립트는 다음 순서로 진행합니다.

1. `StackChan/firmware/repos.json`의 의존 저장소(xiaozhi-esp32)가 없을 때만 받고, 공식 패치가 아직 적용되지 않았으면 적용합니다. 미리 받아 둔 폴더가 있으면 그대로 씁니다.
2. 관리 부품 `managed_components/78__esp-ml307`이 없으면 별도 빌드 폴더(`build-deps`)에서 `idf.py reconfigure`로 받습니다.
3. `tools/apply-picture-overlay.sh check`로 사본에 패치를 끝까지 적용해 본 뒤, 모두 맞을 때만 `apply`로 실제 소스에 적용합니다. 한 번 적용하면 `StackChan/firmware/.picture-overlay-applied`를 남겨 다시 적용하지 않습니다.
4. `faces/sample/` 그림으로 스킨 조각(`picture_assets.{c,h}`)과 미리보기 `$ESP_HOME/preview.png`를 만듭니다.
5. `StackChan/firmware/sdkconfig.defaults.local`을 쓰고 빌드합니다. 결과는 `StackChan/firmware/build/stack-chan.bin`이고, 빌드 기록은 `$ESP_HOME/build.log`에 남습니다.

이 빌드의 서버 주소는 `example.invalid`라서 로봇에 올려도 대화와 앱 연동은 되지 않습니다. 빌드 확인용입니다.

공식 커밋이나 xiaozhi-esp32 커밋이 기준과 다르면 적용 도구가 주의 문구를 냅니다. 이때는 `check` 결과를 보고, 맞지 않는 패치만 새 소스에 맞춰 다시 만듭니다.

## 자기 서버 주소로 빌드하기

`sdkconfig.defaults.local`은 공식 `CMakeLists.txt`가 있으면 자동으로 읽는 파일이고, 공식 `.gitignore`에 들어 있습니다. 샘플 빌드를 한 번 마친 뒤 이 파일을 자기 설정으로 바꿉니다.

```
CONFIG_OTA_URL="http://<자기 음성 서버 주소>:8003/xiaozhi/ota/"
CONFIG_LANGUAGE_KO_KR=y
CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE=y
CONFIG_USE_DEVICE_AEC=y
```

- 첫 줄 `# picture-sample`을 지우면 `build-picture-sample.sh`가 이 파일을 덮어쓰지 않고 멈춥니다. 그다음부터는 `ESP_HOME=$HOME/esp bash firmware/build-official-stackchan.sh`로 빌드합니다.
- 기준 소스에서 ESP-IDF는 `StackChan/firmware/sdkconfig`를 사용합니다. 주소나 옵션을 바꾸기 전에 기존 `sdkconfig`와 개인 설정을 비공개 폴더에 백업하세요. 샘플에서 만든 `sdkconfig`는 빌드 폴더 밖으로 옮기고 다시 빌드하세요. 사용자 지정 빌드에서 `-D SDKCONFIG=…`로 경로를 지정했다면 그 파일을 확인하세요.
- 설치 전에 `build/config/sdkconfig.h`에서 `CONFIG_OTA_URL`이 본인 서버를 가리키고 `CONFIG_USE_DEVICE_AEC`가 `1`인지 로컬에서 확인합니다. 기기 반향 제거와 서버 반향 제거를 동시에 켜지 않습니다. 기존 17번 패치까지 적용한 소스는 새 패치를 자동으로 적용하지 않으므로 새 공식 사본에서 시작하세요.
- 이 파일에는 자기 서버 주소가 들어가므로 공개 저장소에 올리지 않습니다.
- 앱 연동 서버 주소(`CONFIG_STACKCHAN_SERVER_URL`)는 공식 기본값을 쓰려면 이 줄을 넣지 않습니다.
- 공식 기본 접속 주소는 xiaozhi 클라우드입니다(`xiaozhi-esp32/main/Kconfig.projbuild`의 `OTA_URL`). 주소를 바꾸지 않으면 대화가 그쪽으로 갑니다.

## 로봇에 올리기

**Windows에서 업데이트할 때**는 [배치파일 안내](pc/README.md)를 확인하세요. 호환되는 파티션과 기존 자료를 사용하는 기기에서 앱과 부팅 대상 정보만 갱신합니다. 처음 설치하거나 부트로더, 파티션, 자료 파일까지 바꾸려면 아래 전체 설치 절차를 검토하세요. 어느 경우든 대상 기기를 확인하고 전체 백업부터 합니다. 배치파일은 Windows PowerShell 5.1과 실제 USB 연결에서 아직 확인하지 못했습니다.

### ESP-IDF로 전체 설치하기

로봇을 USB로 연결한 PC에서 합니다. StackChan(CoreS3) 본체 옆면의 USB-C를 씁니다. 아래 `esptool` 명령은 ESP-IDF v6.1에 들어 있는 esptool v5 기준이고, v4에서는 `read_flash`·`write_flash`로 씁니다.

1. 먼저 지금 들어 있는 펌웨어 전체를 백업합니다. 백업 파일에는 저장된 Wi-Fi 비밀번호와 서버 정보가 들어 있으므로 공유하지 않습니다.
   ```sh
   python -m esptool --chip esp32s3 -p <포트> read-flash 0 ALL stackchan-backup.bin
   ```
2. 빌드한 펌웨어를 올립니다. `idf.py flash`는 빌드 폴더의 `flash_args`에 적힌 부트로더·파티션 표·앱·자료 파일을 함께 올립니다.
   ```sh
   ESP_HOME=$HOME/esp IDF_ACTION=flash bash firmware/build-official-stackchan.sh build -p <포트>
   ```
3. 백업 시점으로 전체 복원할 때는 같은 기기에서 받은 백업 파일을 0번지부터 다시 씁니다. 앱뿐 아니라 Wi-Fi 설정까지 플래시 전체를 덮어씁니다.
   ```sh
   python -m esptool --chip esp32s3 -p <포트> write-flash 0 stackchan-backup.bin
   ```

- 포트가 잡히지 않으면 옆면 RST 버튼을 약 3초 눌러(초록불이 켜졌다 꺼짐) 내려받기 모드로 바꾼 뒤 다시 합니다.
- 파티션 배치는 출고 펌웨어와 같은 공식 `partitions.csv`입니다(앱 `0x20000`, 그림·소리 자료 `0xA00000`).
- 공식 빌드 기본값에는 플래시·NVS 암호화가 없습니다. 로봇을 잃으면 저장된 Wi-Fi와 서버 정보를 읽어 낼 수 있다고 보아야 합니다.

## 알아 둘 것

- 메뉴와 설정 화면의 글자는 영어로 코드에 들어 있고 글꼴에 한글이 없습니다. 언어 설정은 음성 대화 쪽 문구와 소리에만 적용됩니다.
- ESP-SR의 호출어 학습은 2026-11 기준으로 중국어·영어·일본어·프랑스어를 지원하고 한국어는 지원하지 않습니다. 이 층은 호출어를 끄고 화면 터치로 대화를 시작합니다(`13-no-wakenet.patch`, `xiaozhi-chat.patch`).
