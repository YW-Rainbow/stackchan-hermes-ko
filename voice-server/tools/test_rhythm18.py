"""대화 박자(설정 ASR.SherpaASR.barge.rhythm_enabled) 시험(서버 밖, 소리 파일·모델 없이).

실행(저장소 맨 위에서):
  REF_CORE=<xiaozhi-server 0.9.8 또는 0.9.9 의 core 폴더> uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy \
    python voice-server/tools/test_rhythm18.py
  가짜 환경은 tools/test_barge18.py 와 같다(REF_CORE 를 지정하지 않으면 저장소 맨 위 .reference/core 를 찾는다).
  이어 듣기 낱말(ok_short·tails·particles)은 data/config.example.yaml 의 ASR.SherpaASR.hold 를 그대로 읽고,
  기다리는 시간만 시험이 빨리 끝나게 줄인다(release_s 0.3, max_wait_s 3). 소리는 숫자로 만든 가짜 PCM 이고 저장하지 않는다.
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
import time
import types
from collections import deque

import numpy as np
import yaml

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


class FakeStream:
    def __init__(self):
        self.result = types.SimpleNamespace(text="")

    def accept_waveform(self, sample_rate, samples):
        pass


class FakeRecognizer:
    delay, texts, fail = 0.0, [], False

    @classmethod
    def from_sense_voice(cls, **kw):
        return cls()

    from_paraformer = from_sense_voice

    def create_stream(self):
        return FakeStream()

    def decode_stream(self, s):
        time.sleep(FakeRecognizer.delay)
        if FakeRecognizer.fail:
            FakeRecognizer.fail = False
            raise RuntimeError("가짜 받아쓰기 실패")
        s.result.text = FakeRecognizer.texts.pop(0) if FakeRecognizer.texts else ""


async def _send_stt(conn, text):
    conn.stt.append(text)
    conn.client_is_speaking = True


async def _noop(*a, **k):
    return False


async def _tts(conn, state, text=None):   # 원본 send_tts_message 자리(보낸 알림만 적는다)
    conn.tts_sent.append(state)


class _Plain:
    def __init__(self, *a, **k):
        pass


_module("config", path=[]); _module("config.logger", setup_logging=lambda: _Log())
_module("sherpa_onnx", OfflineRecognizer=FakeRecognizer)
_module("modelscope", path=[]); _module("modelscope.hub", path=[])
_module("modelscope.hub.file_download", model_file_download=lambda **k: None)
_module("core", path=[os.path.join(ROOT, "custom"), REF])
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
SEND = _module("core.handle.sendAudioHandle", send_stt_message=_send_stt, send_tts_message=_tts, SentenceType=_Plain)
_module("core.handle.textMessageHandler", TextMessageHandler=object)
_module("core.handle.textMessageType", TextMessageType=enum.Enum("TextMessageType", "LISTEN"))
_module("core.providers.tts.dto.dto", ContentType=_Plain, TTSMessageDTO=_Plain, SentenceType=_Plain)
_module("core.stackchan.volume", parse=lambda *a: False); _module("core.stackchan.show", parse=lambda *a: False)

from core.handle.receiveAudioHandle import handleAudioMessage  # noqa: E402  원본
from core.providers.asr.sherpa_ko import ASRProvider  # noqa: E402  바뀐 것
from core.stackchan import body, hold, prefix_fix, rhythm, speaker  # noqa: E402  바뀐 것

EXAMPLE = yaml.safe_load(open(os.path.join(ROOT, "data", "config.example.yaml"), encoding="utf-8"))
HOLD = dict(EXAMPLE["ASR"]["SherpaASR"]["hold"], release_s=0.3, max_wait_s=3.0, answer_s=0)
TMP = tempfile.mkdtemp(prefix="rhythm18_")
MODEL_DIR, OUT_DIR = os.path.join(TMP, "model"), os.path.join(TMP, "out")
os.makedirs(MODEL_DIR)
for f in ("model.int8.onnx", "tokens.txt"):
    open(os.path.join(MODEL_DIR, f), "w").close()


def make_asr(rhythm_on, barge_on=False):
    cfg = {"model_dir": MODEL_DIR, "output_dir": OUT_DIR, "language": "ko", "decode_in_thread": True, "hold": HOLD}
    if rhythm_on is not None:
        cfg["barge"] = {"rhythm_enabled": rhythm_on, "enabled": barge_on}
    return ASRProvider(cfg, True)


class FakeVAD:
    """test_barge18 과 같다. 말소리면 body 의 VAD 덮개처럼 sc_voice_at 도 적는다."""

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
            conn.sc_voice_at = time.time()
        return have


CONNS = []


class WS:
    def __init__(self):
        self.sent = []

    async def send(self, m):
        self.sent.append(json.loads(m))


def owner_voice(asr, on):
    """말한 사람 판정을 켜고 모두 소유자로(원본처럼 답이 시작되면 '말하는 중'이 되므로, 그때 들어온 말이 소유자 거르기를 통과하게)."""
    speaker._state["unsure"] = "확인 안 됨"
    asr.labeler.enabled, asr.labeler.names = on, ["소유자"]
    asr.labeler.label = lambda samples, sr: ("소유자", 0.9)


class Conn(_ref18.queue_mixin(REF)):   # 0.9.9 면 원본 대기열 메서드를 그대로 쓴다
    def __init__(self, sid, asr, mode="realtime"):
        self.session_id, self.asr, self.vad, self.client_listen_mode = sid, asr, FakeVAD(), mode
        self.client_aec = self.client_is_speaking = self.client_abort = self.close_after_chat = False
        self.need_bind, self.max_output_size, self.last_activity_time, self.config = False, 0, 0.0, {}
        self.introduced_speakers, self.voiceprint_provider = set(), None
        self.client_audio_buffer, self.client_voice_window = bytearray(), deque(maxlen=5)
        self.client_have_voice = self.client_voice_stop = self.last_is_voice = False
        self.vad_last_voice_time, self._t, self.asr_audio = 0.0, 0, []
        self.websocket, self.logger, self.stt, self.chats, self.tts_sent = WS(), _Log(), [], [], []
        self.chat_at = []
        self.executor = _ref18.submit(lambda text: (self.chats.append(text), self.chat_at.append(time.monotonic())))
        self.queue_init()
        CONNS.append(self)
        body.register(self)

    def chat(self, text):
        pass

    def clear_queues(self):
        pass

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
    _n[0] += 1
    return np.full(960, _n[0], dtype=np.int16).tobytes()


SILENT = np.zeros(960, dtype=np.int16).tobytes()


async def push(conn, frames, gap=0.0):
    for f in frames:
        await handleAudioMessage(conn, f)
        if gap:
            await asyncio.sleep(gap)


async def say(conn, text, delay=0.0, gap=0.0):
    """말 하나(말소리 10프레임 + 말 끝 무음 12프레임). 받아쓰기·이어 듣기까지 끝나면 돌아온다."""
    FakeRecognizer.texts, FakeRecognizer.delay = [text], delay
    await push(conn, [loud() for _ in range(10)], gap)
    await push(conn, [SILENT] * 12)
    FakeRecognizer.delay = 0.0


RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'✓' if ok else '✗'} {name}{'' if ok else '  ← ' + str(detail)}")


async def settle(s=None):
    await asyncio.sleep(HOLD["release_s"] + 0.5 if s is None else s)


DONE = ["몇 살이냐", "몇 시야?", "몇 시야.", "언제야?", "날씨는?", "몇 번이야."]
WAIT = ["그런데", "내가", "오늘", "오늘은", "있잖아", "저기요", "영어", "노래"]
NOUNS = ["영어", "단어", "한국어", "아시아", "노래", "고래", "올해", "동네", "필요", "아까", "분야", "바다", "강아지"]
CLEAR_Q = ["몇 살이냐", "몇 시야.", "몇 번이야.", "할까", "갈래", "뭐해", "어디야", "그렇죠", "해줘", "맞아요", "몇 살이니"]
B_TEXT = "내일 아침 일정도 같이 알려 줘."


async def race(asr, sid):
    """'그런데'를 들고 있는 동안 다음 말이 시작돼, 들고 있던 조각을 풀 때쯤 그 말을 받아쓰는 중인 경합."""
    owner_voice(asr, True)
    c = Conn(sid, asr)
    await say(c, "그런데")
    await asyncio.sleep(0.1)
    await say(c, B_TEXT, delay=1.8, gap=0.03)   # 말 0.3초, 받아쓰기 1.8초(풀기 시점과 겹침)
    await settle(1.0)
    owner_voice(asr, False)
    return c


async def main():
    # ===== 1. 꺼짐(기본) =====
    asr = make_asr(None)
    check("꺼짐: barge.rhythm_enabled 칸이 없으면 꺼짐", asr.rhythm is False and not rhythm.enabled())
    off_wait = {}
    for text in DONE[:3] + ["그런데"]:
        c = Conn("off-" + text, asr)
        t = time.monotonic()
        await say(c, text)
        await settle(1.8)   # 꺼짐: 기존 규칙(마지막 말소리 뒤 1초, 0.5초 간격)
        off_wait[text] = (c.chat_at[0] - t) if c.chat_at else None
    check("꺼짐: 기존대로 짧은 '몇 시야.'·'요일이냐'는 들고 기다렸다 답함",
          all(off_wait[t] is not None and off_wait[t] >= HOLD["release_s"] for t in DONE[:3] if not t.endswith("?")), off_wait)
    c = await race(asr, "off-race")
    check("개선 전 재현: 받아쓰는 중에 들고 있던 조각이 먼저 풀려 두 번 답함", c.chats == ["그런데", B_TEXT], c.chats)
    c = Conn("off-timing", asr)
    await say(c, "오늘 날씨 알려 줘")
    await SEND.send_tts_message(c, "sentence_start", "음")
    await SEND.send_tts_message(c, "stop")
    check("꺼짐: 박자 기록 없음", not any(m.startswith("박자") for m in LOGS) and not hasattr(c, "_sc_rhythm"))

    # ===== 2. 켜짐: 완결된 짧은 말은 기다리지 않음 =====
    asr = make_asr(True)
    check("켜짐: barge.rhythm_enabled true 로 켜짐(끼어들기 enabled 와 따로)", asr.rhythm is True and asr.barge_on is False)
    on_wait = {}
    for text in DONE:
        c = Conn("on-" + text, asr)
        t = time.monotonic()
        await say(c, text)
        on_wait[text] = (c.chat_at[0] - t) if c.chat_at else None
        await settle()
        check(f"켜짐: '{text}' 바로 문지기·Hermes Agent로(한 번)", c.chats == [text] and on_wait[text] < 0.2, f"{c.chats} {on_wait[text]}")
    print("  기다린 시간(초) 꺼짐 → 켜짐: " + ", ".join(
        f"'{t}' {off_wait[t]:.2f}→{on_wait[t]:.2f}" for t in DONE[:3] if off_wait.get(t) is not None))
    for text in WAIT:
        c = Conn("wait-" + text, asr)
        await say(c, text)
        before = list(c.chats)
        await settle()
        check(f"켜짐: '{text}'는 원래대로 들고 기다렸다 답함", before == [] and c.chats == [text], f"{before} {c.chats}")
    check("짧은 완결: 끝 글자가 끝맺음과 겹치는 이름씨('영어'·'노래'·'올해' 등)는 끝난 말로 보지 않음",
          not any(hold.complete_short(w) for w in NOUNS), [w for w in NOUNS if hold.complete_short(w)])
    check("짧은 완결: 분명한 물음·부탁('할까'·'갈래'·'뭐해'·'해줘' 등)은 끝난 말",
          all(hold.complete_short(w) for w in CLEAR_Q), [w for w in CLEAR_Q if not hold.complete_short(w)])
    for mode in ("auto", "manual"):
        c = Conn("mode-" + mode, asr, mode=mode)
        if mode == "manual":
            FakeRecognizer.texts = ["몇 시야."]
            await asr.handle_voice_stop(c, [b"".join(loud() for _ in range(20))])
            check("켜짐·폰 manual: 기존대로 바로 답함", c.chats == ["몇 시야."], c.chats)
        else:
            await say(c, "몇 시야.")
            check("켜짐·auto: realtime 이 아니면 기존대로 들고 기다림", c.chats == [], c.chats)
            await settle(1.8)
            check("켜짐·auto: 기존대로 기다렸다 답함", c.chats == ["몇 시야."], c.chats)

    # ===== 3. 타이머 경합 =====
    c = await race(asr, "on-race")
    check("개선 후: 받아쓰는 동안 풀지 않고 이어 붙여 한 번만 답함", c.chats == ["그런데 " + B_TEXT], c.chats)
    owner_voice(asr, True)
    t = time.monotonic()
    c = Conn("on-maxwait", asr)
    await say(c, "그런데")
    task = asyncio.ensure_future(say(c, B_TEXT, delay=4.0, gap=0.03))   # 받아쓰기가 max_wait_s 보다 오래(hold_limit 안)
    await asyncio.sleep(HOLD["max_wait_s"] + 0.3)
    check("max_wait: 다음 말을 아직 받아쓰는 중이면 들고 있던 조각을 따로 먼저 답하지 않음", c.chats == [], c.chats)
    await task
    check("max_wait: 그 받아쓰기가 끝나면 이어 붙여 한 번만 답함", c.chats == ["그런데 " + B_TEXT], c.chats)
    grace, rhythm.ASR_GRACE_S = rhythm.ASR_GRACE_S, 0.5   # 끝없이 기다리지 않는지 보려고 더 기다릴 몫만 줄임
    cap = rhythm.hold_limit(HOLD["max_wait_s"])
    t = time.monotonic()
    c = Conn("on-maxwait-cap", asr)
    await say(c, "그런데")
    task = asyncio.ensure_future(say(c, B_TEXT, delay=cap + 1.0, gap=0.03))   # 받아쓰기가 hold_limit 보다 오래
    await asyncio.sleep(cap + 0.3)
    check("끝없이 기다리지 않음: 받아쓰기가 hold_limit 를 넘기면 들고 있던 조각을 그 판정으로 따로 품",
          c.chats == ["그런데"] and c.chat_at[0] - t <= cap + 0.2, f"{c.chats} {[a - t for a in c.chat_at]}")
    await task
    rhythm.ASR_GRACE_S = grace
    check("hold_limit 뒤 다음 말은 따로 한 번(유실·중복 없음)", c.chats == ["그런데", B_TEXT], c.chats)
    owner_voice(asr, False)
    c = Conn("on-noise", asr)
    await say(c, "그런데")
    await say(c, "嗯。")   # 잡음으로 버려지는 받아쓰기
    await settle()
    check("다음 소리가 잡음이면 들고 있던 조각을 한 번만 답함", c.chats == ["그런데"], c.chats)
    c = Conn("on-error", asr)
    await say(c, "그런데")
    FakeRecognizer.fail = True
    await say(c, "아무 말")
    await settle()
    check("에러: 다음 말 받아쓰기가 실패해도 들고 있던 조각은 한 번 답하고 받아쓰기 중 표시가 풀림",
          c.chats == ["그런데"] and c._sc_rhythm["busy"] == 0, f"{c.chats} {getattr(c, '_sc_rhythm', {}).get('busy')}")

    # ===== 4. 멈춤·연결 종료·취소·연결 격리 =====
    asr_b = make_asr(True, barge_on=True)   # 끼어들기도 함께 켬
    c = Conn("on-stop", asr_b)
    await say(c, "그런데")
    c.client_is_speaking = True   # 다른 답이 나오는 중 '그만'
    await say(c, "그만")
    await settle()
    check("멈춤 뒤 묵은 조각을 답하지 않음", c.chats == [] and hold.held("on-stop") is None, c.chats)
    c = Conn("on-stop-ctl", asr_b)   # 대조: 멈춤 없이 들고 있던 조각은 그대로 답함
    await say(c, "그런데")
    await settle()
    check("대조: 멈춤이 없으면 들고 있던 조각을 답함(끼어들기 켜짐)", c.chats == ["그런데"], c.chats)
    c = Conn("on-close", asr)
    await say(c, "그런데")
    body._conns.pop("on-close", None)   # 연결 종료(약한 참조가 사라짐)
    await settle()
    check("연결 종료: 들고 있던 조각을 답하지 않고 치움", c.chats == [] and hold.held("on-close") is None, c.chats)
    body.register(c)
    c = Conn("on-cancel", asr)
    await say(c, "그런데")
    tasks = [t for t in asyncio.all_tasks() if t is not asyncio.current_task() and "_release_later" in repr(t.get_coro())]
    for t in tasks:
        t.cancel()
    await asyncio.sleep(0.05)
    check("취소: 풀기 타이머가 취소되면 들고 있던 조각을 치움", tasks and hold.held("on-cancel") is None, len(tasks))
    c = Conn("on-cancel-new", asr)
    await say(c, "그런데")
    first = [t for t in asyncio.all_tasks() if not t.done() and "_release_later" in repr(t.get_coro())]
    await say(c, "내가")   # '그런데 내가'로 이어 붙어 새 조각을 들고 새 타이머가 돈다
    newer = hold.held("on-cancel-new")
    for t in first:
        t.cancel()
    await asyncio.sleep(0.05)
    check("취소: 앞 타이머가 취소돼도 새로 들고 있는 조각은 지우지 않음",
          first and newer is not None and hold.held("on-cancel-new") is newer, f"{len(first)} {newer}")
    await settle()
    check("취소: 새 조각은 제 타이머로 한 번 답함", c.chats == ["그런데 내가"], c.chats)
    body._install_listen_off()   # 서버처럼 얼굴 터치 듣기 끄기(body.configure 가 까는 것)
    from core.handle.textHandler.listenMessageHandler import ListenTextMessageHandler
    c = Conn("on-touch", asr)
    await say(c, "그런데")
    await ListenTextMessageHandler().handle(c, {"type": "listen", "state": "stop"})   # 얼굴 터치: 듣기 끔
    await ListenTextMessageHandler().handle(c, {"type": "listen", "state": "start", "mode": "realtime"})   # 곧바로 다시 켬
    await settle()
    check("멈춤 터치: 곧바로 다시 켜도 들고 있던 묵은 조각에 답하지 않음",
          c.chats == [] and hold.held("on-touch") is None and not c.sc_listen_off, c.chats)
    await say(c, "몇 시야.")
    check("멈춤 터치: 다시 켠 뒤 새 말은 묵은 조각 없이 그 말로만 답함", c.chats == ["몇 시야."], c.chats)
    x, y = Conn("iso-x", asr), Conn("iso-y", asr)
    await say(x, "그런데")
    y.client_have_voice, y._sc_rhythm = True, {**rhythm.state(y), "busy": 1}   # 다른 연결은 말하는 중·받아쓰는 중
    await settle()
    check("연결 격리: 다른 연결이 말하는 중이어도 이 연결의 조각은 제때 품", x.chats == ["그런데"] and y.chats == [], f"{x.chats} {y.chats}")
    y._sc_rhythm["busy"] = 0

    # ===== 5. 권한: 서로 다른 사람 조각을 합쳐 권한이 오르지 않음 =====
    speaker._state["unsure"] = "확인 안 됨"
    asr.labeler.enabled, asr.labeler.names = True, ["소유자"]
    verdicts = []
    asr.labeler.label = lambda samples, sr: verdicts.pop(0)

    async def joined(sid, first, second, a, b, prev_tag="소유자"):
        k = Conn(sid, asr)
        speaker._tags[sid] = [prev_tag]
        verdicts[:] = [a, b]
        await say(k, first)
        await say(k, second)
        out = speaker.tag_dialogue(sid, [{"role": "user", "content": "앞 말"}, {"role": "user", "content": k.chats[-1] if k.chats else ""}])
        return k, out[-1]["content"]

    k, tag = await joined("perm-same", "그런데", "불 꺼 줘", ("소유자", 0.8), ("소유자", 0.9))
    check("같은 사람 조각은 이어 붙여 그 사람 이름표", k.chats == ["그런데 불 꺼 줘"] and tag.startswith("[소유자]"), f"{k.chats} {tag}")
    k, tag = await joined("perm-mix", "그런데", "불 꺼 줘", ("다른 사람", 0.2), ("소유자", 0.9))
    check("다른 사람 조각 + 소유자 조각: 소유자 이름표가 되지 않음", tag.startswith("[확인 안 됨]"), tag)
    k, tag = await joined("perm-short", "창문을", "열어", ("다른 사람", 0.2), ("확인 안 됨", None))
    check("다른 사람 조각 + 판정 못 한 짧은 말: 직전 소유자 이름표를 이어받지 않음", tag.startswith("[다른 사람]"), f"{k.chats} {tag}")
    k, tag = await joined("perm-unsure", "그런데", "불 꺼 줘", ("확인 안 됨", None), ("소유자", 0.9))
    check("판정 못 한 조각 + 소유자 조각: 소유자 이름표가 되지 않음",
          k.chats == ["그런데 불 꺼 줘"] and tag.startswith("[확인 안 됨]"), f"{k.chats} {tag}")
    k, tag = await joined("perm-unsure2", "창문을", "열어", ("소유자", 0.9), ("확인 안 됨", None))
    check("소유자 조각 + 판정 못 한 조각: 소유자 이름표가 되지 않음(직전 소유자도 이어받지 않음)",
          k.chats == ["창문을 열어"] and tag.startswith("[확인 안 됨]"), f"{k.chats} {tag}")
    k = Conn("perm-release", asr)
    speaker._tags["perm-release"] = ["소유자"]
    verdicts[:] = [("다른 사람", 0.2), ("소유자", 0.9)]
    await say(k, "그런데")
    await say(k, "嗯。")   # 잡음(소유자 판정)이 버려진 뒤 풀림
    await settle()
    tag = speaker.tag_dialogue("perm-release", [{"role": "user", "content": "앞 말"}, {"role": "user", "content": "그런데"}])[-1]["content"]
    check("풀린 조각은 그 조각의 판정으로(사이에 버려진 소리의 이름표가 붙지 않음)", k.chats == ["그런데"] and tag.startswith("[다른 사람]"), tag)
    asr.labeler.enabled = False

    # ===== 6. 시간 계측(한 턴 한 줄, 숫자만) =====
    LOGS.clear()
    c = Conn("timing-secret-id", asr)
    await say(c, "오늘 날씨 알려 줘", delay=0.2)
    await asyncio.sleep(0.1)
    await SEND.send_tts_message(c, "sentence_start", "음 잠깐만요")   # 맞장구
    await asyncio.sleep(0.1)
    await SEND.send_tts_message(c, "sentence_start", "오늘은 맑아요")   # 본론
    await SEND.send_tts_message(c, "sentence_start", "기온은 20도예요")
    await SEND.send_tts_message(c, "stop")
    lines = [m for m in LOGS if m.startswith("박자")]
    last = c._sc_rhythm.get("last") or {}
    print("  " + (lines[0] if lines else "-"))
    check("계측: 한 턴에 한 줄", len(lines) == 1, lines)
    check("계측: 말끝→인식 ≥ 받아쓰기 시간, 첫 소리 ≤ 본문 끝 범위",
          last.get("asr", 0) >= 0.2 and 0 <= last.get("first", -1) <= (last.get("body_hi") or -1), last)
    check("계측: 문장·연결 ID 없음(숫자만)", lines and not any(s in lines[0] for s in ("날씨", "맑아", "잠깐", "기온", "timing", "secret")), lines)
    check("계측: 원본 알림은 그대로 보냄", c.tts_sent == ["sentence_start", "sentence_start", "sentence_start", "stop"], c.tts_sent)
    LOGS.clear()
    c = Conn("timing-abort", asr)
    await say(c, "오늘 날씨 알려 줘")
    await SEND.send_tts_message(c, "stop")   # 첫 소리 전에 멈춤
    check("계측: 첫 소리 없이 멈춘 턴은 기록하지 않음", not any(m.startswith("박자") for m in LOGS))

    # ===== 7. 듣기 연결의 기록: 이유·글자 수만, 받아쓴 글은 없음 =====
    # 원본 handle_voice_stop 은 받아쓴 글을 스스로 기록하므로(서버 기록은 바꾸지 않는다) 그 아래 speech_to_text 를 바로 부른다
    asr.prefix = prefix_fix.PrefixFixer({"to": "스택찬", "wrong": ["스택짠"]})
    mark, seen = "보랏빛", {}
    LOGS.clear()

    async def hear(sid, text, mode="realtime", **attrs):
        k = next((x for x in CONNS if x.session_id == sid), None) or Conn(sid, asr, mode=mode)
        for name, value in attrs.items():
            setattr(k, name, value)
        n, FakeRecognizer.texts = len(LOGS), [text]
        got = (await asr.speech_to_text_wrapper([b"".join(loud() for _ in range(20))], sid))[0]
        return k, got, " / ".join(LOGS[n:])

    for name, args, attrs, want, reason in (
            ("잡음", ("log-noise", "Zorblax"), {}, "", "잡음으로 버림"),
            ("듣기 꺼짐", ("log-off", f"{mark} 알려 줘"), {"sc_listen_off": True}, "", "듣기 꺼짐"),
            ("다른 사람을 부른 말", ("log-other", f"엄마 {mark} 알려 줘"), {}, "", "다른 사람을 부른 말"),
            ("말하는 중 들린 소리", ("log-speaking", f"{mark} 알려 줘"), {"client_is_speaking": True}, "", "말하는 중 들린 소리"),
            ("부르는 말 보정", ("log-prefix", f"스택짠 {mark} 알려 줘"), {}, f"스택찬 {mark} 알려 줘", "부르는 말 보정"),
            ("이어 듣기", ("log-hold", f"{mark}은"), {}, "", "이어 듣기"),
            ("이어 붙임", ("log-hold", f"{mark} 알려 줘"), {}, f"{mark}은 {mark} 알려 줘", "이어 붙임")):
        _, got, line = await hear(*args, **attrs)
        check(f"기록: {name} 처리는 그대로, 이유가 남음", got == want and reason in line, f"{got} | {line}")
    Conn("log-manual", asr, mode="manual")
    hold._held["log-manual"] = (f"{mark}은", time.time())
    _, got, line = await hear("log-manual", f"{mark} 알려 줘")
    check("기록: 누르고 말하기 이어 붙임 처리는 그대로, 이유가 남음", got == f"{mark}은 {mark} 알려 줘" and "이어 붙임(누르고 말하기)" in line, f"{got} | {line}")

    recv = sys.modules["core.handle.receiveAudioHandle"]
    real_start = recv.startToChat

    async def broken(conn, text, **_):
        raise RuntimeError(text)

    async def released(sid, text, **attrs):
        k, got, _ = await hear(sid, text)
        for name, value in attrs.items():
            setattr(k, name, value)
        n = len(LOGS)
        await settle()
        return k, got, " / ".join(LOGS[n:])

    k, got, line = await released("log-release", f"{mark}은")
    check("기록: 이어 듣기 풀림은 그대로 답하고 이유가 남음", got == "" and k.chats == [f"{mark}은"] and "이어 듣기 풀림" in line, f"{k.chats} | {line}")
    k, got, line = await released("log-release-off", f"{mark}은", sc_listen_off=True)
    check("기록: 듣기 꺼짐이면 들고 있던 말을 버리고 이유가 남음", k.chats == [] and "듣기 꺼짐" in line, f"{k.chats} | {line}")
    k, got, line = await released("log-release-other", f"엄마 {mark}은")
    check("기록: 들고 있던 다른 사람을 부른 말은 넘어가고 이유가 남음", k.chats == [] and "다른 사람을 부른 말" in line, f"{k.chats} | {line}")
    recv.startToChat = broken
    try:
        k, got, line = await released("log-release-error", f"{mark}은")
    finally:
        recv.startToChat = real_start
    check("기록: 풀기 실패는 예외 종류만 남음", k.chats == [] and "이어 듣기 풀기 실패: RuntimeError" in line, line)
    leaked = [m for m in LOGS if any(s in m for s in (mark, "Zorblax", "스택짠", "알려 줘"))]
    check("기록: 위 모든 경우에 받아쓴 글이 남지 않음", LOGS and not leaked, leaked)


try:
    asyncio.run(main())
finally:
    shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} 통과")
sys.exit(0 if RESULTS and all(RESULTS) else 1)
