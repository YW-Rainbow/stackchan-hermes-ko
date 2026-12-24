#!/usr/bin/env bash
# 공개 샘플 얼굴(faces/sample)로 그림 얼굴 펌웨어를 빌드한다.
# 서버 주소는 example.invalid 라 이 빌드를 로봇에 올려도 대화·앱 연동은 되지 않는다(빌드 확인용).
#
#   ESP_HOME=<폴더> firmware/build-picture-sample.sh
#
# ESP_HOME 아래에 둘 것: esp-idf(release/v6.1), tools(IDF_TOOLS_PATH), StackChan(공식 m5stack/StackChan).
# 기준 버전: StackChan 28b9f0c8bd6acd81cb3c70f1a93c3e373b39d400, xiaozhi-esp32 49b4380b3faa0ceadd28a3e78aaf0f311c46c57e.
# 미리 받아 둔 의존 저장소(공식 패치 전)와 managed_components 가 있으면 그대로 쓴다.
# 1) 의존 저장소(StackChan/firmware/repos.json)는 폴더가 없을 때만 공개 원본에서 받는다. 공식 패치는 안 얹혔을 때만 얹는다
#    (그림 얼굴 층 표시 파일이 있으면 공식 패치 검사·적용을 건너뛴다. 다시 돌릴 때 층이 고친 파일에 공식 패치를 또 대지 않게).
#    관리 부품 managed_components/78__esp-ml307 이 없으면 따로 된 빌드 폴더(build-deps)에서 idf.py reconfigure 로 받는다.
# 2) 그림 얼굴 층을 check 로 확인한 뒤 apply 한다(한 번만. 표시 파일 .picture-overlay-applied).
# 3) 샘플 그림으로 스킨 조각을 만들고 미리보기를 $ESP_HOME/preview.png 에 둔다.
# 4) sdkconfig.defaults.local 을 쓰고 build-official-stackchan.sh 로 빌드한다. 결과: StackChan/firmware/build/stack-chan.bin
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"        # 우리 저장소의 firmware/
ROOT="$(dirname "$HERE")"
: "${ESP_HOME:?ESP_HOME 을 정한다}"
ESP_HOME="$(cd "$ESP_HOME" && pwd)"; export ESP_HOME
SC="$ESP_HOME/StackChan"; FWD="$SC/firmware"
[[ -d "$FWD" ]] || { echo "멈춤: $FWD 가 없다. 공식 m5stack/StackChan(커밋 28b9f0c8bd6a)을 받아 둔다."; exit 2; }
command -v node >/dev/null || { echo "멈춤: node(22 이상)가 없다. 스킨 조각을 node 로 만든다."; exit 2; }
export TMPDIR="$ESP_HOME/tmp"; mkdir -p "$TMPDIR"

echo "== 1. 의존 저장소"
python3 -I -c 'import json,sys
for r in json.load(open(sys.argv[1])): print(r["url"], r["path"], r.get("branch", "-"), r.get("patch", "-"))' "$FWD/repos.json" |
while read -r url path ref patch; do
  dst="$FWD/$path"
  if [[ -d "$dst" ]]; then
    echo "있음: $path"
  else
    echo "받기: $url ($ref) → $path"
    git clone --quiet --filter=blob:none "$url" "$dst"
    [[ "$ref" == - ]] || git -C "$dst" -c advice.detachedHead=false checkout --quiet "$ref"
  fi
  if [[ "$patch" != - && -f "$FWD/.picture-overlay-applied" ]]; then
    # 그림 얼굴 층(xiaozhi-chat.patch 등)이 같은 파일을 더 고쳐 역적용 검사가 맞지 않는다. 층을 얹었으면 공식 패치도 얹힌 것이다.
    echo "그림 얼굴 층이 얹혀 있어 공식 패치는 건너뜀: $patch"
  elif [[ "$patch" != - ]]; then
    # 받은 폴더가 따로 된 git 저장소가 아니어도 그 폴더 기준 경로로 얹는다(덧씌우기 도구와 같은 방식)
    oapply() { (cd "$dst" && GIT_CEILING_DIRECTORIES="$(dirname "$dst")" GIT_DIR=/nonexistent-official git apply --unsafe-paths "$@" "$FWD/$patch"); }
    if oapply --reverse --check 2>/dev/null; then echo "공식 패치 얹혀 있음: $patch"
    else
      oapply --check || { echo "멈춤: 공식 패치 $patch 가 $path 에 맞지 않는다. 기준 커밋인지 확인한다."; exit 1; }
      oapply; echo "공식 패치 얹음: $patch"
    fi
  fi
done

echo "== 1b. 관리 부품(78__esp-ml307)"
if [[ -d "$FWD/managed_components/78__esp-ml307" || -d "$FWD/components/78__esp-ml307" ]]; then
  echo "있음: 78__esp-ml307"
else   # 관리 부품은 idf.py reconfigure 가 받는다. 본 빌드 폴더(build)의 sdkconfig 를 만들지 않게 따로 된 폴더에서 한다.
  IDF_ACTION=reconfigure bash "$HERE/build-official-stackchan.sh" build-deps
fi

echo "== 2. 그림 얼굴 층"
if [[ -f "$FWD/.picture-overlay-applied" ]]; then
  echo "이미 얹었다($FWD/.picture-overlay-applied)"
else
  bash "$HERE/tools/apply-picture-overlay.sh" check "$SC"
  bash "$HERE/tools/apply-picture-overlay.sh" apply "$SC"
  date -u +%FT%TZ > "$FWD/.picture-overlay-applied"
fi

echo "== 3. 샘플 얼굴 조각"
node "$ROOT/faces/sample/make_skin.mjs" "$FWD/main/stackchan/avatar/skins/picture/assets" "$ESP_HOME/preview.png"

echo "== 4. 설정과 빌드"
LOCAL="$FWD/sdkconfig.defaults.local"
if [[ -f "$LOCAL" ]] && ! grep -q '^# picture-sample' "$LOCAL"; then
  echo "멈춤: $LOCAL 에 자기 설정이 있다. 덮어쓰지 않는다."; exit 2
fi
cat > "$LOCAL" <<'EOF'
# picture-sample: build-picture-sample.sh 가 쓴 파일(공개 샘플 빌드용, 서버 주소는 자리표시)
CONFIG_OTA_URL="http://example.invalid/xiaozhi/ota/"
CONFIG_STACKCHAN_SERVER_URL="http://example.invalid"
CONFIG_LANGUAGE_KO_KR=y
CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE=y
CONFIG_USE_DEVICE_AEC=y
EOF
if ! grep -A 15 '^config USE_DEVICE_AEC$' "$FWD/main/Kconfig.projbuild" | grep -q BOARD_TYPE_M5STACK_STACK_CHAN; then
  echo "멈춤: 기기 반향 제거 패치가 없습니다. 기존 소스는 보존하고 새 공식 사본에서 시작하세요."; exit 2
fi
if [[ -f "$FWD/sdkconfig" ]]; then
  for flag in CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE CONFIG_USE_DEVICE_AEC; do
    grep -qx "$flag=y" "$FWD/sdkconfig" ||
      { echo "멈춤: firmware/sdkconfig에 $flag 설정이 없습니다. 기존 설정을 백업한 뒤 새 빌드를 준비하세요."; exit 2; }
  done
  grep -Fxq 'CONFIG_OTA_URL="http://example.invalid/xiaozhi/ota/"' "$FWD/sdkconfig" ||
    { echo "멈춤: 기존 sdkconfig의 주소가 샘플과 다릅니다. 별도 사본에서 빌드하세요."; exit 2; }
fi
bash "$HERE/build-official-stackchan.sh" build 2>&1 | tee "$ESP_HOME/build.log"
for flag in CONFIG_STACKCHAN_AVATAR_SKIN_PICTURE CONFIG_USE_DEVICE_AEC; do
  grep -Fxq "#define $flag 1" "$FWD/build/config/sdkconfig.h" ||
    { echo "멈춤: 빌드에 $flag 설정이 반영되지 않았습니다."; exit 2; }
done
BIN="$FWD/build/stack-chan.bin"
[[ -f "$BIN" ]] || { echo "멈춤: $BIN 이 없다"; exit 1; }
echo "결과: $BIN $(stat -c %s "$BIN") 바이트, 미리보기 $ESP_HOME/preview.png"
