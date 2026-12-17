# 효과음

펌웨어에 넣는 효과음 5개(`fw/*.ogg`)입니다. 녹음한 소리나 사람 목소리, 다른 곳에서 받은 소리 자료는 쓰지 않았습니다. `make_sfx.py`가 사인파와 고정 시드 잡음으로 나무 악기 소리를 합성하고, `mix_sfx.py`가 두 음색을 섞습니다.

| 펌웨어 파일 | 쓰이는 때 | 음 |
|---|---|---|
| `success.ogg` | 켜져서 준비를 마쳤을 때(공식 `success` 소리 자리) | 미→솔→높은 도 (E5 G5 C6, 0.11초 간격) |
| `sfx_listen.ogg` | 화면을 눌러 듣기를 시작할 때 | 미→솔 (0.10초) |
| `sfx_idle.ogg` | 화면을 눌러 대기로 돌아갈 때 | 솔→미 |
| `sfx_disconnect.ogg` | 대화 중 연결이 뜻하지 않게 끊겼을 때 | 미→미♭→레 (0.17초) |
| `camera_shutter.ogg` | 사진을 찍을 때(공식 찰칵 소리 자리) | 라 (A5) |

모두 24kHz 모노 Opus 24kbps이고, 대화 목소리보다 작게 들리도록 약 -25 LUFS로 맞췄습니다.

## 다시 만들기

numpy와 ffmpeg가 필요합니다.

```sh
mkdir -p out/t out/w out/mix
python3 make_sfx.py out/t tongue -40 0.3 0.25 20
python3 make_sfx.py out/w wood -40 0.3 0.25 20
python3 mix_sfx.py out/t out/w 0.30 out/mix
```

`out/mix/1-ready.wav`~`5-camera.wav`가 위 표의 순서대로 `success`·`sfx_listen`·`sfx_idle`·`sfx_disconnect`·`camera_shutter`의 원본입니다. `fw/`의 파일은 이 wav와 길이가 표본 단위까지 같습니다. 크기를 -25 LUFS로 맞춘 정확한 명령은 남아 있지 않습니다. ffmpeg의 `loudnorm` 필터로 맞춘 뒤 `-c:a libopus -b:a 24k -ar 24000 -ac 1`로 바꾸면 비슷한 파일을 만들 수 있지만, 지금 파일과 같은 바이트가 나오지는 않습니다.

## 펌웨어에 넣기

`../tools/apply-picture-overlay.sh`가 복사까지 합니다. 손으로 할 때는 다음 순서를 따릅니다.

1. `success.ogg`·`sfx_listen.ogg`·`sfx_idle.ogg`·`sfx_disconnect.ogg`를 `xiaozhi-esp32/main/assets/common/`에, `camera_shutter.ogg`를 `main/assets/sfx/`에 복사합니다.
2. `python3 xiaozhi-esp32/scripts/gen_lang.py --language ko-KR --output xiaozhi-esp32/main/assets/lang_config.h`로 `Lang::Sounds::OGG_SFX_*`를 만듭니다. 빌드는 소리 파일이 늘어도 이 헤더를 스스로 다시 만들지 않습니다.

소리를 내는 코드는 `../official-overlay/12-photo-ram-sfx.patch`에 있습니다.
