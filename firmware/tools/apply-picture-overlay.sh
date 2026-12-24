#!/usr/bin/env bash
# 공식 StackChan 펌웨어 위에 그림 얼굴 층(firmware/official-overlay)을 정해진 순서로 얹는다.
#
#   apply-picture-overlay.sh check <공식 StackChan 저장소>   # 먼저 이것: 사본에서 끝까지 얹어 보고 결과만 알린다(원본 안 건드림)
#   apply-picture-overlay.sh apply <공식 StackChan 저장소>   # check가 모두 통과했을 때만 실제로 얹는다
#
# 전제: <저장소>/firmware 에서 `python3 fetch_repos.py`(공식 패치 포함)와 `idf.py reconfigure` 한 번을 마친 상태
#       (관리 부품 managed_components/78__esp-ml307 이 있어야 한다).
# 공식 펌웨어가 새로 나오면: 새 공식 저장소에 check → 실패한 패치만 고쳐 다시 만든다 → check 통과 → apply → 빌드.
# 얼굴 그림 조각(공개 샘플은 faces/sample/make_skin.mjs)과 sdkconfig.defaults.local 줄은 이 스크립트 밖에서 한다(firmware/official-overlay/README.md).
set -euo pipefail

MODE="${1:-}"; REPO="${2:-}"
[[ "$MODE" == check || "$MODE" == apply ]] && [[ -d "$REPO/firmware" ]] || {
  echo "쓰는 법: $0 check|apply <공식 StackChan 저장소>"; exit 2; }
HERE="$(cd "$(dirname "$0")/.." && pwd)"          # 우리 저장소의 firmware/
OV="$HERE/official-overlay"; SFX="$HERE/sfx/fw"
BASE_COMMIT=28b9f0c8bd6acd81cb3c70f1a93c3e373b39d400      # 이 층의 기준 공식 StackChan 커밋(펌웨어 v1.6.2)
XIAOZHI_COMMIT=49b4380b3faa0ceadd28a3e78aaf0f311c46c57e   # 기준 xiaozhi-esp32 커밋(repos.json 이 받는 것)

REPO="$(cd "$REPO" && pwd)"
# 우리 쪽 폴더는 git 저장소가 아니어도 된다. 커밋은 공식 checkout 에서만 읽는다(그 폴더 밖으로 올라가 찾지 않는다).
rev() { GIT_CEILING_DIRECTORIES="$(dirname "$1")" git -C "$1" rev-parse HEAD 2>/dev/null || echo "?"; }
head=$(rev "$REPO")
[[ "$head" == "$BASE_COMMIT" ]] || echo "주의: 공식 커밋이 $head 다(층의 기준 $BASE_COMMIT). check 결과를 꼭 본다."
if [[ -d "$REPO/firmware/xiaozhi-esp32" ]]; then
  xz=$(rev "$REPO/firmware/xiaozhi-esp32")
  [[ "$xz" == "$XIAOZHI_COMMIT" ]] || echo "주의: xiaozhi-esp32 커밋이 $xz 다(층의 기준 $XIAOZHI_COMMIT). check 결과를 꼭 본다."
fi
[[ -d "$REPO/firmware/managed_components/78__esp-ml307" || -d "$REPO/firmware/components/78__esp-ml307" ]] || {
  echo "멈춤: managed_components/78__esp-ml307 이 없다. firmware 에서 idf.py reconfigure 를 먼저 한다."; exit 2; }

# (순서, 적용할 폴더(저장소 기준), patch -p 값, 패치 파일)
STEPS=(
  ".|1|picture-skin.patch"
  ".|1|device.patch"
  "firmware/xiaozhi-esp32|1|xiaozhi-chat.patch"
  "firmware/components|1|esp-ml307-psram-tasks.patch"
  "firmware|1|12-photo-ram-sfx.patch"
  "firmware|1|13-no-wakenet.patch"
  "firmware|1|14-snapshot.patch"
  "firmware|1|15-servo-timing.patch"
  "firmware|1|16-lipsync.patch"
  "firmware|1|17-faces.patch"
  "firmware|1|18-device-aec.patch"
)

run() {   # $1 = 작업할 저장소 뿌리
  local R="$1"
  cp -r "$OV/main/." "$R/firmware/main/"                                  # 그림 얼굴 스킨 소스
  if [[ ! -d "$R/firmware/components/78__esp-ml307" ]]; then              # 관리 부품은 직접 고치면 해시 검사에 걸려 사본으로 옮긴다
    mkdir -p "$R/firmware/components"
    cp -r "$R/firmware/managed_components/78__esp-ml307" "$R/firmware/components/"
  fi
  for s in "${STEPS[@]}"; do
    IFS='|' read -r dir p file <<<"$s"
    # git apply 를 git 저장소 밖처럼 쓴다(중첩 저장소 xiaozhi-esp32·components 경계와 상관없이 그 폴더 기준 경로)
    if ! (cd "$R/$dir" && GIT_CEILING_DIRECTORIES="$(dirname "$R/$dir")" GIT_DIR=/nonexistent-overlay \
          git apply --unsafe-paths -p"$p" --check "$OV/$file") 2>"${TMPDIR:-/tmp}/overlay-apply.err"; then
      echo "❌ $file 가 맞지 않는다($dir). 공식 코드가 바뀐 곳을 보고 이 패치를 다시 만든다."; sed -n 1,5p "${TMPDIR:-/tmp}/overlay-apply.err"; return 1
    fi
    (cd "$R/$dir" && GIT_DIR=/nonexistent-overlay git apply --unsafe-paths -p"$p" "$OV/$file")
    echo "✅ $file"
  done
  cp "$SFX/success.ogg" "$SFX/sfx_listen.ogg" "$SFX/sfx_idle.ogg" "$SFX/sfx_disconnect.ogg" \
     "$R/firmware/xiaozhi-esp32/main/assets/common/"
  cp "$SFX/camera_shutter.ogg" "$R/firmware/main/assets/sfx/"
  (cd "$R/firmware" && python3 xiaozhi-esp32/scripts/gen_lang.py --language ko-KR \
     --output xiaozhi-esp32/main/assets/lang_config.h >/dev/null)
  grep -q OGG_SFX_LISTEN "$R/firmware/xiaozhi-esp32/main/assets/lang_config.h" && echo "✅ 효과음·소리 목록"
}

if [[ "$MODE" == check ]]; then
  T="$(mktemp -d "${TMPDIR:-/tmp}/overlay-check.XXXXXX")"; trap 'rm -rf "$T"' EXIT
  # 패치가 닿는 파일만 사본에 옮겨 얹어 본다(저장소 전체를 복사하지 않음)
  mkdir -p "$T/r/firmware"
  (cd "$REPO" && tar cf - firmware/main firmware/xiaozhi-esp32/main firmware/xiaozhi-esp32/scripts \
      firmware/managed_components/78__esp-ml307 $( [[ -d firmware/components/78__esp-ml307 ]] && echo firmware/components/78__esp-ml307 )) \
    | tar xf - -C "$T/r"
  if run "$T/r"; then echo "check 통과: 'apply'로 실제 저장소에 얹어도 된다."; else exit 1; fi
else
  echo "실제 저장소에 얹는다: $REPO"
  run "$REPO" || { echo "중간에 멈췄다. 공식 저장소를 새로 받아(또는 git checkout/fetch_repos 다시) check부터 한다."; exit 1; }
  echo "다 얹었다. 다음: 얼굴 그림 조각(faces/sample/make_skin.mjs), sdkconfig.defaults.local, ../build-official-stackchan.sh"
fi
