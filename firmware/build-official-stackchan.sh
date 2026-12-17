#!/bin/bash
# 공식 m5stack/StackChan 펌웨어를 자기 설정으로 빌드한다.
#
# 준비:
#   ESP_HOME 아래에 esp-idf(release/v6.1), tools(IDF_TOOLS_PATH), StackChan(공식 저장소)을 둔다.
#   StackChan/firmware 에서 python3 fetch_repos.py 를 한 번 돌려 의존 저장소를 받는다.
#   StackChan/firmware/sdkconfig.defaults.local 에 자기 설정을 적는다(공식 CMakeLists가 자동으로 읽는다). 예:
#     CONFIG_OTA_URL="http://<음성 서버 주소>:8003/xiaozhi/ota/"
#     CONFIG_LANGUAGE_KO_KR=y
#   이 파일에는 자기 서버 주소가 들어가므로 저장소에 올리지 않는다.
#
# ESP-IDF의 export.sh는 빌드에 쓰이지 않는 디버거를 찾다가 멈추므로 경로를 직접 잡는다.
#
#   ESP_HOME=<폴더> bash firmware/build-official-stackchan.sh [빌드 폴더(기본 build)] [idf.py 인자...]
#   ESP_HOME=<폴더> IDF_ACTION=flash bash firmware/build-official-stackchan.sh build -p <포트>   # 빌드한 것 올리기
set -u
: "${ESP_HOME:?ESP_HOME 을 정한다(esp-idf, tools, StackChan 이 있는 폴더)}"
BUILD_DIR="${1:-build}"
ACTION="${IDF_ACTION:-build}"   # 다른 idf.py 동작이 필요하면 IDF_ACTION 으로(예: reconfigure, flash)
shift || true   # 나머지 인자는 idf.py에 그대로 넘긴다(예: -D SDKCONFIG=<폴더>/sdkconfig)
T="$ESP_HOME/tools"
export IDF_TOOLS_PATH="$T"
export IDF_PATH="$ESP_HOME/esp-idf"
# idf_tools.py install-python-env 가 만든 가상환경(파이썬 버전에 따라 이름이 다르다. 예: idf6.1_py3.13_env)
export IDF_PYTHON_ENV_PATH="${IDF_PYTHON_ENV_PATH:-$(ls -d "$T"/python_env/idf6.1_py*_env 2>/dev/null | tail -1)}"
[[ -d "$IDF_PYTHON_ENV_PATH" ]] || { echo "멈춤: $T/python_env/idf6.1_py*_env 가 없다. idf_tools.py install-python-env 를 먼저 한다."; exit 2; }
export ESP_IDF_VERSION=6.1
export ESP_ROM_ELF_DIR="$(ls -d "$T"/tools/esp-rom-elfs/*/ | tail -1)"
GCC_BIN="$(ls -d "$T"/tools/xtensa-esp-elf/*/xtensa-esp-elf/bin | tail -1)"
CMAKE_BIN="$(ls -d "$T"/tools/cmake/*/bin | tail -1)"
NINJA_BIN="$(ls -d "$T"/tools/ninja/* | tail -1)"
export PATH="$IDF_PYTHON_ENV_PATH/bin:$GCC_BIN:$CMAKE_BIN:$NINJA_BIN:$IDF_PATH/tools:/usr/bin:/bin:/usr/local/bin"

cd "$ESP_HOME/StackChan/firmware" || exit 2
echo "source=$(git -C .. log -n 1 --format='%h %ad' --date=short) build_dir=$BUILD_DIR"
t1=$(date +%s)
idf.py -B "$BUILD_DIR" "$@" "$ACTION"
code=$?
echo "build-exit=$code secs=$(( $(date +%s) - t1 ))"
exit $code
