"""말 겹침(끼어들기)·받아쓰기 루프 밖 시험(서버 밖, 소리 파일·모델 없이).

실행(저장소 맨 위에서):
  REF_CORE=<xiaozhi-server 0.9.8 또는 0.9.9 의 core 폴더> uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy \
    python voice-server/tools/test_barge18.py
  원본 코드는 REF_CORE 에서 읽는다. 지정하지 않으면 저장소 맨 위 .reference/core 를 찾고, 없으면 안내하고 끝낸다.
  원본 receiveAudioHandle·abortHandle·asr/base·sherpa_onnx_local·listenMessageHandler 와 custom 의 sherpa_ko·barge·speaker 를
  그대로 부르고, 받아쓰기 모델·웹소켓·VAD·두뇌만 가짜로 둔다. 소리는 숫자로 만든 가짜 PCM 이고 저장하지 않는다
  (원본 경로가 쓰는 임시 wav 는 임시 폴더에 생겼다가 원본대로 지워진다).
종료 코드: 모두 통과 0, 하나라도 실패 1.
"""
import asyncio
import enum
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import traceback
import types
from collections import deque

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import _ref18  # noqa: E402  원본 판(0.9.8·0.9.9) 맞추기
REF = _ref18.ref_core()
NEW = _ref18.is_099(REF)   # listen start 에서 대기열을 따로 비우는 판(0.9.9)
LOGS = []


class _Log:
    def bind(self, **_):
        return self

    def info(self, m, exc_info=False, **_):
        LOGS.append(str(m) + (traceback.format_exc() if exc_info else ""))   # 예외 내용이 딸려 나가는지도 본다

    warning = error = debug = info


def _module(name, path=None, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    if path is not None:
        m.__path__ = path
    sys.modules[name] = m
    return m


# ---- 가짜 받아쓰기 모델(sherpa_onnx 자리) ----
class FakeStream:
    def __init__(self):
        self.result = types.SimpleNamespace(text="")
        self.samples = None

    def accept_waveform(self, sample_rate, samples):
        self.samples = samples


class FakeRecognizer:
    delay, texts, seen, threads = 0.0, [], [], []
    marks = {}   # 소리의 첫 값 → job(): 도착 순서가 아니라 입력으로 결과를 정한다
    active, peak, lock = 0, 0, threading.Lock()   # 지금·가장 많이 겹친 받아쓰기 수

    @classmethod
    def from_sense_voice(cls, **kw):
        return cls()

    from_paraformer = from_sense_voice

    def create_stream(self):
        return FakeStream()

    def decode_stream(self, s):
        F = FakeRecognizer
        with F.lock:
            F.active += 1
            F.peak = max(F.peak, F.active)
        try:
            time.sleep(F.delay)   # 실제 decode 처럼 스레드를 붙잡는다
            F.threads.append(threading.current_thread().name)
            values = np.round(np.asarray(s.samples) * 32768).astype(np.int32).tolist()
            F.seen.append(set(values))
            j = F.marks.get(values[0]) if values else None
            if j is None:
                s.result.text = F.texts.pop(0) if F.texts else ""
                return
            j["started"].set()
            if not j["gate"].wait(5):
                raise TimeoutError("시험이 문을 열지 않음")
            if j["error"]:
                raise j["error"]
            s.result.text = j["text"]
        finally:
            with F.lock:
                F.active -= 1


def job(text, held=False, error=None):
    """marks 에 넣을 받아쓰기 하나. held 면 gate 를 열 때까지 끝나지 않는다."""
    j = {"text": text, "error": error, "started": threading.Event(), "gate": threading.Event()}
    if not held:
        j["gate"].set()
    return j


# ---- 원본이 부르는 것 중 시험에 필요 없는 것만 가짜로 ----
async def _send_stt(conn, text):
    conn.stt.append(text)
    conn.client_is_speaking = True   # 원본 send_stt_message 와 같다(답 시작 = 말하는 중)


async def _noop(*a, **k):
    return False


class _Plain:
    def __init__(self, *a, **k):
        pass


_module("config", path=[]); _module("config.logger", setup_logging=lambda: _Log())
_module("sherpa_onnx", OfflineRecognizer=FakeRecognizer)
_module("modelscope", path=[]); _module("modelscope.hub", path=[])
_module("modelscope.hub.file_download", model_file_download=lambda **k: None)
_module("core", path=[os.path.join(ROOT, "custom"), REF])   # core.stackchan → custom/stackchan, core.handle → 원본
_module("core.providers", path=[os.path.join(REF, "providers")])
_module("core.providers.asr", path=[os.path.join(ROOT, "custom", "asr"), os.path.join(REF, "providers", "asr")])
_module("core.providers.asr.dto", path=[os.path.join(REF, "providers", "asr", "dto")])
_module("core.handle", path=[os.path.join(REF, "handle")])
_module("core.handle.textHandler", path=[os.path.join(REF, "handle", "textHandler")])
_module("core.utils", path=[]); _module("core.providers.tts", path=[]); _module("core.providers.tts.dto", path=[])
_module("core.utils.util", remove_punctuation_and_length=lambda t: (len(re.sub(r"[\W_]+", "", t or "")), t),
        audio_to_data=_noop, sanitize_tool_name=lambda s: s, **_ref18.util_extra(REF, _noop))
_ref18.install_voiceprint(REF, _module)
_module("core.utils.output_counter", check_device_output_limit=lambda *a: False)
_module("core.utils.dialogue", Message=_Plain)
_module("core.handle.intentHandler", handle_user_intent=_noop)
_module("core.handle.reportHandle", enqueue_asr_report=lambda *a, **k: None)
_module("core.handle.sendAudioHandle", send_stt_message=_send_stt, send_tts_message=_noop, SentenceType=_Plain)
_module("core.handle.textMessageHandler", TextMessageHandler=object)
_module("core.handle.textMessageType", TextMessageType=enum.Enum("TextMessageType", "LISTEN"))
_module("core.providers.tts.dto.dto", ContentType=_Plain, TTSMessageDTO=_Plain, SentenceType=_Plain)
_module("core.stackchan.volume"); _module("core.stackchan.show")   # 이어 듣기(hold)가 찾는 것: 이 시험에서는 hold 꺼짐

from core.handle.receiveAudioHandle import handleAudioMessage  # noqa: E402  원본
from core.handle.textHandler.listenMessageHandler import ListenTextMessageHandler  # noqa: E402  원본
from core.providers.asr import sherpa_ko  # noqa: E402  바뀐 것
from core.providers.asr.sherpa_ko import ASRProvider, SherpaProvider  # noqa: E402  바뀐 것, 원본
from core.stackchan import barge, body, speaker  # noqa: E402  바뀐 것

DECODED, OWN = [], []   # 원본 _decode 가 받은 (파일 경로, 그때 파일이 있었나) / 자체 _decode_pcm 이 불린 스레드


def _spy_decode(self, path, _real=getattr(SherpaProvider, "_decode", None)):
    DECODED.append((path, os.path.isfile(path)))
    return _real(self, path)


def _spy_own(self, pcm, _real=ASRProvider._decode_pcm):
    OWN.append(threading.current_thread().name)
    return _real(self, pcm)


if NEW:   # 부른 것만 적고 진짜 원본을 그대로 부른다
    SherpaProvider._decode = _spy_decode
ASRProvider._decode_pcm = _spy_own

TMP = tempfile.mkdtemp(prefix="barge18_")
MODEL_DIR, OUT_DIR = os.path.join(TMP, "model"), os.path.join(TMP, "out")
os.makedirs(MODEL_DIR)
for f in ("model.int8.onnx", "tokens.txt"):
    open(os.path.join(MODEL_DIR, f), "w").close()

BARGE_ON = {"enabled": True}   # 나머지는 기본값(min_voice_ms 360, gap_ms 120, guard_ms 300)


def make_asr(barge_cfg, decode_in_thread):
    cfg = {"model_dir": MODEL_DIR, "output_dir": OUT_DIR, "language": "ko"}
    if decode_in_thread is not None:   # None: 칸 없음(기존 설정)
        cfg["decode_in_thread"] = decode_in_thread
    if barge_cfg is not None:
        cfg["barge"] = barge_cfg
    return ASRProvider(cfg, True)


# ---- 가짜 연결: 원본 connection.py 의 소리 상태 칸과 reset_audio_states 를 그대로 옮김 ----
class WS:
    def __init__(self):
        self.sent = []

    async def send(self, m):
        self.sent.append(json.loads(m))


class FakeVAD:
    """silero 의 창(5개 중 3개)·말 끝 판단을 프레임(60ms) 단위로 흉내 낸다. 프레임 첫 값이 1000 이상이면 말소리."""

    def is_vad(self, conn, frame):
        loud = abs(int(np.frombuffer(frame[:2], dtype=np.int16)[0])) >= 1000
        conn._t += 60
        conn.client_voice_window.append(loud)
        have = conn.client_voice_window.count(True) >= 3
        if conn.client_have_voice and not have and conn._t - conn.vad_last_voice_time >= 480:
            conn.client_voice_stop = True
        if have:
            conn.client_have_voice = True
            conn.vad_last_voice_time = conn._t
        return have


CONNS = []


class Conn(_ref18.queue_mixin(REF)):   # 0.9.9 면 원본 대기열 메서드를 그대로 쓴다
    def __init__(self, sid, asr, mode="realtime"):
        self.session_id, self.asr, self.vad, self.client_listen_mode = sid, asr, FakeVAD(), mode
        self.client_aec = self.client_is_speaking = self.client_abort = self.close_after_chat = False
        self.need_bind, self.max_output_size, self.last_activity_time, self.config = False, 0, 0.0, {}
        self.introduced_speakers, self.voiceprint_provider = set(), None
        self.client_audio_buffer, self.client_voice_window = bytearray(), deque(maxlen=5)
        self.client_have_voice = self.client_voice_stop = self.last_is_voice = False
        self.vad_last_voice_time, self._t, self.asr_audio = 0.0, 0, []
        self.websocket, self.logger, self.stt, self.chats, self.cleared = WS(), _Log(), [], [], 0
        self.executor = _ref18.submit(lambda text: self.chats.append(text))
        self.queue_init()
        CONNS.append(self)
        body.register(self)

    def chat(self, text):
        pass

    def clear_queues(self):
        self.cleared += 1

    def clearSpeakStatus(self):
        self.client_is_speaking = False

    def reset_audio_states(self):
        self.client_audio_buffer.clear()
        self.client_have_voice = self.client_voice_stop = self.last_is_voice = False
        self.client_voice_window.clear()
        self.vad_last_voice_time = 0.0
        self.asr_audio.clear()


_n = [2000]


def loud():
    _n[0] += 1   # 프레임마다 다른 값: 앞부분이 받아쓰기에 들어갔는지 값으로 확인
    return np.full(960, _n[0], dtype=np.int16).tobytes()


SILENT = np.zeros(960, dtype=np.int16).tobytes()   # 60ms, 1920바이트


async def push(conn, frames):
    for f in frames:
        await handleAudioMessage(conn, f)


def stops(conn):
    return sum(1 for m in conn.websocket.sent if m.get("type") == "tts" and m.get("state") == "stop")


async def listen_start(conn):
    await ListenTextMessageHandler().handle(conn, {"type": "listen", "state": "start", "mode": "realtime"})


RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'✓' if ok else '✗'} {name}{'' if ok else '  ← ' + str(detail)}")


async def lag_during(coro):
    """coro 가 도는 동안 이벤트 루프가 가장 오래 멈춘 시간(초)."""
    worst, done = [0.0], [False]

    async def tick():
        while not done[0]:
            t = time.perf_counter()
            await asyncio.sleep(0.005)
            worst[0] = max(worst[0], time.perf_counter() - t - 0.005)

    task = asyncio.ensure_future(tick())
    await asyncio.sleep(0.02)
    result = await coro
    done[0] = True
    await task
    return worst[0], result


async def main():
    # ===== 1. 꺼짐(기본) 회귀: 원본·기존 동작 그대로 =====
    asr_off = make_asr(None, None)
    check("꺼짐: 설정 칸이 없으면 끼어들기 꺼짐", asr_off.barge_on is False and not barge.enabled())
    check("꺼짐: decode_in_thread 칸이 없으면 원본 받아쓰기 경로", asr_off.decode_in_thread is False)
    asr_off = make_asr(None, False)
    c = Conn("off-1", asr_off)
    c.client_is_speaking = True
    FakeRecognizer.texts = ["내일 날씨 알려 줘"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(10)] + [SILENT] * 12)
    check("꺼짐: 로봇이 말하는 중 말소리가 이어져도 서버가 멈추지 않음", stops(c) == 0 and c.cleared == 0, f"stop {stops(c)}")
    check("꺼짐: 기존 거르기(등록 목소리 아님) 그대로 버림", c.chats == [], str(c.chats))
    if NEW:   # 0.9.9 원본은 받아쓰기를 이미 asyncio.to_thread 로 루프 밖에서 돈다
        check("꺼짐(decode_in_thread false): 0.9.9 원본처럼 루프 밖 스레드에서 받아쓰기",
              FakeRecognizer.threads[-1] != threading.current_thread().name, FakeRecognizer.threads[-1:])
    else:
        check("꺼짐(decode_in_thread false): 원본처럼 루프 스레드에서 받아쓰기",
              FakeRecognizer.threads[-1] == threading.current_thread().name, FakeRecognizer.threads[-1:])

    c = Conn("off-2", asr_off)   # 원본 잘림 경로 확인: 말하는 도중 listen start 가 오면 앞부분이 지워진다
    first = loud()
    FakeRecognizer.texts = ["이삼사오"]
    await push(c, [SILENT] * 6 + [first] + [loud() for _ in range(4)])
    await listen_start(c)
    await push(c, [loud() for _ in range(6)] + [SILENT] * 12)
    first_v = int(np.frombuffer(first[:2], dtype=np.int16)[0])
    check("원본 경로 확인: 말 도중 listen start 면 앞부분이 사라짐(끼어들기 꺼짐에서는 그대로 둠)",
          FakeRecognizer.seen and first_v not in FakeRecognizer.seen[-1])

    c = Conn("off-3", asr_off)   # 짧은 '그만'도 꺼짐에서는 기존대로(두 글자 이하 버림, 멈추지 않음)
    c.client_is_speaking = True
    FakeRecognizer.texts = ["그만"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(4)] + [SILENT] * 12)
    check("꺼짐: 짧은 '그만'은 기존처럼 버리고 멈추지 않음", stops(c) == 0 and c.chats == [], f"stop {stops(c)}")

    # ===== 2. 켜짐: 정상 끼어들기 =====
    asr = make_asr(BARGE_ON, True)
    check("켜짐: barge.enabled true 로 켜짐", asr.barge_on is True)
    c = Conn("on-1", asr)
    c.client_is_speaking = True
    await push(c, [SILENT] * 6)
    first = loud()
    first_v = int(np.frombuffer(first[:2], dtype=np.int16)[0])
    await push(c, [first, loud()])
    check("켜짐: 말소리 두 프레임(0.12초)으로는 멈추지 않음", stops(c) == 0)
    n = 2
    while stops(c) == 0 and n < 12:
        await push(c, [loud()])
        n += 1
    check("켜짐: 말소리가 이어지면 받아쓰기 전에 로봇 말을 먼저 멈춤", stops(c) == 1 and c.cleared == 1, f"{n}프레임, stop {stops(c)}")
    check("켜짐: 멈춤 시점이 말 시작 0.72초 안", n <= 12, str(n))
    check("켜짐: 멈추면 서버의 '말하는 중'이 풀림", c.client_is_speaking is False)
    await listen_start(c)   # 기기가 멈춘 뒤 듣기 시작을 알리는 경우(원본은 여기서 모아 둔 소리를 비운다)
    check("앞부분 보호: listen start 뒤에도 멈추게 한 말의 첫 프레임이 남음", any(f == first for f in c.asr_audio))
    check("앞부분 보호: 원본 10프레임 보관 외에 더 붙이지 않음(무음 앞 프레임 ≤ 10)",
          sum(1 for f in c.asr_audio if f == SILENT) <= 10)
    await listen_start(c)   # 중복 알림
    FakeRecognizer.texts = ["내일 날씨 알려 줘"]
    await push(c, [loud() for _ in range(6)] + [SILENT] * 12)
    check("같은 말에는 한 번만 멈춤", stops(c) == 1, f"stop {stops(c)}")
    check("끼어든 말은 등록 목소리 거르기 대신 다음 단계(문지기)로 넘어감", c.chats == ["내일 날씨 알려 줘"], str(c.chats))
    check("앞부분 보호: 받아쓰기에 첫 프레임이 들어감", FakeRecognizer.seen and first_v in FakeRecognizer.seen[-1])
    if NEW:   # 0.9.9: decode_in_thread true 여도 원본 _decode 를 원본과 같은 asyncio.to_thread 로 돈다
        check("받아쓰기는 원본 _decode, 루프 밖 공용 스레드(전용 풀 아님)",
              len(DECODED) == len(FakeRecognizer.threads) and not OWN and not sherpa_ko._decoder
              and FakeRecognizer.threads[-1] != threading.current_thread().name, f"{len(DECODED)} {OWN} {FakeRecognizer.threads[-1:]}")
    else:
        check("받아쓰기는 루프 밖 전용 스레드", FakeRecognizer.threads[-1].startswith("sherpa_ko_decode"), FakeRecognizer.threads[-1:])

    # ===== 3. 두 번째 턴 + 멈추라는 말 =====
    check("두 번째 턴 준비: 답이 시작돼 다시 말하는 중", c.client_is_speaking is True)
    await push(c, [SILENT] * 6 + [loud() for _ in range(10)])
    check("두 번째 턴: 다시 끼어들면 또 멈춤", stops(c) == 2, f"stop {stops(c)}")
    FakeRecognizer.texts = ["이제 그만만해"]
    await push(c, [SILENT] * 12)
    check("'이제 그만만해'는 멈추기만 하고 답하지 않음", c.chats == ["내일 날씨 알려 줘"], str(c.chats))

    # ===== 4. 오탐 =====
    def fired(conn):
        return getattr(conn, "_sc_barge", {}).get("count", 0)

    async def direct(conn, haves):   # 바뀐 receive_audio 를 VAD 결과로 바로 부른다
        for h in haves:
            await asr.receive_audio(conn, loud() if h else SILENT, h)

    c = Conn("fp-noise", asr); c.client_is_speaking = True
    await direct(c, [False] * 6 + [True, True, False, False, False] * 5)
    check("오탐: 띄엄띄엄한 단발 잡음은 멈추지 않음", fired(c) == 0 and stops(c) == 0)
    c = Conn("fp-guard", asr); c.client_is_speaking = True
    await direct(c, [True] * 5 + [False] * 4)
    check("오탐: 로봇 말 시작 직후(0.3초) 울림은 세지 않음", fired(c) == 0)
    c = Conn("fp-stale", asr)
    c.client_have_voice = True; c.client_voice_window.extend([True] * 5)
    await direct(c, [True] * 5)
    c.client_is_speaking = True
    await direct(c, [True])
    check("오탐: 말하기 전부터 남은 '말소리 있음' 표시로 멈추지 않음", fired(c) == 0)
    c = Conn("fp-servo", asr); c.client_is_speaking = True
    await direct(c, [False] * 30)   # body 마이크 막기(서보) 동안 VAD 는 False 를 돌려준다
    check("오탐: 서보 소리(VAD 막힘)로 멈추지 않음", fired(c) == 0)
    for name, setup in (("기기 AEC 알림 연결(원본이 이미 끊음, 겹치지 않음)", lambda k: setattr(k, "client_aec", True)),
                        ("폰 manual", lambda k: setattr(k, "client_listen_mode", "manual")),
                        ("기존 auto", lambda k: setattr(k, "client_listen_mode", "auto")),
                        ("얼굴 터치로 듣기 꺼짐", lambda k: setattr(k, "sc_listen_off", True)),
                        ("공연 중", lambda k: setattr(k, "sc_show", {"sid": "x"})),
                        ("로봇이 말하지 않을 때", lambda k: setattr(k, "client_is_speaking", False))):
        c = Conn("fp-" + name, asr); c.client_is_speaking = True
        setup(c)
        await direct(c, [False] * 6 + [True] * 12)
        check(f"끼어들지 않음: {name}", fired(c) == 0 and stops(c) == 0)

    # ===== 5. 권한: 멈춤은 본인 확인이 아님 =====
    speaker._state["unsure"] = "확인 안 됨"
    asr.labeler.enabled, asr.labeler.names = True, ["소유자"]
    verdict = [("확인 안 됨", None)]
    asr.labeler.label = lambda samples, sr: verdict[0]

    async def turn(sid, text, speaking, judged):
        k = Conn(sid, asr)
        k.client_is_speaking = speaking
        speaker._tags[sid] = ["소유자"]   # 직전 말은 소유자
        verdict[0] = judged
        FakeRecognizer.texts = [text]
        await push(k, [SILENT] * 6 + [loud() for _ in range(10)] + [SILENT] * 12)
        return k

    k = await turn("perm-control", "응 그래", False, ("확인 안 됨", None))
    out = speaker.tag_dialogue("perm-control", [{"role": "user", "content": "앞 말"}, {"role": "user", "content": "응 그래"}])
    check("기존 유지: 끼어들지 않은 짧은 말은 직전 이름표를 이어받음", out[-1]["content"].startswith("[소유자]"), out[-1]["content"])
    k = await turn("perm-barge", "불 꺼 줘", True, ("확인 안 됨", None))
    out = speaker.tag_dialogue("perm-barge", [{"role": "user", "content": "앞 말"}, {"role": "user", "content": "불 꺼 줘"}])
    check("권한: 끼어든 짧은 말은 직전 소유자 이름표를 이어받지 않음", stops(k) == 1 and out[-1]["content"].startswith("[확인 안 됨]"),
          f"stop {stops(k)}, {out[-1]['content']}")
    k = await turn("perm-follow", "볼륨 줄여", True, ("확인 안 됨", 0.5))
    out = speaker.tag_dialogue("perm-follow", [{"role": "user", "content": "앞 말"}, {"role": "user", "content": "볼륨 줄여"}],
                               follow_owner="소유자")
    check("권한: 끼어든 애매한 말은 '소유자 대화 이어받기'로 소유자가 되지 않음", out[-1]["content"].startswith("[확인 안 됨]"), out[-1]["content"])
    k = await turn("perm-follow-ctl", "응", False, ("확인 안 됨", 0.5))
    out = speaker.tag_dialogue("perm-follow-ctl", [{"role": "user", "content": "앞 말"}, {"role": "user", "content": "응"}], follow_owner="소유자")
    check("기존 유지: 끼어들지 않은 애매한 짧은 대답은 소유자 대화 이어받기", out[-1]["content"].startswith("[소유자]"), out[-1]["content"])
    k = await turn("perm-stop", "그만", True, ("소유자", 0.8))
    check("이름표 밀림 막기: 멈추기만 한 말의 판정은 지움", "perm-stop" not in speaker._last and k.chats == [])
    asr.labeler.enabled = False

    # ===== 6. 짧은 '그만'(소리로 못 멈춤)·남은 소리 =====
    c = Conn("short-stop", asr); c.client_is_speaking = True; c.sc_prev_text = "오늘은 맑아요"
    FakeRecognizer.texts = ["그만"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(4)] + [SILENT] * 12)
    check("짧은 '그만': 소리로는 못 멈췄어도 받아쓰기 뒤 멈추기만 함", stops(c) == 1 and c.chats == [], f"stop {stops(c)} {c.chats}")
    c = Conn("short-echo", asr); c.client_is_speaking = True; c.sc_prev_text = "그만 놀고 공부하자"
    FakeRecognizer.texts = ["그만"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(4)] + [SILENT] * 12)
    check("로봇 문장에 '그만'이 있으면 남은 소리로 보고 멈추지 않음", stops(c) == 0 and c.chats == [])
    c = Conn("barge-echo", asr); c.client_is_speaking = True; c.sc_prev_text = "오늘 날씨는 맑고 따뜻해요"
    FakeRecognizer.texts = ["오늘 날씨는 맑고"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(10)] + [SILENT] * 12)
    check("끼어든 말이 로봇 문장 그대로면 답하지 않음", stops(c) == 1 and c.chats == [], str(c.chats))

    # ===== 7. 중단 경합·보호 시간·연결 격리 =====
    c = Conn("race-keep", asr); c.client_is_speaking = True
    await push(c, [SILENT] * 6 + [loud() for _ in range(10)])
    c._sc_barge["keep_until"] = 0.0   # 보호 시간(keep_s)이 지난 뒤의 listen start
    await listen_start(c)
    check("보호 시간이 지난 listen start 는 원본대로 비움", c.asr_audio == [])
    other = Conn("race-other", asr)
    check("연결 격리: 다른 연결의 끼어들기 상태는 그대로", fired(other) == 0 and other.asr_audio == [] and stops(other) == 0)
    c = Conn("race-late", asr); c.client_is_speaking = True
    FakeRecognizer.texts = ["잠깐만 다른 얘기"]
    await push(c, [SILENT] * 6 + [loud() for _ in range(10)] + [SILENT] * 12)
    await listen_start(c)   # 받아쓰기가 끝난 뒤 늦게 온 listen start: 지킬 것이 없다
    check("받아쓰기 뒤 늦은 listen start 는 원본대로", c.asr_audio == [] and c.chats == ["잠깐만 다른 얘기"], str(c.chats))

    # ===== 7-2. 보호 중 listen start 와 원본 대기열(0.9.9 는 discard_queued_audio 로 따로 비운다) =====
    async def protected(sid):
        """끼어들기로 멈춘 직후의 연결: 모아 둔 프레임과(0.9.9 면) 원본 _enqueue_audio_frame 으로 넣은 대기 프레임 5개."""
        k = Conn(sid, asr); k.client_is_speaking = True
        await push(k, [SILENT] * 6)
        for _ in range(12):
            if stops(k):
                break
            await push(k, [loud()])
        waiting = [loud() for _ in range(5)]
        if NEW:
            for f in waiting:
                k._enqueue_audio_frame(f)
        return k, list(k.asr_audio), (waiting if NEW else [])

    def values(frames):
        return [int(np.frombuffer(f[:2], dtype=np.int16)[0]) for f in frames if f != SILENT]

    async def drain(k):   # 원본 소비 스레드처럼 대기열을 넣은 순서대로 handleAudioMessage 에 넘긴다
        q = getattr(k, "asr_audio_queue", None)
        while q is not None and not q.empty():
            await handleAudioMessage(k, q.get_nowait())

    START = {"type": "listen", "state": "start", "mode": "realtime"}
    body._install_listen_off()   # 서버처럼 얼굴 터치 듣기 끄기(body.configure 가 까는 것)
    taken, real_take = {}, barge.take

    def spy_take(k):   # 말 끝마다 '로봇 말을 멈추게 한 말'로 다뤘는지 적는다(sherpa_ko 가 부르는 진짜 take)
        r = real_take(k)
        taken.setdefault(k.session_id, []).append(r)
        return r

    barge.take = spy_take
    c, kept, waiting = await protected("q-keep")
    if not NEW:
        # 0.9.8도 대기열은 있다. listen start에서 비우는 메서드가 없을 뿐이다.
        import queue
        c.asr_audio_queue = queue.Queue()
        waiting = [loud() for _ in range(5)]
        for frame in waiting:
            c.asr_audio_queue.put(frame)
    print(f"중복 알림 전: 모은 음성 {len(kept)}프레임, 대기 {len(waiting)}프레임")
    check("대기열 준비: 멈춘 뒤 모아 둔 말이 있음", stops(c) == 1 and len(values(kept)) >= 6, f"stop {stops(c)}, {len(kept)}")
    await ListenTextMessageHandler().handle(c, START)
    await ListenTextMessageHandler().handle(c, START)   # 중복 알림
    check("보호: 같은 말 보호 중 listen start 에 모아 둔 프레임 내용·순서 그대로", c.asr_audio == kept, f"{len(c.asr_audio)}/{len(kept)}")
    check("보호: 원본 대기열에 따로 기다리던 프레임 내용·순서 그대로", len(waiting) == 5 and _ref18.queued(c) == waiting,
          f"{len(_ref18.queued(c))}/{len(waiting)}")
    await drain(c)
    seq = values(c.asr_audio)
    check("보호: 이어 받은 말까지 겹치거나 빠진 프레임 없이 한 줄", seq == values(kept) + values(waiting) and len(seq) == len(set(seq)),
          str(seq))
    FakeRecognizer.texts = ["불 켜 줘"]
    await push(c, [loud()] + [SILENT] * 12)
    check("보호: 받아쓰기에 첫 프레임과 대기 프레임이 모두 들어감",
          FakeRecognizer.seen and set(values(kept) + values(waiting)) <= FakeRecognizer.seen[-1])
    check("보호한 말도 끼어든 말로 다룸(소유자 이름표를 이어받지 않음)", taken.get("q-keep") == [True] and c.chats == ["불 켜 줘"],
          f"{taken.get('q-keep')} {c.chats}")
    c.client_is_speaking = False
    await push(c, [loud() for _ in range(4)])
    if NEW:
        for f in (loud(), loud()):
            c._enqueue_audio_frame(f)
    await ListenTextMessageHandler().handle(c, START)
    check("받아쓴 뒤 다음 말의 listen start 는 원본대로 비움(보호가 이어지지 않음)", c.asr_audio == [] and _ref18.queued(c) == [])
    FakeRecognizer.texts = ["다음 말"]
    await push(c, [loud() for _ in range(10)] + [SILENT] * 12)
    check("받아쓴 뒤 다음 말은 끼어든 말 표시를 이어받지 않음", taken.get("q-keep") == [True, False], str(taken.get("q-keep")))

    other, _, _ = await protected("q-other-a")
    d = Conn("q-other-b", asr)
    await push(d, [loud() for _ in range(4)])
    if NEW:
        d._enqueue_audio_frame(loud())
    await ListenTextMessageHandler().handle(d, START)
    check("연결 격리: 다른 연결의 listen start 는 원본대로 비움", d.asr_audio == [] and _ref18.queued(d) == [])

    async def ended(k):   # 받아쓰기로 가지 않고 끝난 말: 말 끝(end_ms) 만큼 조용한 프레임을 끼어들기 판단에 넘긴다
        for _ in range(int(barge._cfg["end_ms"] / 60) + 1):
            await barge.feed(k, SILENT, False)

    async def turned_off(k):   # 얼굴 터치로 듣기 끄기(listen stop) 뒤 다시 켜기
        await ListenTextMessageHandler().handle(k, {"type": "listen", "state": "stop"})
        assert k.sc_listen_off is True

    async def off_before_asr(k):   # 받아쓰기 준비 전(conn.asr 없음)에 온 listen stop
        k._asr_load_failed, k.asr = False, None
        try:
            await ListenTextMessageHandler().handle(k, {"type": "listen", "state": "stop"})
        finally:
            k.asr = asr

    async def late(k):
        k._sc_barge["keep_until"] = time.monotonic() - 0.01

    async def nothing(k):
        pass

    async def _set(k, name, value):
        setattr(k, name, value)

    for name, act, msg in (("끝난 말", ended, START), ("보호 시간이 지난 재시작", late, START),
                           ("manual 로 바꾼 listen start", nothing, dict(START, mode="manual")),
                           ("auto 로 바꾼 listen start", nothing, dict(START, mode="auto")),
                           ("앞서 모드가 바뀐 연결", lambda k: _set(k, "client_listen_mode", "auto"), START),
                           ("공연 중", lambda k: _set(k, "sc_show", {"sid": "x"}), START),
                           ("듣기 끄기 뒤 다시 켜기", turned_off, START),
                           ("받아쓰기 준비 전 듣기 끄기 뒤 켜기", off_before_asr, START)):
        k, _, _ = await protected("q-" + name)
        await act(k)
        await ListenTextMessageHandler().handle(k, msg)
        first = (k.asr_audio == [], _ref18.queued(k) == [], not getattr(k, "_pending_voice_stop", False))
        if NEW:
            k._enqueue_audio_frame(loud())
        k.client_listen_mode = "realtime"; k.sc_show = None
        await ListenTextMessageHandler().handle(k, START)   # 보호가 되살아나지 않는지 한 번 더
        check(f"보호 안 함: {name} 뒤 listen start 는 원본대로 비우고 되살리지 않음",
              all(first) and k.asr_audio == [] and _ref18.queued(k) == [], f"{first} {len(k.asr_audio)} {len(_ref18.queued(k))}")
    check("연결 격리: 다른 연결들의 처리 뒤에도 보호 중 연결의 말은 그대로", len(values(other.asr_audio)) >= 6)
    barge.take = real_take

    # ===== 8. 받아쓰기 루프 지연(개선 전후)·동시·취소 =====
    pcm = b"".join(loud() for _ in range(20))
    FakeRecognizer.delay = 0.3
    FakeRecognizer.texts = ["가"]
    lag_before, r1 = await lag_during(asr_off.speech_to_text_wrapper([pcm], "lag-before"))
    FakeRecognizer.texts = ["가"]
    lag_after, r2 = await lag_during(asr.speech_to_text_wrapper([pcm], "lag-after"))
    print(f"  루프가 멈춘 가장 긴 시간: 원본 경로 {lag_before:.3f}초 → 루프 밖 {lag_after:.3f}초 (가짜 decode 0.300초)")
    if NEW:   # 0.9.9 원본 경로도 루프를 막지 않는다. 받아쓰기는 루프 스레드가 아닌 곳에서 돈다
        check("0.9.9 원본 경로: 받아쓰기 동안 루프가 거의 멈추지 않음", lag_before < 0.1, f"{lag_before:.3f}")
        check("0.9.9 원본 경로: 받아쓰기는 루프 밖 스레드", FakeRecognizer.threads[-2] != threading.current_thread().name,
              FakeRecognizer.threads[-2:])
    else:
        check("개선 전: 받아쓰기 동안 루프가 멈춤(소리 보내기도 멈춤)", lag_before >= 0.25, f"{lag_before:.3f}")
    check("개선 후: 받아쓰기 동안 루프가 거의 멈추지 않음", lag_after < 0.1, f"{lag_after:.3f}")
    check("개선 전후 받아쓰기 결과 같음", r1[0] == r2[0] == "가" and FakeRecognizer.seen[-1] == FakeRecognizer.seen[-2])

    # 아래는 결과를 도착 순서가 아니라 입력 표식(소리의 첫 값)으로 정한다. A·B 는 loud()(2001~)와 겹치지 않는다
    A, B = 101, 102

    def marked(v):
        return np.full(960 * 20, v, dtype=np.int16).tobytes()

    async def until(cond, limit=4.0):
        end = time.monotonic() + limit
        while not cond() and time.monotonic() < end:
            await asyncio.sleep(0.01)
        return cond()

    async def cancel(task):
        task.cancel()
        try:
            await task
            return False
        except asyncio.CancelledError:
            return True

    FakeRecognizer.delay, FakeRecognizer.peak, FakeRecognizer.marks = 0.1, 0, {A: job("가"), B: job("나")}
    t = time.perf_counter()
    a, b = await asyncio.gather(asr.speech_to_text_wrapper([marked(A)], "s-a"), asr.speech_to_text_wrapper([marked(B)], "s-b"))
    took = time.perf_counter() - t
    check("동시 두 연결: 결과는 각자의 입력대로", (a[0], b[0]) == ("가", "나"), f"{a} {b}")
    if not NEW:
        check("동시 두 연결(0.9.8): 모델은 한 번에 하나씩", took >= 0.19 and FakeRecognizer.peak == 1, f"{took:.2f} {FakeRecognizer.peak}")
    FakeRecognizer.delay = 0.0

    # 긴 요청(A, 소유자)이 먼저 들어와 아직 받아쓰는 중에 짧은 요청(B, 다른 사람)이 들어온다
    asr.labeler.enabled, asr.labeler.names = True, ["소유자"]
    asr.labeler.label = lambda samples, sr: ("소유자", 0.9) if round(float(samples[0]) * 32768) == A else ("다른 사람", 0.2)
    long_text, short_text = "오늘 일정이랑 날씨를 차례로 알려 줘", "몇 시인지 알려 줘"
    FakeRecognizer.peak, FakeRecognizer.marks = 0, {A: job(long_text, held=True), B: job(short_text)}
    ja, jb = FakeRecognizer.marks[A], FakeRecognizer.marks[B]
    ca, cb = Conn("pair-long", asr), Conn("pair-short", asr)
    ta = asyncio.ensure_future(asr.handle_voice_stop(ca, [marked(A)]))
    await until(ja["started"].is_set)
    tb = asyncio.ensure_future(asr.handle_voice_stop(cb, [marked(B)]))
    if NEW:
        await until(tb.done)
        check("동시 두 연결(0.9.9): 먼저 온 긴 요청을 받아쓰는 동안 짧은 후발 요청이 먼저 끝남",
              tb.done() and not ta.done() and cb.chats == [short_text] and ca.chats == [], f"{tb.done()} {ta.done()} {cb.chats} {ca.chats}")
    else:
        await asyncio.sleep(0.1)
        check("동시 두 연결(0.9.8): 앞 요청이 끝날 때까지 뒤 요청은 시작하지 않음", not jb["started"].is_set() and cb.chats == [])
    ja["gate"].set()
    await asyncio.gather(ta, tb)
    check("동시 두 연결: 끝난 순서와 상관없이 글이 섞이지 않음", ca.chats == [long_text] and cb.chats == [short_text], f"{ca.chats} {cb.chats}")
    check(f"동시 두 연결: 겹친 받아쓰기 최대 {2 if NEW else 1}개", FakeRecognizer.peak == (2 if NEW else 1), str(FakeRecognizer.peak))
    tags = []
    for k, text in ((ca, long_text), (cb, short_text)):
        speaker._tags[k.session_id] = ["확인 안 됨"]
        tags.append(speaker.tag_dialogue(k.session_id, [{"role": "user", "content": "앞 말"}, {"role": "user", "content": text}])[-1]["content"])
    check("동시 두 연결: 소유자 이름표가 다른 연결로 새지 않음", tags[0].startswith("[소유자]") and tags[1].startswith("[다른 사람]"), str(tags))

    # 같은 연결: 원본 flush_pending_voice_stop(0.9.9)은 받아쓰기가 끝나기를 기다리지 않아 다음 말과 겹칠 수 있다
    asr.labeler.label = lambda samples, sr: ("소유자", 0.9)
    FakeRecognizer.marks = {A: job("먼저 한 말이야", held=True), B: job("나중에 한 말이야")}
    ja, jb = FakeRecognizer.marks[A], FakeRecognizer.marks[B]
    c = Conn("same-order", asr)
    ta = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(A)]))
    await until(ja["started"].is_set)
    tb = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(B)]))
    await asyncio.sleep(0.1)
    waited = not jb["started"].is_set()
    ja["gate"].set()
    await asyncio.gather(ta, tb)
    check("같은 연결: 겹쳐 들어와도 말한 순서대로 처리", waited and c.chats == ["먼저 한 말이야", "나중에 한 말이야"], f"{waited} {c.chats}")

    # 같은 연결: 받아쓰기는 끝났지만 첫 말의 화자 판정만 늦는 동안 다음 말이 온다(두 판 모두)
    def slow_first(sid, second):
        """첫 말(A, 소유자)의 판정이 gate 를 열 때까지 끝나지 않는 연결. 두뇌로 넘길 때 붙는 이름표까지 적는다."""
        started, gate = threading.Event(), threading.Event()

        def label(samples, sr):
            if round(float(samples[0]) * 32768) != A:
                return second
            started.set()
            gate.wait(5)
            return "소유자", 0.9

        asr.labeler.label = label
        FakeRecognizer.marks = {A: job("먼저 한 말이야"), B: job("나중에 한 말이야")}
        k = Conn(sid, asr)
        k.tagged = []

        def brain(text):   # 두뇌 연결처럼 넘겨받은 때 이름표를 가져간다
            k.chats.append(text)
            dialogue = [{"role": "user", "content": t} for t in k.chats]
            k.tagged.append(speaker.tag_dialogue(sid, dialogue)[-1]["content"])

        k.executor = _ref18.submit(brain)
        return k, started, gate

    c, started, gate = slow_first("slow-label", ("다른 사람", 0.2))
    n_seen = len(FakeRecognizer.seen)
    ta = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(A)]))
    ready = await until(lambda: started.is_set() and len(FakeRecognizer.seen) > n_seen and FakeRecognizer.active == 0)
    tb = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(B)]))
    early = await until(lambda: bool(c.chats), 0.3)   # 판정이 끝나기 전의 값만 보존한다
    d = Conn("slow-label-other", asr)
    await asyncio.wait_for(asr.handle_voice_stop(d, [marked(B)]), 4)
    check("화자 판정 지연: 다른 연결의 말은 기다리지 않고 끝남", ready and d.chats == ["나중에 한 말이야"] and not ta.done(), str(d.chats))
    gate.set()
    await asyncio.gather(ta, tb)
    check("화자 판정 지연: 같은 연결의 다음 말이 앞지르지 않고 둘 다 말한 순서대로 넘어감",
          not early and c.chats == ["먼저 한 말이야", "나중에 한 말이야"], f"{early} {c.chats}")
    check("화자 판정 지연: 이름표도 각자의 말에 순서대로 붙음",
          c.tagged == ["[소유자] 먼저 한 말이야", "[다른 사람] 나중에 한 말이야"], str(c.tagged))

    # 끼어든 말 표시는 기다리기 전에 그 말의 것으로 잡는다(기다린 뒤에 읽으면 False 가 된다)
    c, started, gate = slow_first("slow-barge", ("확인 안 됨", None))
    fired_now = [False]
    barge.take = lambda k: fired_now[0]
    ta = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(A)]))
    await until(started.is_set)
    fired_now[0] = True
    tb = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(B)]))
    await asyncio.sleep(0.05)
    fired_now[0] = False
    gate.set()
    await asyncio.gather(ta, tb)
    barge.take = real_take
    check("화자 판정 지연: 기다린 끼어든 말은 앞 소유자 이름표를 이어받지 않음",
          c.tagged == ["[소유자] 먼저 한 말이야", "[확인 안 됨] 나중에 한 말이야"], str(c.tagged))

    c, started, gate = slow_first("slow-cancel", ("다른 사람", 0.2))
    ta = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(A)]))
    await until(started.is_set)
    tb = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(B)]))
    await asyncio.sleep(0.05)
    cancelled = await cancel(ta)
    await asyncio.wait_for(tb, 4)
    gate.set()
    check("화자 판정 지연: 앞말이 취소되면 기다리던 다음 말만 제 이름표로 넘어감",
          cancelled and c.tagged == ["[다른 사람] 나중에 한 말이야"], f"{cancelled} {c.tagged}")
    asr.labeler.enabled = False

    FakeRecognizer.marks = {A: job("버려질 말", held=True), B: job("다음 말")}
    ja = FakeRecognizer.marks[A]
    c = Conn("cancel", asr)
    task = asyncio.ensure_future(asr.handle_voice_stop(c, [marked(A)]))
    await until(ja["started"].is_set)
    cancelled = await cancel(task)
    check("파일 수명: 취소하면 임시 wav 를 바로 지움", os.listdir(OUT_DIR) == [], str(os.listdir(OUT_DIR)))
    if not NEW:
        ja["gate"].set()   # 0.9.8 전용 스레드는 하나라 앞 받아쓰기가 끝나야 다음이 시작된다
    await asyncio.wait_for(asr.handle_voice_stop(c, [marked(B)]), 4)
    ja["gate"].set()
    await until(lambda: FakeRecognizer.active == 0)
    await asyncio.sleep(0.02)
    check("취소: 같은 연결의 다음 말은 정상이고 취소한 말은 나오지 않음", cancelled and c.chats == ["다음 말"], f"{cancelled} {c.chats}")
    check("파일 수명: 원본 임시 wav 는 모두 지워짐", os.listdir(OUT_DIR) == [], str(os.listdir(OUT_DIR)))

    # ===== 9. 기록에 받아쓴 글·예외 내용·경로가 남지 않음, 소리만 온 호출 =====
    # 0.9.8 의 false·없음은 원본 speech_to_text 를 그대로 쓰므로(원본이 글을 디버그 기록에 남긴다) 여기서는 true 만 본다
    secret = "보랏빛 고래가 부르는 시험 노래"
    for opt in ((None, False, True) if NEW else (True,)):
        p, n_dec, n_log = make_asr(None, opt), len(DECODED), len(LOGS)
        FakeRecognizer.delay, FakeRecognizer.marks = 0.2, {A: job(secret)}
        lag, got = await lag_during(p.speech_to_text_wrapper([marked(A)], "log-ok"))
        FakeRecognizer.delay = 0.0
        check(f"decode_in_thread {opt}: 결과가 맞고 그동안 루프가 거의 멈추지 않음", got[0] == secret and lag < 0.1, f"{got[0]} {lag:.3f}")
        art = p.AudioArtifacts([marked(A)], marked(A), None, None)
        got = await p.speech_to_text([marked(A)], "pcm-only", art)
        check(f"decode_in_thread {opt}: 파일 없이 소리만 줘도 받아쓰고 임시 파일을 남기지 않음",
              got == (secret, None) and os.listdir(OUT_DIR) == [], f"{got} {os.listdir(OUT_DIR)}")
        check(f"decode_in_thread {opt}: 소리가 없으면(None) 빈 결과", await p.speech_to_text([], "none", None) == ("", None))
        FakeRecognizer.marks = {A: job("", error=RuntimeError(f"{secret} {OUT_DIR}/x.wav"))}
        got = await p.speech_to_text_wrapper([marked(A)], "log-error")
        got2 = await p.speech_to_text([marked(A)], "pcm-error", art)
        check(f"decode_in_thread {opt}: 받아쓰기 예외면 빈 글, 임시 파일은 지움",
              got[0] == "" and got2 == ("", None) and os.listdir(OUT_DIR) == [], f"{got} {got2} {os.listdir(OUT_DIR)}")
        if NEW:
            calls = DECODED[n_dec:]
            check(f"decode_in_thread {opt}: 네 번 모두 원본 _decode 가 있는 파일을 읽음", len(calls) == 4 and all(ok for _, ok in calls), str(len(calls)))
        mine = "\n".join(LOGS[n_log:])
        check(f"decode_in_thread {opt}: 기록에 받아쓴 글·예외 내용·경로 없음(예외 종류와 시간만)",
              secret not in mine and OUT_DIR not in mine and "RuntimeError" in mine and "받아쓰기 0." in mine)
    if NEW:
        FakeRecognizer.marks = {A: job("버려질 말", held=True)}
        ja = FakeRecognizer.marks[A]
        task = asyncio.ensure_future(p.speech_to_text([marked(A)], "pcm-cancel", art))
        await until(ja["started"].is_set)
        cancelled = await cancel(task)
        ja["gate"].set()
        check("파일 수명: 소리만 온 호출을 취소해도 받아쓰기가 끝나면 임시 wav 를 지움",
              await until(lambda: os.listdir(OUT_DIR) == []) and cancelled, str(os.listdir(OUT_DIR)))
        check("0.9.9: 전용 풀을 만들지 않고 자체 받아쓰기를 한 번도 부르지 않음", not sherpa_ko._decoder and not OWN
              and not any(n.startswith("sherpa_ko_decode") for n in FakeRecognizer.threads), f"{len(sherpa_ko._decoder)} {len(OWN)}")
    else:
        check("0.9.8: decode_in_thread true 는 전용 스레드 하나에서만 받아씀",
              len(sherpa_ko._decoder) == 1 and OWN and all(n.startswith("sherpa_ko_decode") for n in OWN), str(set(OWN)))


try:
    asyncio.run(main())
finally:
    shutil.rmtree(TMP, ignore_errors=True)
nums = [m for m in LOGS if m.startswith("끼어들기")]
print(f"\n끼어들기 기록 예(숫자만): {nums[0] if nums else '-'}")
print(f"{sum(RESULTS)}/{len(RESULTS)} 통과")
sys.exit(0 if RESULTS and all(RESULTS) else 1)
