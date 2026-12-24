"""공개본 점검 시험(서버·네트워크 없이). 실행(저장소 맨 위나 voice-server 폴더에서):

  uv run -q --no-project --with pyyaml python voice-server/tools/test_public.py

1) 설정 예시(data/config.example.yaml): 고른 모듈이 있는지, 얹는 코드의 type 이 compose 에 연결됐는지,
   키·주소가 자리표시인지, 모두에게 여는 말(open_phrases)이 꺼져 있는지
2) docker-compose.yml: 포트를 정한 주소(BIND_ADDR)에만 열고, Hermes 네트워크 이름을 환경 변수로 받는지, 연결 파일이 있는지
3) 공연 안무표(data/show/*.json): 설정의 곡마다 안무표가 있고 명령 모양이 맞는지
4) 공개 목록(저장소 맨 위 .files-voice, 있을 때만): 목록 파일이 있고, 내부 주소·개인 경로·날짜 기록·빼기로 한 파일이 없는지
   PRIVATE_PATTERNS_FILE 환경 변수에 정규식 파일(줄마다 하나)을 주면 그 말도 찾는다. 그 파일은 공개하지 않는다.
"""
import json
import os
import re
import sys

import yaml

VS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # voice-server
ROOT = os.path.dirname(VS)
bad = 0


def check(name, ok, detail=""):
    global bad
    bad += not ok
    print("OK " if ok else "BAD", name, "" if ok else detail)


# 1) 설정 예시
cfg = yaml.safe_load(open(os.path.join(VS, "data", "config.example.yaml"), encoding="utf-8"))
sel = cfg.get("selected_module") or {}
for kind, name in sel.items():
    if kind in ("LLM", "ASR", "TTS", "VLLM", "VAD"):
        check(f"고른 모듈 {kind}.{name} 있음", name in (cfg.get(kind) or {}))
check("owner·assistant 칸", isinstance(cfg.get("owner"), dict) and isinstance(cfg.get("assistant"), dict))
check("prompt_template 파일 있음", os.path.exists(os.path.join(VS, cfg.get("prompt_template", "-"))))
llm = cfg["LLM"][sel["LLM"]]
gate = llm.get("gate") or {}
check("모두에게 여는 말 꺼짐(open_phrases 비움)", not gate.get("open_phrases"), gate.get("open_phrases"))
check("닫는 낱말 꺼짐(close_word 비움)", not gate.get("close_word"), gate.get("close_word"))

PLACEHOLDER = re.compile(r"^<[^>]+>$")
secrets = []


def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            walk(v, f"{path}.{k}")
    elif isinstance(node, list):
        for i, v in enumerate(node):
            walk(v, f"{path}[{i}]")
    elif isinstance(node, str) and re.search(r"(api_key|auth_key|token|secret|password)$", path.lower()):
        if not PLACEHOLDER.match(node):
            secrets.append(path)


walk(cfg)
check("키 칸은 자리표시만", not secrets, secrets)
text = open(os.path.join(VS, "data", "config.example.yaml"), encoding="utf-8").read()
urls = [u for u in re.findall(r"(?:https?|wss?)://([^\s\"'/]+)[^\s\"']*", text)
        if "<" not in u and "." in u.split(":")[0]]   # 자리표시와 Docker 컨테이너 이름(hermes 등)만 된다
check("주소는 자리표시만", not urls, urls)

compose_text = open(os.path.join(VS, "docker-compose.yml"), encoding="utf-8").read()
compose = yaml.safe_load(compose_text)
svc = next(iter(compose["services"].values()))
check("공식 음성 서버 0.9.9 고정", svc.get("image") == "ghcr.io/xinnan-tech/xiaozhi-esp32-server:server_0.9.9")
check("MCP 접속점에 화자 정보 전달 끔", cfg.get("mcp_forward_speaker") is False)
check("기기 토큰 인증 켬", cfg.get("server", {}).get("auth", {}).get("enabled") is True)
mounts = [v.split(":")[1] for v in svc.get("volumes", [])]
CUSTOM = {("LLM", "hermes"): "core/providers/llm/hermes", ("ASR", "sherpa_ko"): "core/providers/asr/sherpa_ko.py",
          ("TTS", "cache"): "core/providers/tts/cache.py", ("TTS", "azure"): "core/providers/tts/azure.py",
          ("TTS", "typecast"): "core/providers/tts/typecast.py", ("VLLM", "vision"): "core/providers/vllm/vision.py"}


def types_in(node, kind):
    if isinstance(node, dict):
        if isinstance(node.get("type"), str):
            yield kind, node["type"]
        for v in node.values():
            yield from types_in(v, kind)


for kind in ("LLM", "ASR", "TTS", "VLLM"):
    for k, t in types_in(cfg.get(kind) or {}, kind):
        if (k, t) in CUSTOM:
            check(f"{k} type {t} 연결됨", any(m.endswith(CUSTOM[(k, t)]) for m in mounts))

# 2) compose
ports = svc.get("ports") or []
check("포트는 BIND_ADDR 주소에만", ports and all(str(p).startswith("${BIND_ADDR") for p in ports), ports)
check("기본 주소는 이 컴퓨터 안(127.0.0.1)", all(str(p).startswith("${BIND_ADDR:-127.0.0.1}") for p in ports), ports)
net = (compose.get("networks") or {}).get("hermes") or {}
check("Hermes 네트워크 이름은 환경 변수", str(net.get("name", "")).startswith("${HERMES_NETWORK"), net)
check("권한 상승 막음(no-new-privileges)", "no-new-privileges:true" in (svc.get("security_opt") or []))
for v in svc.get("volumes", []):
    src = v.split(":")[0]
    if src.startswith("./custom"):
        check(f"연결 파일 있음 {src}", os.path.exists(os.path.join(VS, src)))
check("compose 에 개인 경로 없음", not re.search(r"/opt/data|/volume\d|NAS", compose_text))

# 3) 안무표
show = llm.get("show") or {}
KINDS = {"face", "led", "head", "fx"}
for sid in (show.get("songs") or {}):
    p = os.path.join(VS, "data", "show", f"{sid}.json")
    if not os.path.exists(p):
        check(f"안무표 {sid}.json 있음", False)
        continue
    d = json.load(open(p, encoding="utf-8"))
    ev = d.get("events") or []
    ok = (d.get("id") == sid and ev and all(len(e) == 3 and e[1] in KINDS for e in ev)
          and [e[0] for e in ev] == sorted(e[0] for e in ev) and ev[-1][0] <= d["length_ms"])
    check(f"안무표 {sid}.json 모양", bool(ok))

# 4) 공개 목록
LIST = os.path.join(ROOT, ".files-voice")
if os.path.exists(LIST):
    files = [l.strip() for l in open(LIST, encoding="utf-8") if l.strip() and not l.startswith("#")]
    check("목록에 glob 없음", not [f for f in files if any(c in f for c in "*?[")])
    missing = [f for f in files if not os.path.isfile(os.path.join(ROOT, f))]
    check("목록 파일이 모두 있음", not missing, missing)
    out = re.compile(r"(^|/)(\.config\.yaml|\.env|q\d\.txt|gate_samples\.tsv|songs\.yaml|enroll\.json)$"
                     r"|/bench/|/tmp/|/models/|\.(wav|mp3|ogg|opus|log)$")
    check("빼기로 한 파일 없음", not [f for f in files if out.search(f)], [f for f in files if out.search(f)])
    pats = [r"/opt/data", r"/volume\d", r"192\.168\.", r"\b10\.\d{1,3}\.\d{1,3}\.\d{1,3}\b",
            r"\b172\.(1[6-9]|2\d|3[01])\.", r"\b20\d\d-[01]\d(-[0-3]\d)?\b", r"(?<![\w.~-])(1[0-2]|0[1-9])-[0-3]\d(?![\w-])",
            r"tc_[0-9a-f]{16,}", r"(?i:discord|synology|trycloudflare|home ?assistant|ha_call_service)"]
    extra = os.environ.get("PRIVATE_PATTERNS_FILE")
    if extra:
        pats += [l.strip() for l in open(extra, encoding="utf-8") if l.strip() and not l.startswith("#")]
    rx = re.compile("|".join(f"(?:{p})" for p in pats))
    OFFICIAL = "zh-en-ja-ko-yue-2024-07-17"   # 공식 모델 이름에 든 배포 날짜는 버전이라 둔다
    hits = []
    for f in files:
        if f.endswith("tools/test_public.py"):   # 찾는 말을 적어 둔 이 시험 자신
            continue
        try:
            lines = open(os.path.join(ROOT, f), encoding="utf-8").read().splitlines()
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        hits += [f"{f}:{i}: {l.strip()[:100]}" for i, l in enumerate(lines, 1) if rx.search(l.replace(OFFICIAL, ""))]
    check(f"공개 파일 {len(files)}개에 개인 흔적 없음", not hits, "\n  " + "\n  ".join(hits[:40]))
else:
    print("목록(.files-voice) 없음: 4) 건너뜀")

print("실패", bad)
sys.exit(1 if bad else 0)
