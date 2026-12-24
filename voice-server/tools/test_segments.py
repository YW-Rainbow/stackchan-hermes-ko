"""문장 나누기 시험: 숫자 속 기호(3.5도, 0.9.9, 1,280원, 15:30, 15：30)가 말하기 모델에 넘기기 전에 쪼개지지 않는지 본다.

실행(저장소 맨 위에서, 0.9.8 과 0.9.9 를 따로):
  REF_CORE=<xiaozhi-server 의 core 폴더> uv run -q --no-project --with pyyaml --with loguru --with requests --with numpy \
    python voice-server/tools/test_segments.py
  REF_CORE 대신 첫 인수로 core 폴더를 줘도 된다. 지정하지 않으면 저장소 맨 위 .reference/core 를 찾고, 없으면 안내하고 끝낸다.
원본 TTSProviderBase(문장 나누기 루프·_get_segment_text·남은 글 처리)와 원본 textUtils, custom/tts/cache.py 의
실제 TTSProvider 를 그대로 부른다. 소리 변환·말하기 모델·연결만 가짜로 둔다. 소리 파일을 만들지 않고 밖으로 보내지 않는다.
먼저 공식 나누기(메서드와 숫자 규칙 모두 공식 그대로)로 같은 글을 돌려 판별 한계가 재현되는지 확인하고, 이어서 고친 나누기를 확인한다.
0.9.9는 공식 메서드를 상속하고 숫자 구분 기호만 더하는지, 0.9.8만 호환 경로를 쓰는지, 공식 상위 클래스가 그대로인지도 본다.
종료 코드: 모두 통과 0, 하나라도 실패 1, 원본을 찾지 못하면 2.
"""
import asyncio
import os
import queue
import re
import shutil
import sys
import tempfile
import threading
import types

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
REF = (sys.argv[1] if len(sys.argv) > 1 else None) or os.environ.get("REF_CORE") \
    or os.path.join(ROOT, "..", ".reference", "core")
REF = os.path.abspath(REF)
if not os.path.isfile(os.path.join(REF, "providers", "tts", "base.py")):
    print("원본 core 를 찾지 못함: REF_CORE=<xiaozhi-server 0.9.8 또는 0.9.9 의 core 폴더> 로 알려 주세요.")
    sys.exit(2)
LOGS = []


class _Log:
    def bind(self, **_):
        return self

    def info(self, m, *a, **k):
        LOGS.append(("info", str(m)))

    def warning(self, m, *a, **k):
        LOGS.append(("warning", str(m)))

    def error(self, m, *a, **k):
        LOGS.append(("error", str(m)))

    debug = info


def _module(name, path=None, **attrs):
    m = types.ModuleType(name)
    m.__dict__.update(attrs)
    if path is not None:
        m.__path__ = path
    sys.modules[name] = m
    parent, _, child = name.rpartition(".")
    if parent in sys.modules:
        setattr(sys.modules[parent], child, m)
    return m


class FakeInner:
    """말하기 모델 자리. 받은 글만 적어 두고 가짜 소리 바이트를 돌려준다."""
    calls = []

    def __init__(self, cfg, delete_audio_file=True):
        self.audio_file_type = "wav"
        self.output_file = "tmp/"
        self.conn = None

    def generate_filename(self, extension=".wav"):
        return "tmp/fake" + extension

    async def text_to_speak(self, text, output_file):
        FakeInner.calls.append(text)
        return ("FAKE:" + text).encode()


async def _noop(*a, **k):
    return None


# ---- 원본 base.py 가 부르는 것 중 시험에 필요 없는 것만 가짜로. textUtils·dto·base 는 원본 ----
_module("config", path=[]); _module("config.logger", setup_logging=lambda: _Log())
_module("core", path=[])
_module("core.utils", path=[os.path.join(REF, "utils")])
for _name in ("opus_encoder_utils", "pcm_encoder_utils", "p3"):
    _module("core.utils." + _name)
_module("core.utils.tts", MarkdownCleaner=type("MarkdownCleaner", (), {}),
        convert_percentage_to_range=lambda *a, **k: 0, create_instance=lambda t, cfg, d: FakeInner(cfg, d))
_module("core.utils.output_counter", add_device_output=lambda *a, **k: None)
_module("core.utils.util", audio_bytes_to_data_stream=lambda *a, **k: None, audio_to_data_stream=lambda *a, **k: None)
_module("core.handle", path=[])
_module("core.handle.reportHandle", enqueue_tts_report=lambda *a, **k: None)
_module("core.handle.sendAudioHandle", sendAudioMessage=_noop)
_module("core.stackchan", path=[]); _module("core.stackchan.show", audio_for=lambda text: None)
_module("core.providers", path=[])
_module("core.providers.tts", path=[os.path.join(REF, "providers", "tts"), os.path.join(ROOT, "custom", "tts")])

from core.utils import textUtils  # noqa: E402  원본
from core.providers.tts import base  # noqa: E402  원본
from core.providers.tts.dto.dto import ContentType, SentenceType, TTSMessageDTO  # noqa: E402
BASE = base.TTSProviderBase
BASE_BEFORE = dict(vars(BASE))   # cache 를 불러오기 전의 공식 상위 클래스
from core.providers.tts import cache  # noqa: E402  저장소의 실제 TTSProvider

VER = "0.9.9" if "_is_numeric_separator" in open(base.__file__, encoding="utf-8").read() else "0.9.8"
TMP = tempfile.mkdtemp(prefix="seg-test-")
CFG = {"inner": {"type": "fake", "voice": "v"}, "cache_dir": os.path.join(TMP, "cache"), "prebuild": False,
       "output_dir": os.path.join(TMP, "out"), "phrases": [["네 알겠어요.", "음 생각해 볼게요."]]}
FAILS = []


class Official(cache.TTSProvider):
    """설정(끊기 기호)은 같고 문장 나누기는 메서드와 숫자 규칙 모두 공식 그대로인 비교 대상."""
    _get_segment_text = BASE._get_segment_text
    if VER == "0.9.9":   # 메서드만 되돌리면 cache 가 더한 숫자 구분 기호가 남는다
        _NUMERIC_COLONS = BASE._NUMERIC_COLONS


def make(cfg=None, original=False):
    return (Official if original else cache.TTSProvider)(dict(cfg or CFG), True)


def run(chunks, cfg=None, original=False):
    """원본 tts_text_priority_thread 로 FIRST → 글 조각들 → LAST 를 흘린다.
    돌려주는 값: [(몇 번째 글 조각을 받은 뒤 넘겼나, 넘긴 글)], LAST 처리는 len(chunks)+1 번째."""
    t = make(cfg, original)
    t.conn = types.SimpleNamespace(stop_event=threading.Event(), client_abort=False, sentence_id="s1")
    sent, step = [], [0]
    msgs = [TTSMessageDTO("s1", SentenceType.FIRST, ContentType.ACTION)]
    msgs += [TTSMessageDTO("s1", SentenceType.MIDDLE, ContentType.TEXT, c) for c in chunks]
    msgs += [TTSMessageDTO("s1", SentenceType.LAST, ContentType.ACTION)]

    class Feed:
        def get(self, timeout=None):
            if not msgs:
                t.conn.stop_event.set()
                raise queue.Empty
            step[0] += 1
            return msgs.pop(0)

    t.tts_text_queue = Feed()
    t.to_tts_stream = lambda text, opus_handler=None: sent.append((step[0] - 1, text))
    t.handle_opus = None
    LOGS.clear()
    t.tts_text_priority_thread()
    errors = [m for lvl, m in LOGS if lvl == "error"]
    if errors:
        raise RuntimeError(errors[0])
    return sent


def check(name, ok, detail=""):
    print(("통과 " if ok else "실패 ") + name + ("" if ok else f"  {detail}"))
    if not ok:
        FAILS.append(name)


def _plain(s):
    return re.sub(r"[\W_]+", "", s)


def cuts(text):
    """통째, 모든 두 조각 절단점, 글자 단위."""
    yield "통째", [text]
    for i in range(1, len(text)):
        yield f"절단{i}", [text[:i], text[i:]]
    yield "글자", list(text)


NUMBERS = [
    ("지금은 3.5도예요. 내일은 더 추워요.", "3.5"),
    ("서버는 0.9.9입니다. 다시 켤게요.", "0.9.9"),
    ("금액은 1,280원입니다. 확인해 주세요.", "1,280"),
    ("금액은 1，280원입니다.", "1，280"),
    ("시각은 15:30입니다. 늦지 마세요.", "15:30"),
    ("시각은 15：30입니다. 늦지 마세요.", "15：30"),
    ("네, 버전 0.9.9로 올렸어요.", "0.9.9"),
]

# ---- 0. 판별 경로: 0.9.9는 공식 메서드 상속, 0.9.8만 호환 경로 ----
if VER == "0.9.9":
    check(f"[{VER}] 공식 나누기 메서드를 그대로 상속", cache.TTSProvider._get_segment_text is BASE._get_segment_text
          and all(getattr(cache.TTSProvider, n).__func__ is getattr(BASE, n).__func__
                  for n in ("_is_numeric_separator", "_quote_safe_cut")))
    check(f"[{VER}] 숫자 구분 기호는 . 과 : 만 더함",
          cache.TTSProvider._NUMERIC_COLONS == BASE._NUMERIC_COLONS | {".", ":"}
          and cache.TTSProvider._NUMERIC_COMMAS is BASE._NUMERIC_COMMAS)
    check(f"[{VER}] 0.9.8 호환 코드가 없음", not hasattr(cache, "_hide_number_marks"))
else:
    check(f"[{VER}] 호환 나누기 사용", cache.TTSProvider._get_segment_text is not BASE._get_segment_text
          and hasattr(cache, "_hide_number_marks"))
    check(f"[{VER}] 0.9.9 숫자 규칙을 만들지 않음", not hasattr(cache.TTSProvider, "_NUMERIC_COLONS"))

# ---- 1. 기존 문제 재현: 원본 나누기는 숫자를 쪼갠다 ----
broken = []
for text, num in NUMBERS:
    for how, chunks in cuts(text):
        if not any(num in s for _, s in run(chunks, original=True)):
            broken.append(f"{num}/{how}")
            break
check(f"[{VER}] 원본 나누기에서 기존 문제 재현(3.5·0.9.9 쪼개짐)",
      any(b.startswith("3.5/") for b in broken) and any(b.startswith("0.9.9/") for b in broken), broken)
split = {b.split("/")[0] for b in broken}
print(f"   원본에서 쪼개진 숫자: {', '.join(sorted(split))}")
# 0.9.9 공식 규칙은 쉼표와 전각 쌍점을 이미 지키고, 0.9.8 공식에는 숫자 규칙이 없다
known = {"3.5", "0.9.9"} if VER == "0.9.9" else {"3.5", "0.9.9", "1,280", "1，280", "15：30"}
check(f"[{VER}] 공식 나누기의 한계가 이 판의 알려진 범위와 같음", split == known, split)

# ---- 2. 고친 나누기: 숫자는 통째·모든 절단점·글자 단위에서 한 조각에 남고, 손실·중복이 없다 ----
for text, num in NUMBERS:
    bad = []
    for how, chunks in cuts(text):
        sent = run(chunks)
        texts = [s for _, s in sent]
        if not any(num in s for s in texts) or _plain("".join(texts)) != _plain(text):
            bad.append(f"{how}:{texts}")
    check(f"[{VER}] 숫자 유지·손실 없음: {text}", not bad, bad[:3])

# ---- 3. 일반 문장은 원본과 똑같이 나눈다(통째·모든 절단점·글자) ----
PLAIN = ["안녕하세요. 오늘도 반가워요.", "음... 그럴게요.", "좋아요… 그럼 갈게요!", '그가 "좋아." 라고 했어요. 그래요.',
         "네, 알겠어요. 바로 할게요?", "2024년은 끝났어요. 3월에 봐요.", "정답은 3번이에요. 끝."]
for text in PLAIN:
    diff = [how for how, chunks in cuts(text) if run(chunks) != run(chunks, original=True)]
    check(f"[{VER}] 일반 문장은 원본과 같음: {text}", not diff, diff[:5])

# ---- 4. 숫자 바로 뒤의 실제 문장 끝 ----
text = "정답은 3. 다음 문제예요. 그다음도 있어요."
sent = run(list(text))
check(f"[{VER}] 숫자 뒤 문장 끝은 끊음", [s for _, s in sent][:1] == ["정답은 3"] and
      _plain("".join(s for _, s in sent)) == _plain(text), sent)
first = text.index("3.") + 3   # 마침표 다음 글자(공백)가 몇 번째 조각인가(1부터)
check(f"[{VER}] 숫자 뒤 마침표는 다음 글자에서 바로 판정", sent and sent[0][0] == first, sent[:1])
sent = run([text])
check(f"[{VER}] 숫자 뒤 문장 끝 통째도 손실 없음", _plain("".join(s for _, s in sent)) == _plain(text), sent)
sent = run(["가격은 1,280.", " 다음은 3.5도.", " 끝이에요."])
want = [(2, "가격은 1,280"), (2, "다음은 3.5도"), (3, "끝이에요")]
if VER == "0.9.8":   # 0.9.8 원본은 남은 글의 마지막 마침표까지 한 번에 묶는다(원본 규칙 그대로)
    joined = " ".join(s for _, s in sent)
    ok = bool(sent) and sent[0][0] == 2 and "1,280" in sent[0][1] and "3.5도" in joined \
        and _plain(joined) == _plain("가격은 1,280 다음은 3.5도 끝이에요")
else:
    ok = sent == want
check(f"[{VER}] 조각 끝이 숫자+구두점이면 다음 조각에서 판정", ok, sent)

# ---- 5. 최종 flush: 남은 꼬리, 끝 마침표 ----
for chunks, want in [(["온도는 3."], ["온도는 3"]), (list("버전은 0.9.9."), ["버전은 0.9.9"]),
                     (["합계 1,", "280"], ["합계 1,280"]), (["끝 마침표예요."], ["끝 마침표예요"]),
                     (["남은 꼬리"], ["남은 꼬리"])]:
    sent = run(chunks)
    check(f"[{VER}] 마지막 처리: {''.join(chunks)}", [s for _, s in sent] == want, sent)

# ---- 6. 첫 문장 조기 전송, 전체 답까지 미루지 않음 ----
text = "네, 지금은 3.5도예요. 내일은 4.5도예요. 모레는 몰라요."
sent = run(list(text))
check(f"[{VER}] 첫 문장 조기 전송(쉼표에서)", sent and sent[0] == (text.index(",") + 1, "네"), sent[:1])
check(f"[{VER}] 숫자 문장도 답 끝까지 미루지 않음",
      len(sent) >= 3 and sent[1][1] == "지금은 3.5도예요" and sent[1][0] < len(text) and sent[2][0] < len(text), sent)

# ---- 7. 설정 extra_punctuations: 기본값과 직접 지정 ----
t = make()
check(f"[{VER}] 기본 extra_punctuations(. …) 추가", "." in t.punctuations and "…" in t.first_sentence_punctuations)
cfg = dict(CFG, extra_punctuations=[".", "…", ":"])
sent = run(list("시각은 15:30이에요. 그럼요."), cfg=cfg)
check(f"[{VER}] 쌍점을 끊기 기호로 넣어도 15:30 유지", [s for _, s in sent] == ["시각은 15:30이에요", "그럼요"], sent)
sent = run(list("시각은 15:30이에요. 그럼요."), cfg=cfg, original=True)
check(f"[{VER}] 같은 설정에서 공식 나누기는 15:30을 쪼갬", not any("15:30" in s for _, s in sent), sent)
sent = run(list("목록: 사과와 배."), cfg=cfg)
check(f"[{VER}] 숫자 아닌 쌍점은 그대로 끊음", [s for _, s in sent][:1] == ["목록"], sent)

# ---- 8. 맞장구 캐시 회귀 ----
async def _cache_case():
    t = make()
    t.conn = None
    FakeInner.calls.clear()
    a = await t.text_to_speak("네 알겠어요.", None)
    b = await t.text_to_speak("네, 알겠어요!", None)   # 기호만 다른 같은 맞장구
    c = await t.text_to_speak("오늘은 3.5도예요", None)
    return a, b, c, list(FakeInner.calls)

a, b, c, calls = asyncio.run(_cache_case())
check(f"[{VER}] 맞장구는 한 번 만들고 저장본 재사용", a == b and calls == ["네 알겠어요.", "오늘은 3.5도예요"], calls)
check(f"[{VER}] 일반 문장은 모델로 바로 보냄", c == "FAKE:오늘은 3.5도예요".encode(), c)

# ---- 9. 공식 상위 클래스와 다른 공급자는 그대로 ----
check(f"[{VER}] 공식 상위 클래스의 속성이 바뀌지 않음", dict(vars(BASE)) == BASE_BEFORE)
if VER == "0.9.9":
    Other = type("Other", (BASE,), {})   # cache 를 거치지 않는 다른 공급자 자리
    check(f"[{VER}] 다른 공급자는 공식 숫자 규칙 유지",
          [Other._is_numeric_separator(x, 1) for x in ("3.5", "5:3", "1,2", "5：3")] == [False, False, True, True]
          and cache.TTSProvider._is_numeric_separator("3.5", 1))

shutil.rmtree(TMP, ignore_errors=True)
print(f"[{VER}] {'모두 통과' if not FAILS else f'실패 {len(FAILS)}건'}")
sys.exit(1 if FAILS else 0)
