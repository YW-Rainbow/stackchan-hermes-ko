"""공연 모드 시험(서버 없이, 로봇 도구는 가짜). 설정은 data/config.example.yaml, 안무표는 data/show/*.json(가상 예시).
실행: uv run -q --no-project --with loguru --with pyyaml python voice-server/tools/test_show.py
1) 예문으로 부르는 말 판정  2) 가짜 연결로 공연 진행: 공연 볼륨 → 박자대로 명령 → 정리·볼륨 복원
3) 얼굴 터치(abort) 시 멈춤"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import types

import yaml

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))   # voice-server 폴더 기준
sys.path.insert(0, "custom/stackchan")
for n in ["config", "config.logger", "core", "core.utils", "core.utils.util", "core.providers", "core.providers.tools",
          "core.providers.tools.device_mcp", "core.providers.tools.device_mcp.mcp_handler", "core.stackchan", "core.handle",
          "core.handle.sendAudioHandle"]:
    sys.modules.setdefault(n, types.ModuleType(n))
from loguru import logger  # noqa: E402

sys.modules["config.logger"].setup_logging = lambda: logger
sys.modules["core.utils.util"].sanitize_tool_name = lambda s: s.replace(".", "_")
import volume  # noqa: E402

sys.modules["core.stackchan.volume"] = volume
state, calls = {"v": 60}, []


async def call_mcp_tool(conn, client, name, args, timeout=5):
    calls.append((round(time.monotonic() - T0[0], 2), name, json.loads(args)))
    if name == "self_get_device_status":
        return json.dumps({"audio_speaker": {"volume": state["v"]}})
    if name == "self_audio_speaker_set_volume":
        state["v"] = json.loads(args)["volume"]
    return "true"


sys.modules["core.providers.tools.device_mcp.mcp_handler"].call_mcp_tool = call_mcp_tool
import body  # noqa: E402
import show  # noqa: E402

sys.modules["core.stackchan"].body = body
sys.modules["core.stackchan.body"] = body
sent_audio = []


async def _do_send_audio(conn, pkt, fc):
    sent_audio.append(pkt)


sys.modules["core.handle.sendAudioHandle"]._do_send_audio = _do_send_audio
T0 = [time.monotonic()]

full = yaml.safe_load(open("data/config.example.yaml", encoding="utf-8"))
NAME = full["assistant"]["name"]                 # 로봇 이름(설정 맨 위 assistant 칸)
CALL = full["assistant"]["call_words"][0]        # 부르는 말
LLM = full["LLM"][full["selected_module"]["LLM"]]
cfg = dict(LLM["show"])
cfg["direct"] = {"sing for me": "example", "싱포미": "example"}   # 곡을 묻지 않고 바로 부르는 말(예시 설정은 비어 있어 시험에서만 채운다)
ROOT = "data/show"
HAS_AUDIO = all(os.path.exists(os.path.join(ROOT, f"{sid}.wav")) for sid in cfg["songs"])
if not HAS_AUDIO:
    # 곡 소리(.wav)는 저장소에 없다(.gitignore). 안무표(.json)는 그대로 쓰고 빈 소리 파일을 둔 임시 폴더로 낱말 판정·안무표만 본다
    ROOT = tempfile.mkdtemp(prefix="stackchan-show-test-")
    for sid in cfg["songs"]:
        if os.path.exists(os.path.join("data/show", f"{sid}.json")):
            shutil.copy(os.path.join("data/show", f"{sid}.json"), ROOT)
            open(os.path.join(ROOT, f"{sid}.wav"), "wb").close()
    print("곡 소리 파일 없음: 빈 소리로 낱말 판정·안무표만 확인한다")
n = show.configure(cfg, root=ROOT, log=print)
print("곡", n)
bad = 0
_bc = LLM["body"]
body._cfg["dance_words"], body._cfg["dance_match"] = [w.replace(" ", "") for w in _bc["dance_words"]], _bc.get("dance_match")
for said, exp in [(f"{CALL} 춤을쳐자.", "dance"), ("춤 한번 쳐볼래?", "dance"), (f"{CALL} 춤춰 줘.", "dance"), ("춤 좀 춰 봐!", "dance"),
                  ("춤추는 거 좋아해?", None), ("춤출 줄 알아?", None), (f"{CALL} 춤 한 쳐줘.", "dance"), ("나 춤추고 싶다.", None),
                  ("오늘 춤 연습했어.", None), ("춤 보여 줄래?", "dance"), (f"{NAME}에 한번 춤도쳐볼까?", "dance"),
                  ("Let's dance.", "dance"), (f"Sing for me, {NAME}.", "example"), (f"Sing for me {NAME}!", "example"),
                  (f"싱 포 미 {NAME}.", "example"), ("I want you to sing.", None), ("Dance for me.", "dance"), ("I like to dance.", None), ("Can you dance?", None),
                  ("우리 춤 출까?", "dance"), (f"{CALL} 공연하자 예시곡.", "example")]:
    got = show.parse(said, "d")
    bad += got != exp
    print("OK " if got == exp else "BAD", "(춤)", said, "->", got)
for said, exp, sid in [
    (f"{CALL} 공연하자 먼저 예시곡부터.", "example", "a"), (f"{CALL} 공연 하자.", "ask", "a"), (f"{CALL} 공연시간이야!", "ask", "a"),
    (f"{CALL} 예시곡 한번 가자!", None, "a"), ("예시곡이 뭐야?", None, "a"), ("예시곡 좋아해?", None, "a"),
    (f"{CALL} 예시곡 불러 줘.", "example", "a"), ("예시곡 틀어 줘.", "example", "a"), ("예시 곡 들려줘.", "example", "a"),
    (f"{CALL} 노래 틀어 줘.", "ask", "a"), ("송금 해 줘.", None, "a"), ("오늘 날씨 알려 줘.", None, "a"),
    (f"{CALL} 노래 불러 줘.", "ask", "a"), ("노래 해 줘.", "ask", "a"), ("이 노래 좋아해?", None, "a"), ("노래 제목이 뭐야?", None, "a"),
]:
    got = show.parse(said, sid)
    ok = got == exp
    bad += not ok
    print("OK " if ok else "BAD", said, "->", got)
show._state["last_end"], show._state["last_song"] = time.time() - 30, "example"   # 예시곡 공연 30초 뒤: 이어 부르기
for said, exp in [("노래 한번 더 해 봐.", "example"), ("노래 한 번만 더해 봐.", "example"), ("앵콜 노래 불러 줘.", "example"),
                  (f"{CALL} 예시곡 한번 가자!", "example"), ("예시곡이 뭐였지?", None), ("오늘 공연 어땠어?", None)]:
    got = show.parse(said, "b")
    ok = got == exp
    bad += not ok
    print("OK " if ok else "BAD", "(공연 뒤)", said, "->", got)
show.ask_reply("c")
got = show.parse("예시곡.", "c")
bad += got != "example"
print("OK " if got == "example" else "BAD", "(물은 뒤) 예시곡. ->", got)
marker = cfg["songs"]["example"]["marker"] + "."   # 곡 표시 문장(설정 show.songs)
got = show.audio_for(marker)
bad += got is None or (HAS_AUDIO and not got) or show.audio_for("예시곡 좋아") is not None
print("소리 바꾸기:", len(got or b"") // 1024, "KB," if HAS_AUDIO else "KB(빈 소리),", show.audio_for("예시곡 좋아") is None)


class C:
    def has_tool(self, name):
        return True


class WS:
    def __init__(self):
        self.sent = []

    async def send(self, m):
        self.sent.append((round(time.monotonic() - T0[0], 2), json.loads(m)["emotion"]))


class Conn(types.SimpleNamespace):   # body._conns 는 약한 참조라 SimpleNamespace 를 못 넣는다
    __slots__ = ("__weakref__",)


loop = asyncio.new_event_loop()
threading.Thread(target=loop.run_forever, daemon=True).start()


def run(sid, abort_at=None):
    conn = Conn(loop=loop, mcp_client=C(), session_id="s-" + sid, websocket=WS(),
                                 client_is_speaking=True, client_abort=False)
    body._conns[conn.session_id] = conn
    calls.clear()
    state["v"] = 60
    marker = show.start(conn.session_id, sid)
    T0[0] = time.monotonic()
    mod = sys.modules["core.handle.sendAudioHandle"]
    asyncio.run_coroutine_threadsafe(mod._do_send_audio(conn, b"x", {}), loop).result()
    length = show._shows[sid]["length_ms"] / 1000
    t_end = time.monotonic() + length
    while time.monotonic() < t_end:
        if abort_at and time.monotonic() - T0[0] > abort_at:
            conn.client_abort = True
            conn.client_is_speaking = False
            break
        time.sleep(0.05)
    conn.client_is_speaking = False
    while getattr(conn, "sc_show", "x") is not None:
        time.sleep(0.1)
    time.sleep(1.5)
    heads = [c for c in calls if c[1] == "self_robot_set_head_angles"]
    late = [round(c[0] * 1000 - ms + show._cfg["head_lead_ms"]) for (ms, k, v), c in
            zip([e for e in show._shows[sid]["events"] if e[1] == "head"], heads)]
    print(f"{sid}: 표시 '{marker}', 볼륨 끝 {state['v']}, 고개 {len(heads)}번, 표정 {len(conn.websocket.sent)}번, "
          f"고개 시각 오차 중앙 {sorted(late)[len(late) // 2] if late else '-'}ms·최대 {max(late) if late else '-'}ms, 마지막 고개 {heads[-1][2] if heads else '-'}")
    return conn, heads


conn, heads = run("dance")
bad += state["v"] != 60 or heads[-1][2]["yaw"] != 0 or show._state["last_song"] == "dance"
conn, heads = run("example")
bad += state["v"] != 60 or heads[-1][2]["yaw"] != 0
conn, heads = run("example", abort_at=2.0)
bad += state["v"] != 60 or len(heads) > 6
print("실패", bad)
sys.exit(1 if bad else 0)
