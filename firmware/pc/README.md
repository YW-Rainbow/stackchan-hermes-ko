# Windows PC에서 StackChan 펌웨어 백업하고 올리기

이 폴더의 도구는 Windows PC에서 StackChan 본체를 백업하고, 새 펌웨어를 올리고, 이전 펌웨어로 되돌리고, 시리얼 기록을 받습니다. 대상은 본체 옆면 USB-C로 연결한 ESP32-S3, 플래시 16MB 기기 한 대입니다. 도구는 인터넷에 접속하지 않고, 백업과 기록은 이 PC의 설치 폴더에만 저장합니다.

| 파일 | 하는 일 | 기기에 쓰는 곳 |
|---|---|---|
| `백업하기.bat` | 플래시 전체 16MiB를 `backup` 폴더에 저장합니다 | 없음 |
| `올리기.bat` | `firmware/latest.txt`가 가리키는 펌웨어를 올립니다 | `0xd000`, `0x20000` |
| `되돌리기.bat` | `firmware/previous.txt`가 가리키는 이전 앱을 올립니다. 이전 빌드를 미리 묶어 둔 경우에만 쓸 수 있습니다 | `0xd000`, `0x20000` |
| `기록받기.bat` | 시리얼 기록을 `logs` 폴더에 저장합니다. Q 키로 멈춥니다 | 없음 |

`.bat` 파일은 Windows에 기본으로 들어 있는 Windows PowerShell 5.1로 `scripts\stackchan.ps1`을 실행합니다. 실행할 때 붙이는 `-ExecutionPolicy Bypass`는 그 한 번에만 적용되고 PC의 실행 정책 설정은 바꾸지 않습니다.

## 쓰기 전에 확인할 것

- **기존 사용자의 앱 업데이트용입니다.** 이 저장소의 펌웨어를 이미 전체 설치한 기기에 씁니다. 출고 상태의 기기에 처음 설치할 때는 `firmware/README.md`의 '로봇에 올리기'를 따르세요. 이 도구는 파티션 표만 비교하고, 별도 자료 파티션의 내용은 확인하거나 바꾸지 않습니다.
- **완성된 펌웨어와 esptool은 들어 있지 않습니다.** Linux에서 자기 서버 주소로 빌드한 펌웨어와 공식 esptool v5를 직접 준비해야 합니다.
- **실제 Windows와 기기에서는 아직 확인하지 못했습니다.** Linux의 PowerShell 7에서 가짜 장치로만 시험했습니다. 처음에는 기기에 쓰지 않는 `백업하기.bat`부터 실행해 포트와 MAC 주소가 제대로 나오는지 확인하세요.

## 1. 빌드 PC에서 설치 폴더를 준비합니다

`firmware/README.md`의 '자기 서버 주소로 빌드하기'를 마친 Linux PC에서 실행합니다. Node.js 22 이상이 필요합니다.

```sh
node firmware/pc/package.mjs --build "$ESP_HOME/StackChan/firmware/build" --out "$HOME/stackchan-pc" --name v1
```

- 빌드 폴더의 `stack-chan.bin`, `ota_data_initial.bin`, `partition_table/partition-table.bin`을 검사한 뒤 `firmware/<이름>/`에 `app.bin`, `otadata.bin`, `partition-table.bin`, `manifest.json`, `SHA256SUMS.txt`를 만듭니다.
- 앱이 `0x4f0000`보다 크거나, `otadata`가 8192바이트가 아니거나, 파티션 표에 `0xd000` otadata와 `0x20000` 앱 영역이 없으면 멈춥니다.
- 같은 이름의 버전이 이미 있으면 멈춥니다. 기존 버전 폴더는 지우지 않고, 직전 `latest`를 `previous.txt`에 적습니다.
- `.bat`, `scripts`, 이 README를 함께 복사합니다. 설치 폴더의 `esptool`, `backup`, `logs`는 건드리지 않습니다.
- `example.invalid` 샘플 빌드는 대화가 되지 않으므로 묶지 않고 멈춥니다. 빌드 확인용으로만 묶으려면 `--allow-sample`을 붙입니다. 이 경우 올리기 전에 샘플이라는 안내가 나옵니다.

**처음 준비할 때**는 이전 버전이 없어서 `되돌리기.bat`을 쓸 수 없습니다. 이전에 사용하던 빌드가 있다면 먼저 `--name v1`로 묶고, 새 빌드는 같은 `--out` 경로에 `--name v2`로 묶으세요. `previous`는 기기에 설치했던 버전이 아니라 바로 전에 묶은 버전을 가리킵니다. 설치할 때마다 버전 이름과 연결된 기기를 확인하고, 도중에 다른 USB 기기로 바꾸지 마세요.

준비한 설치 폴더를 USB 메모리 등으로 Windows PC에 옮깁니다. 앱 펌웨어에는 자기 서버 주소가 들어 있으므로 공개 저장소나 공유 폴더에 올리지 않습니다.

## 2. 공식 esptool v5를 직접 준비합니다

도구는 esptool을 자동으로 내려받지 않습니다. 소유자가 [esptool 공식 릴리스](https://github.com/espressif/esptool/releases)에서 v5 Windows 판(`esptool-v5.x.x-windows-amd64.zip`)을 받아 버전과 게시자를 확인합니다. 압축을 풀고 안에 든 파일을 설치 폴더의 `esptool` 폴더에 넣어 `esptool\esptool.exe`가 되게 합니다. 도구는 실행할 때마다 `esptool.exe version`으로 v5인지 확인하고, 다르면 멈춥니다.

## 3. 처음 한 번 전체 백업을 받습니다

1. StackChan 본체 옆면 USB-C를 PC에 연결합니다. 뒤쪽 받침의 포트는 인식되지 않습니다.
2. Espressif 장치(USB VID `303A`)는 한 대만 연결합니다. 여러 대이거나 찾지 못하면 도구는 아무것도 하지 않고 멈춥니다.
3. `백업하기.bat`을 실행합니다. 포트, 칩, 플래시 용량, MAC 주소가 나오면 확인하고 `y`를 입력합니다.
4. 도구가 16MiB 전체를 읽고, 읽은 파일을 기기 내용과 다시 대조한 뒤 `backup\stackchan-<MAC>-<시각>.bin`과 같은 이름의 `.json`을 저장합니다. `.json`에는 MAC 주소, 크기, SHA256이 들어 있습니다. 같은 이름의 파일이 있으면 덮어쓰지 않고 멈춥니다.

백업 파일에는 저장된 Wi-Fi 비밀번호와 서버 정보가 들어 있습니다. 다른 사람에게 보내지 말고, 이 PC나 소유자가 관리하는 저장 장치에만 보관해 주세요.

## 4. 펌웨어를 올리거나 되돌립니다

`올리기.bat`은 `latest`를, `되돌리기.bat`은 `previous`를 올립니다. 두 파일 모두 아래 순서로 확인하고, 하나라도 맞지 않으면 기기에 쓰지 않고 멈춥니다.

1. `latest.txt` 또는 `previous.txt`의 이름이 영문, 숫자, 점, 밑줄, 하이픈으로만 되어 있고 `firmware` 폴더 안의 버전을 가리키는지 확인합니다.
2. `SHA256SUMS.txt`의 형식과 네 파일의 해시, `manifest.json`의 대상(esp32s3, 16MB), 파일 크기, 펌웨어 묶음의 파티션 표를 확인합니다.
3. 연결된 기기가 ESP32-S3, 16MB인지 확인하고 MAC 주소를 읽습니다.
4. 같은 MAC 주소의 온전한 전체 백업이 `backup` 폴더에 있는지 크기와 SHA256으로 확인합니다. 없으면 `백업하기.bat`을 먼저 실행해 달라고 안내합니다.
5. 기기의 파티션 표 `0x8000`을 읽어 펌웨어 묶음의 표와 항목별로 비교합니다.
6. 쓸 곳과 버전을 보여 준 뒤 `y`를 입력해야 씁니다. 다른 글자를 입력하면 취소합니다.
7. `0xd000`에 `otadata.bin`, `0x20000`에 `app.bin`만 씁니다. esptool v5의 `write-flash`는 쓴 뒤 MD5 해시로 내용을 확인합니다.

쓰기가 끝나면 전원을 껐다 켜고 얼굴이 나오는지 확인합니다. 포트를 찾지 못하거나 쓰기에 실패하면 옆면 RST 버튼을 약 3초 눌러 초록불이 켜졌다 꺼지게 한 뒤 다시 실행합니다.

## 기존 사용자 갱신과 전체 복구는 다릅니다

이미 공식 파티션 배치로 동작하는 StackChan을 새 버전으로 바꿀 때는 `올리기.bat`을 씁니다. 앱과 otadata만 바꾸므로 Wi-Fi 설정이 있는 NVS, 별도 자료 파티션과 부트로더에는 쓰지 않습니다. 앱에 포함된 얼굴 그림과 효과음은 바뀔 수 있습니다. `되돌리기.bat`은 같은 설치 폴더에 바로 전에 준비한 앱을 설치합니다. 기기에서 읽은 전체 백업을 복원하는 기능은 아닙니다.

파티션 표가 다르다고 멈췄거나, 기기가 켜지지 않거나, 출고 상태처럼 처음부터 맞춰야 하면 앱만 바꿔서는 해결되지 않습니다. 이때는 빌드 PC에서 `firmware/README.md`의 '로봇에 올리기'에 따라 `idf.py flash`로 부트로더, 파티션 표, 앱, 자료 파일을 함께 올립니다.

백업 시점으로 완전히 되돌리는 전체 복구는 이 도구가 하지 않습니다. 플래시 전체를 덮어쓰기 때문에 소유자가 직접 확인하며 실행합니다. 먼저 백업 `.json`의 MAC 주소가 연결한 기기와 같은지, 백업 파일의 SHA256이 `.json`과 같은지 확인합니다. 그다음 설치 폴더에서 PowerShell을 열고 실행합니다.

```powershell
(Get-FileHash .\backup\stackchan-<MAC>-<시각>.bin -Algorithm SHA256).Hash.ToLower()
.\esptool\esptool.exe --chip esp32s3 -p <포트> write-flash 0 .\backup\stackchan-<MAC>-<시각>.bin
```

## 5. 시리얼 기록을 받습니다

`기록받기.bat`을 실행하면 115200bps로 기록을 받아 화면에 보여 주고 `logs\stackchan-log-<시각>.txt`에 UTF-8로 저장합니다. 색 코드는 지우고 저장합니다. 시험이 끝나면 Q 키를 누릅니다. 연결이 끊기면 받은 데까지 저장합니다. 포트를 열 때 기기가 다시 시작될 수 있습니다.

## 진단할 때 주의할 점

- 기록에는 Wi-Fi 이름, 서버 주소, 대화 문장이 들어 있을 수 있습니다. 다른 사람에게 보내기 전에 소유자가 직접 열어 보고 필요한 줄만 옮겨 주세요.
- 백업 파일은 진단용으로 보내지 않습니다. 필요하면 `.json`의 크기와 SHA256만 알려 주세요.
- 다른 프로그램이 같은 포트를 열고 있으면 기록받기와 올리기가 실패합니다. 시리얼 모니터, Arduino IDE, 다른 터미널 창을 먼저 닫아 주세요.
- 도구는 포트가 하나로 정해지지 않으면 멈춥니다. 다른 ESP32 보드를 뽑고 StackChan만 연결해 주세요.

## 종료 코드

| 코드 | 뜻 |
|---|---|
| 0 | 완료했습니다 |
| 1 | 확인에 실패했거나 명령이 실패해 멈췄습니다. 화면의 안내를 읽어 주세요 |
| 2 | 사용자가 취소했습니다. 기기에 쓰지 않았습니다 |

## 시험

`test.ps1`은 실제 USB 장치와 esptool 없이 가짜 장치 이미지와 `test/fake-esptool.ps1`로 백업, 올리기, 되돌리기, 기록받기, 패키징 도구를 시험합니다. 성공, 취소, 백업 없음, 다른 기기의 백업, 포트 여러 개, 칩·용량 불일치, 파티션 표 불일치, 파일 손상·누락, 해시 목록 손상, 경로 탈출, 쓰기 실패를 확인합니다. Linux에서는 PowerShell 7과 Node.js 22 이상으로 실행합니다.

```sh
pwsh -NoProfile -File firmware/pc/test.ps1
```

이 시험은 PowerShell 7에서 돌기 때문에 Windows PowerShell 5.1과 실제 `.bat` 실행, Windows 장치 목록 조회, 실제 esptool 출력은 확인하지 않습니다.

## 설치 폴더 구성

```text
<설치 폴더>\
  백업하기.bat  올리기.bat  되돌리기.bat  기록받기.bat  README.md
  scripts\stackchan.ps1  scripts\stackchan-lib.ps1
  esptool\esptool.exe          소유자가 직접 넣습니다
  firmware\latest.txt  firmware\previous.txt
  firmware\<버전>\app.bin otadata.bin partition-table.bin manifest.json SHA256SUMS.txt
  backup\                      전체 백업
  logs\                        시리얼 기록
```

설치 폴더는 저장소 밖에 만드세요. `.gitignore`는 `firmware/pc/` 바로 아래의 `esptool`, `firmware`, `backup`, `logs`만 폴더 단위로 제외합니다. 다른 경로에서 백업 정보와 기록까지 자동으로 제외되지는 않습니다.
