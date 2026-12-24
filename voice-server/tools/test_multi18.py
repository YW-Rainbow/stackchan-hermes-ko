"""여러 사람 멈춤 기준(barge.multi) 시험(서버 밖, 소리 파일·모델 없이). 가짜 환경은 test_barge18.py 와 같다.

실행(저장소 맨 위에서):
  REF_CORE=<xiaozhi-server 0.9.8 또는 0.9.9 의 core 폴더> uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy \
    python voice-server/tools/test_multi18.py
  원본 코드는 REF_CORE 에서 읽는다. 지정하지 않으면 저장소 맨 위 .reference/core 를 찾고, 없으면 안내하고 끝낸다.
  원본 receiveAudioHandle·abortHandle·asr/base·sherpa_onnx_local·listenMessageHandler 와 custom 의 sherpa_ko·barge·speaker·names 를
  그대로 부르고, 받아쓰기 모델·웹소켓·VAD·두뇌·목소리 특징값(embed)만 가짜로 둔다. 판정 기준(accept·reject·min_seconds)은
  진짜 SpeakerLabeler.label 이 그대로 적용한다. 소리는 숫자로 만든 가짜 PCM 이고 저장하지 않는다.
  여러 사람이 로봇 말에 겹쳐 말한 28번의 예시 분포('로봇 말 시작 뒤 초')를 가짜 흐름으로 재현해 전후 멈춤 횟수를 비교한다
  (multi.sound_stop 기본 false → 0번, true(소리 기준 동작) → 22·27번). 부르는 말('스택찬') 시나리오는 따로 본다.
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
import types
from collections import deque

import numpy as np

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import _ref18  # noqa: E402  원본 판(0.9.8·0.9.9) 맞추기
REF = _ref18.ref_core()
LOGS = []


class _Log:
    def bind(self, **_):
        return self

    def info(self, m, **_):
        LOGS.append(str(m))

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

    @classmethod
    def from_sense_voice(cls, **kw):
        return cls()

    from_paraformer = from_sense_voice

    def create_stream(self):
        return FakeStream()

    def decode_stream(self, s):
        time.sleep(FakeRecognizer.delay)   # 실제 decode 처럼 스레드를 붙잡는다
        FakeRecognizer.threads.append(threading.current_thread().name)
        FakeRecognizer.seen.append(set(np.round(np.asarray(s.samples) * 32768).astype(np.int32).tolist()))
        s.result.text = FakeRecognizer.texts.pop(0) if FakeRecognizer.texts else ""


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
from core.providers.asr.sherpa_ko import ASRProvider  # noqa: E402  바뀐 것
from core.stackchan import barge, body, names, speaker  # noqa: E402  바뀐 것

TMP = tempfile.mkdtemp(prefix="multi18_")
MODEL_DIR, OUT_DIR = os.path.join(TMP, "model"), os.path.join(TMP, "out")
os.makedirs(MODEL_DIR)
for f in ("model.int8.onnx", "tokens.txt"):
    open(os.path.join(MODEL_DIR, f), "w").close()
ENROLL = os.path.join(TMP, "enroll.json")
with open(ENROLL, "w", encoding="utf-8") as f:
    json.dump({"speakers": {"소유자": [1.0, 0.0]}}, f)

# ---- 가짜 목소리 특징값: 말소리 대부분이 20000 이상이면 소유자(점수 1.0), 아니면 0.30(reject 0.40 아래 → [다른 사람]) ----
EMBED = {"delay": 0.0, "calls": 0, "raise": False}
OWNER_VEC = np.array([1.0, 0.0], dtype=np.float32)
OTHER_VEC = np.array([0.3, float(np.sqrt(1 - 0.09))], dtype=np.float32)


def fake_embed(extractor, samples, sample_rate):
    EMBED["calls"] += 1
    time.sleep(EMBED["delay"])   # 실제 판정처럼 스레드를 붙잡는다
    if EMBED["raise"]:
        raise RuntimeError("가짜 판정 실패")
    v = np.abs(np.round(np.asarray(samples) * 32768))
    voiced = v[v >= 1000]
    return OWNER_VEC if voiced.size and (voiced >= 20000).mean() > 0.5 else OTHER_VEC


speaker.make_extractor = lambda model, num_threads=2: object()
speaker.embed = fake_embed
names.configure({"assistant": {"name": "스택찬", "call_words": ["스택찬"]}}, source="시험")

BARGE_ON = {"enabled": True}   # 여러 사람 칸 없음 = 기존 끼어들기와 같음
MULTI_ON = {"enabled": True, "multi": {"enabled": True}}   # 나머지는 기본값(180초·2번·소리 멈춤 꺼짐)
MULTI_SOUND = {"enabled": True, "multi": {"enabled": True, "sound_stop": True}}   # 소리 기준 동작(1500ms·900ms 소리 기준)
SPEAKER = {"model": "가짜", "enroll": ENROLL}   # accept 0.55·reject 0.40·min_seconds 1.5 기본값


def make_asr(barge_cfg, decode_in_thread=True):
    cfg = {"model_dir": MODEL_DIR, "output_dir": OUT_DIR, "language": "ko", "decode_in_thread": decode_in_thread,
           "speaker": SPEAKER}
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


def guest():
    _n[0] += 1   # 프레임마다 다른 값(같은 말 다시 받아쓰기 막음에 걸리지 않게). 2000~16999: [다른 사람]
    return np.full(960, 2000 + _n[0] % 15000, dtype=np.int16).tobytes()


def owner():
    _n[0] += 1   # 21000~29999: 소유자
    return np.full(960, 21000 + _n[0] % 9000, dtype=np.int16).tobytes()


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


# ---- 예시 분포: 여러 사람이 있을 때 끼어들기 28번의 '로봇 말 시작 뒤 초'. 주변 사람 말 길이(기록의 '말 X초')는 1.5~6.6초를
# 고르게 28개로 나눠 섞어 붙인다(j = 11i mod 28, 무작위 없음). 기록 길이에는 앞 10프레임(0.6초)과 말 끝 침묵(VAD 0.5초)이 들어 있다 ----
EVENTS = ([0.6] * 6 + [0.66] * 2 + [0.72] * 2 + [0.96] * 2 + [1.08, 1.14, 1.2, 1.56] + [1.62] * 2 + [1.68] * 2
          + [3.12, 3.84, 4.2, 4.86, 6.54, 6.66, 8.34, 17.04])
DURS = [1.5 + 5.1 * ((11 * i) % 28) / 27 for i in range(len(EVENTS))]
MODELS = {"기록 길이 − 1.1초를 말소리로": lambda d: max(6, round((d - 1.1) / 0.06)),   # 혼자 기준으로는 멈췄으니 0.36초 이상
          "기록 길이 전부를 말소리로(상한)": lambda d: round(d / 0.06)}


def expect(start, n, guard_frames, need_frames):
    """이어진 말소리(start+1 ~ start+n 프레임)가 보호 시간 뒤에 need_frames 이상 있으면 멈춘다(손 계산과 같은 식)."""
    return 1 if (start + n) - max(start + 1, guard_frames) + 1 >= need_frames else 0
SOLO_LOG = re.compile(r"^끼어들기: 말소리 \d+\.\d\d초 이어져 로봇 말 멈춤\(로봇 말 시작 뒤 \d+\.\d\d초, 이 연결 \d+번째\)$")


def fired(conn):
    return getattr(conn, "_sc_barge", {}).get("count", 0)


async def direct(asr, conn, haves, frame=guest):   # 바뀐 receive_audio 를 VAD 결과로 바로 부른다(받아쓰기 없음)
    for h in haves:
        await asr.receive_audio(conn, frame() if h else SILENT, h)


async def push_rt(conn, frames, pace=0.06):   # 실제 시간 간격으로 한 프레임씩(루프 밖 판정이 끝날 틈)
    for f in frames:
        await handleAudioMessage(conn, f)
        await asyncio.sleep(pace)


def set_multi(conn):   # 겹치지 않은 [다른 사람] 말 두 번을 바로 알린다(전체 흐름은 시나리오 2 에서 따로 확인)
    barge.heard(conn, True, False)
    barge.heard(conn, True, False)


async def replay(asr, tag, multi_on, voice, sound=True):
    """(멈춘 횟수, 손 계산 횟수). 혼자 기준: 0.3초 뒤 말소리 6프레임, 여러 사람: 소리 멈춤 켜짐이면 1.5초 뒤 15프레임, 꺼짐이면 0번."""
    total, want = 0, 0
    for i, (t, d) in enumerate(zip(EVENTS, DURS)):
        k = Conn(f"replay-{tag}-{i}", asr)
        if multi_on:
            set_multi(k)
        k.client_is_speaking = True
        start, n = max(0, round((t - 0.36) / 0.06)), voice(d)   # 혼자 기준(말소리 0.36초)으로 t 에 멈춘 말
        await direct(asr, k, [False] * start + [True] * n + [False] * 10)
        total += fired(k)
        want += (expect(start, n, 25, 15) if sound else 0) if multi_on else expect(start, n, 5, 6)
    await asyncio.sleep(0.05)   # 루프 밖 판정 정리
    return total, want


async def turn(conn, frames, text, speaking, voice=guest, pre=6):
    conn.client_is_speaking = speaking
    FakeRecognizer.texts = [text]
    await push(conn, [SILENT] * pre + [voice() for _ in range(frames)] + [SILENT] * 12)


def label_of(sid, text):
    speaker._tags[sid] = ["소유자"]   # 직전 말은 소유자
    out = speaker.tag_dialogue(sid, [{"role": "user", "content": "앞 말"}, {"role": "user", "content": text}])
    return out[-1]["content"]


async def main():
    # ===== 1. 꺼짐 회귀: 여러 사람 칸이 없거나 꺼져 있으면 지금과 같다 =====
    asr = make_asr(BARGE_ON)
    check("꺼짐: multi 칸이 없으면 여러 사람 꺼짐", asr.barge_on and not asr.multi and not barge.multi_enabled())
    before = {}
    for name, voice in MODELS.items():
        before[name], want = await replay(asr, "plain-" + name, False, voice)
        check(f"예시 분포(혼자 기준, {name}): 28번 모두 멈춤", before[name] == want == 28, f"{before[name]} / 손 계산 {want}")
    bl = [m for m in LOGS if m.startswith("끼어들기")]
    check("꺼짐: 멈춤 기록 형식 그대로", bl and all(SOLO_LOG.match(m) for m in bl), str(bl[:2]))
    c = Conn("plain-guests", asr)
    for text in ("우리 같이 놀자", "이거 내 거야", "저기 가 보자"):
        await turn(c, 30, text, False)
        c.client_is_speaking = False
    check("꺼짐: [다른 사람] 말이 이어져도 여러 사람 상태가 되지 않음",
          not barge.multi_active(c) and not hasattr(c, "_sc_utt_overlap") and not c._sc_barge["others"])
    c = Conn("plain-call", asr); c.client_is_speaking = True
    FakeRecognizer.texts = ["스택찬 뭐 해"]
    await direct(asr, c, [False] * 4)
    await push(c, [guest() for _ in range(5)] + [SILENT] * 12)   # VAD 말소리 0.3초: 소리로는 못 멈춤
    check("꺼짐: 겹친 짧은 비소유자 '스택찬…'는 지금처럼 버리고 멈추지 않음", stops(c) == 0 and c.chats == [], f"stop {stops(c)} {c.chats}")

    asr = make_asr({"enabled": True, "multi": {"enabled": False}})
    check("꺼짐: multi.enabled false 면 꺼짐", not asr.multi and not barge.multi_enabled())
    check("꺼짐: multi.enabled false 예시 분포도 28번",
          (await replay(asr, "mfalse", False, MODELS["기록 길이 − 1.1초를 말소리로"]))[0] == 28)
    asr = make_asr({"enabled": False, "multi": {"enabled": True}})
    check("꺼짐: 끼어들기(barge.enabled)가 꺼져 있으면 여러 사람도 꺼짐", not asr.barge_on and not asr.multi and not barge.multi_enabled())

    # ===== 2. 켜짐: 여러 사람 상태 들어가기(전체 흐름: VAD → 받아쓰기 → 판정) =====
    asr = make_asr(MULTI_ON)
    check("켜짐: multi.enabled true 로 켜짐", asr.multi and barge.multi_enabled())
    check("켜짐: sound_stop 은 기본 false", barge._cfg["multi"]["sound_stop"] is False, str(barge._cfg["multi"]))
    c = Conn("guests", asr)
    await turn(c, 30, "嗯。", False)   # 한글 없는 받아쓰기(잡음)는 세지 않는다
    c.client_is_speaking = False
    await turn(c, 30, "엄마 이거 봐", False)   # 다른 사람을 부른 말: 답은 안 하지만 [다른 사람]으로 센다
    c.client_is_speaking = False
    check("한 번(그리고 잡음)으로는 켜지지 않음(min_others 2)", not barge.multi_active(c), str(c._sc_barge["others"]))
    await turn(c, 30, "우리 같이 놀자", False)
    c.client_is_speaking = False
    on_logs = [m for m in LOGS if m.startswith("여러 사람: 켜짐")]
    check("로봇이 말하지 않을 때의 [다른 사람] 말 두 번이면 여러 사람 상태", barge.multi_active(c) and len(on_logs) == 1, str(on_logs))
    check("켜짐 기록은 숫자만(말 내용 없음)", on_logs and "놀자" not in on_logs[0] and re.search(r"\d", on_logs[0]), str(on_logs))
    other = Conn("guests-other", asr)
    check("연결 격리: 다른 연결은 여러 사람 상태가 아님", not barge.multi_active(other))
    other.client_is_speaking = True
    await direct(asr, other, [False] * 4 + [True] * 10)
    check("연결 격리: 다른 연결은 혼자 기준(0.6초)으로 멈춤", fired(other) == 1 and other._sc_barge["since"] <= 660,
          str(other._sc_barge["since"]))

    # ===== 3. 예시 분포 전후: 소리 멈춤 꺼짐(기본) → 0번, 켜짐(소리 기준 동작) → 22·27번 =====
    real = "기록 길이 − 1.1초를 말소리로"
    off = {}
    for name, voice in MODELS.items():
        off[name], want = await replay(asr, "multi-off-" + name, True, voice, sound=False)
        print(f"  예시 분포 재현({name}, sound_stop false): 끼어들기 멈춤 {before[name]}번 → 여러 사람 상태 {off[name]}번")
        check(f"소리 멈춤 꺼짐({name}): 주변 사람 말소리로는 한 번도 멈추지 않음(28 → 0)", off[name] == want == 0, f"{off[name]} / {want}")
    k = Conn("multi-off-late", asr); set_multi(k); k.client_is_speaking = True
    await direct(asr, k, [False] * 30 + [True] * 60)   # 1.8초에 시작해 3.6초 이어진 주변 사람 말
    await asyncio.sleep(0.05)
    await direct(asr, k, [True] * 2)
    check("소리 멈춤 꺼짐: 로봇 말 1.8초 뒤 3.6초 이어진 주변 사람 말소리에도 멈추지 않음", fired(k) == 0 and stops(k) == 0)

    asr = make_asr(MULTI_SOUND)
    check("sound_stop true 로 켜짐", barge._cfg["multi"]["sound_stop"] is True)
    after = {}
    for name, voice in MODELS.items():
        after[name], want = await replay(asr, "multi-" + name, True, voice)
        print(f"  예시 분포 재현({name}, sound_stop true): 끼어들기 멈춤 {before[name]}번 → 여러 사람 상태 {after[name]}번(손 계산 {want}번)")
        check(f"소리 멈춤 켜짐({name}): 멈춘 횟수가 손 계산과 같음", after[name] == want, f"{after[name]} / {want}")
    check("소리 멈춤 켜짐: 주변 사람 말로 멈추는 횟수가 줄어듦(28 → 22)", after[real] == 22 and after[real] < before[real], str(after))
    check("소리 멈춤 켜짐(상한): 기록 길이 전부가 말소리였다면 거의 줄지 않음(28 → 27)", after["기록 길이 전부를 말소리로(상한)"] == 27, str(after))
    k = Conn("multi-early", asr); set_multi(k); k.client_is_speaking = True
    await direct(asr, k, [False] * 4 + [True] * 30)   # 0.24초에 시작한 1.8초 말
    check("소리 멈춤 켜짐: 로봇 말 1.5초 안 말소리는 세지 않음(guard 1500ms)", fired(k) == 0)
    k = Conn("multi-late", asr); set_multi(k); k.client_is_speaking = True
    await direct(asr, k, [False] * 30 + [True] * 14)   # 1.8초에 시작해 0.84초
    check("소리 멈춤 켜짐: 말소리 0.9초 안 되면 멈추지 않음(min_voice 900ms)", fired(k) == 0)
    await direct(asr, k, [True] * 2)
    check("소리 멈춤 켜짐: 말소리 0.9초 이어지면 멈춤", fired(k) == 1 and any("(여러 사람, 로봇 말 시작 뒤" in m for m in LOGS))
    await asyncio.sleep(0.05)
    asr = make_asr(MULTI_ON)   # 아래는 기본(소리 멈춤 꺼짐)

    # ===== 4. 주의 자료: 소유자 혼자인데 로봇 말과 겹쳐 [다른 사람]으로 나온 말 → 켜지지 않음 =====
    c = Conn("owner-alone", asr)
    n_on = len([m for m in LOGS if m.startswith("여러 사람: 켜짐")])
    for text, frames in (("잠깐만", 18), ("잠깐만", 17), ("예.", 15), ("이제 그만만해", 25)):
        c.sc_prev_text = "오늘은 맑고 따뜻한 하루예요"
        await turn(c, frames, text, True)   # 겹친 말, 판정은 [다른 사람](가짜 embed 0.30)
    await turn(c, 30, "내일 날씨 알려 줘", False, voice=owner)
    c.client_is_speaking = False
    await turn(c, 30, "오늘 뭐 먹지", False)   # 멀리서 말해 겹치지 않고 [다른 사람]으로 나온 한 번
    c.client_is_speaking = False
    check("주의 자료: 겹친 [다른 사람] 4번 + 겹치지 않은 1번으로는 여러 사람 상태가 되지 않음",
          not barge.multi_active(c) and len(c._sc_barge["others"]) == 1
          and len([m for m in LOGS if m.startswith("여러 사람: 켜짐")]) == n_on, str(c._sc_barge["others"]))
    check("주의 자료: 그동안 혼자 기준으로 빨리 멈춤(4번)", stops(c) == 4, f"stop {stops(c)}")

    # ===== 5. 소유자 빠른 멈춤(여러 사람 상태, 판정기를 루프 밖에서 한 번) =====
    c = Conn("owner-fast", asr); set_multi(c)
    c.client_is_speaking = True
    FakeRecognizer.texts = ["내일 날씨 알려 줘"]
    EMBED["delay"] = 0.1
    await push(c, [SILENT] * 6)
    calls0 = EMBED["calls"]

    async def owner_speaks():
        frames = 0
        while stops(c) == 0 and frames < 45:
            await push_rt(c, [owner()])
            frames += 1
        await push_rt(c, [owner() for _ in range(5)])   # 멈춘 뒤에도 조금 더 말한다
        return frames

    lag, _ = await lag_during(owner_speaks())
    judged = EMBED["calls"] - calls0
    st = c._sc_barge
    fast = [m for m in LOGS if "등록한 목소리로 판정돼" in m]
    print(f"  소유자 빠른 멈춤: 로봇 말 시작 뒤 {st['since'] / 1000:.2f}초(소리 기준이면 2.34초), {fast[-1] if fast else '-'}")
    check("소유자 빠른 멈춤: 등록한 목소리로 판정돼 멈춤", stops(c) == 1 and fast, f"stop {stops(c)}")
    check("소유자 빠른 멈춤: 소리 기준(1.5초 + 0.9초)보다 먼저", st["since"] < 2340, str(st["since"]))
    check("소유자 빠른 멈춤: 같은 말에 판정 한 번", judged == 1, str(judged))
    check("소유자 빠른 멈춤: 판정 동안 루프가 막히지 않음(가짜 판정 0.1초)", lag < 0.08, f"{lag:.3f}")
    EMBED["delay"] = 0.0
    await push(c, [SILENT] * 12)
    lab = label_of("owner-fast", "내일 날씨 알려 줘")
    check("소유자 빠른 멈춤: 그 말은 끼어든 말로 문지기에 넘어가고 이름표는 [소유자]",
          c.chats == ["내일 날씨 알려 줘"] and lab.startswith("[소유자]"), f"{c.chats} {lab}")

    for sound, cfg in ((True, MULTI_SOUND), (False, MULTI_ON)):
        asr = make_asr(cfg)
        for name, setup in (("판정이 늦으면(1.5초)", lambda: EMBED.update(delay=1.5)),
                            ("판정이 실패하면", lambda: EMBED.update(delay=0.0, **{"raise": True}))):
            c = Conn(f"owner-{sound}-" + name, asr); set_multi(c)
            c.client_is_speaking = True
            setup()
            await push(c, [SILENT] * 6)
            n = 0
            while stops(c) == 0 and n < 45:
                await push_rt(c, [owner()], pace=0.02)
                n += 1
            await asyncio.sleep(1.6)   # 늦은 판정 결과가 돌아와도
            await push_rt(c, [owner() for _ in range(3)] + [SILENT] * 3, pace=0.0)
            if sound:
                check(f"소리 멈춤 켜짐, 소유자 빠른 멈춤: {name} 소리 기준으로 멈추고 한 번만",
                      stops(c) == 1 and 2340 <= c._sc_barge["since"] <= 2400, f"stop {stops(c)} since {c._sc_barge['since']}")
            else:
                check(f"소리 멈춤 꺼짐, 소유자 빠른 멈춤: {name} 소리로도 늦은 판정 결과로도 멈추지 않음",
                      stops(c) == 0, f"stop {stops(c)} since {c._sc_barge['since']}")
            EMBED.update(delay=0.0, **{"raise": False})
            c.client_is_speaking = False
            await push(c, [SILENT] * 12)
    c = Conn("guest-overlap", asr); set_multi(c)
    calls0 = EMBED["calls"]
    c.client_is_speaking = True
    await push(c, [SILENT] * 4)
    await push_rt(c, [guest() for _ in range(30)], pace=0.01)
    await asyncio.sleep(0.05)
    FakeRecognizer.texts = ["이거 같이 보자"]
    await push(c, [SILENT] * 12)
    check("주변 사람 말(겹침, 1.8초): 판정이 소유자가 아니라 멈추지 않고 답도 하지 않음(지금처럼 버림)",
          stops(c) == 0 and c.chats == [] and EMBED["calls"] - calls0 >= 1, f"stop {stops(c)} {c.chats}")

    # ===== 6. 스택찬·잠깐만: 누가 말했든 =====
    c = Conn("call", asr); set_multi(c)

    async def short(text, frames=16, prev="오늘은 맑고 따뜻한 하루예요", q=None):
        q = q or c   # 앞 말에서 멈추지 않았으면 로봇 말이 이어진다(로봇 말 시작 뒤 시각이 쌓인다)
        q.sc_prev_text = prev
        n0, chats0 = stops(q), len(q.chats)
        q.client_is_speaking = True
        FakeRecognizer.texts = [text]
        await push(q, [SILENT] * 4 + [guest() for _ in range(frames)] + [SILENT] * 12)   # 0.24초 뒤에 시작한 말
        return stops(q) - n0, q.chats[chats0:]

    d, new = await short("잠깐만", 8)
    check("여러 사람 상태: 주변 사람의 '잠깐만'도 멈추기만 함", d == 1 and new == [], f"{d} {new}")
    d, new = await short("스택찬 오늘 뭐 해")
    lab = label_of("call", "스택찬 오늘 뭐 해")
    check("여러 사람 상태: '스택찬'으로 시작한 주변 사람 말은 멈추고 문지기로 넘김", d == 1 and new == ["스택찬 오늘 뭐 해"], f"{d} {new}")
    check("'스택찬' 말 이름표는 판정 그대로 [다른 사람](소유자로 올리지 않음)", lab.startswith("[다른 사람]"), lab)
    d, new = await short("오늘 뭐 해 스택찬")
    check("여러 사람 상태: '스택찬'으로 끝난 말도 멈추고 문지기로 넘김", d == 1 and new == ["오늘 뭐 해 스택찬"], f"{d} {new}")
    d, new = await short("엄마 이거 봐")
    check("여러 사람 상태: 부르지 않은 겹친 주변 사람 말은 지금처럼 버리고 멈추지 않음", d == 0 and new == [], f"{d} {new}")
    d, new = await short("스택찬 안녕", prev="스택찬 안녕하세요 반가워요")
    check("로봇 문장에 든 '스택찬'(남은 소리)는 멈추지 않음", d == 0 and new == [], f"{d} {new}")
    d, new = await short("스택 쌓기 해 보자")
    check("부르는 말이 아닌 '스택…'은 기존대로 버림", d == 0 and new == [], f"{d} {new}")
    # 부르는 말 시나리오(예시 분포와 따로): 로봇 말이 이어지는 중 1.8초짜리 긴 말
    d, new = await short("엄마 저기 봐 저거 뭐야", 30)
    check("소리 멈춤 꺼짐: 긴 겹친 주변 사람 말(1.8초)도 멈추지 않고 버림", d == 0 and new == [], f"{d} {new}")
    n_log = len(LOGS)
    d, new = await short("스택찬 이거 뭐야 알려 줘", 30)
    check("소리 멈춤 꺼짐: 긴 주변 사람 말도 '스택찬'으로 시작하면 받아쓰기 뒤에 멈추고 문지기로",
          d == 1 and new == ["스택찬 이거 뭐야 알려 줘"] and any("부르는 말이라" in m for m in LOGS[n_log:]), f"{d} {new}")

    # 소리 멈춤을 켜면 앞 말에서 이어진 로봇 말 1.92초 뒤라 말소리 0.96초가 소리 기준(1.5초 뒤·0.9초)으로 멈춘다.
    # 이때도 부르는 말 경로는 남은 소리를 바르게 거른다
    asr = make_asr(MULTI_SOUND)
    s = Conn("call-sound", asr); set_multi(s)
    d, new = await short("엄마 이거 봐", q=s)
    check("소리 멈춤 켜짐: 1.2초 안의 짧은 주변 사람 말은 멈추지 않음(로봇 말 이어짐)", d == 0 and new == [], f"{d} {new}")
    n_log = len(LOGS)
    d, new = await short("스택찬 안녕", prev="스택찬 안녕하세요 반가워요", q=s)
    mine = LOGS[n_log:]
    check("소리 멈춤 켜짐: 소리 기준으로 멈추고(부르는 말 경로 아님), 받아쓰기는 남은 소리로 걸러 답하지 않음",
          d == 1 and new == [] and any("(여러 사람, 로봇 말 시작 뒤" in m for m in mine)
          and not any("부르는 말이라" in m for m in mine), f"{d} {new} {[m for m in mine if m.startswith('끼어들기')]}")
    d, new = await short("스택찬 안녕", prev="스택찬 안녕하세요 반가워요", q=s)   # 앞에서 멈췄으니 새 로봇 문장
    check("소리 멈춤 켜짐: 새 로봇 문장에서 로봇 문장에 든 '스택찬'(남은 소리)는 멈추지 않음", d == 0 and new == [], f"{d} {new}")

    # ===== 7. 기한 만료 =====
    asr = make_asr({"enabled": True, "multi": {"enabled": True, "window_s": 0.3}})
    k = Conn("expire", asr); set_multi(k)
    check("기한: 켜짐", barge.multi_active(k))
    await asyncio.sleep(0.35)
    k.client_is_speaking = True
    await direct(asr, k, [False] * 4 + [True] * 10)
    check("기한: 마지막 [다른 사람] 말 뒤 window_s 가 지나면 저절로 꺼지고 혼자 기준으로 멈춤",
          not barge.multi_active(k) and fired(k) == 1 and any(m.startswith("여러 사람: 꺼짐") for m in LOGS))
    k = Conn("expire-window", asr)
    barge.heard(k, True, False)
    await asyncio.sleep(0.35)
    barge.heard(k, True, False)
    check("기한: window_s 밖의 [다른 사람] 말은 세지 않음", not barge.multi_active(k))
    barge.heard(k, True, True)
    check("겹친 [다른 사람] 말은 세지 않음", not barge.multi_active(k))

    # ===== 8. 여러 사람 상태에서도 기존 예외 그대로(소리 기준·소유자 판정 두 경로가 다 살아 있는 sound_stop true 로 본다) =====
    asr = make_asr(MULTI_SOUND)
    for name, setup in (("기기 AEC 알림 연결", lambda q: setattr(q, "client_aec", True)),
                        ("폰 manual", lambda q: setattr(q, "client_listen_mode", "manual")),
                        ("기존 auto", lambda q: setattr(q, "client_listen_mode", "auto")),
                        ("얼굴 터치로 듣기 꺼짐", lambda q: setattr(q, "sc_listen_off", True)),
                        ("공연 중", lambda q: setattr(q, "sc_show", {"sid": "x"})),
                        ("로봇이 말하지 않을 때", lambda q: setattr(q, "client_is_speaking", False))):
        q = Conn("multi-fp-" + name, asr); set_multi(q); q.client_is_speaking = True
        setup(q)
        await direct(asr, q, [False] * 6 + [True] * 50, frame=owner)
        await asyncio.sleep(0.05)
        await direct(asr, q, [True] * 2, frame=owner)
        check(f"여러 사람 상태에서도 끼어들지 않음: {name}", fired(q) == 0 and stops(q) == 0)
    await asyncio.sleep(0.05)


try:
    asyncio.run(main())
finally:
    shutil.rmtree(TMP, ignore_errors=True)
for m in LOGS:
    if m.startswith("여러 사람: 켜짐"):
        print(f"\n여러 사람 기록 예(숫자만): {m}")
        break
print(f"{sum(RESULTS)}/{len(RESULTS)} 통과")
sys.exit(0 if RESULTS and all(RESULTS) else 1)
