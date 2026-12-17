"""typecast.py(타입캐스트 말하기)를 서버 없이 시험한다. 실제 타입캐스트·Azure는 부르지 않는다.
HTTP는 가짜 세션(호출을 기록만 하고 정해 둔 응답을 돌려줌)으로, 대신 말하기(fallback)는 가짜 공급자로 바꾼다.
사용: uv run -q --no-project --with requests python tools/test_typecast.py
"""
import asyncio, io, os, struct, sys, tempfile, types, wave

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = tempfile.mkdtemp(prefix="stackchan-typecast-test-")
UA = "typecast-integration/1 (source=api-docs; generated_by=claude-code)"
os.environ["TYPECAST_API_KEY"] = "test-key"
os.environ["OTHER_TC_KEY"] = "other-key"

WARN = []


class _Log:
    def bind(self, **kw): return self
    def info(self, m): pass
    def warning(self, m): WARN.append(m)
    def error(self, m): WARN.append(m)


class _Base:  # 서버 base.py에서 이 시험에 필요한 부분만
    def __init__(self, config, delete_audio_file):
        self.conn = None
        self.audio_file_type = "wav"
        self.output_file = config.get("output_dir", OUT)
        self.tts_timeout = float(config.get("tts_timeout", 15))


def _mod(name, **attrs):
    m = types.ModuleType(name); m.__dict__.update(attrs); sys.modules[name] = m; return m


class FakeFallback:  # 대신 말하기(예: azure). 받은 글을 기록하고 정해 둔 소리를 돌려준다
    made = []

    def __init__(self, cfg, d):
        self.cfg, self.calls, self.conn = cfg, [], None
        self.audio_file_type = "wav"
        FakeFallback.made.append(self)

    async def text_to_speak(self, text, output_file):
        self.calls.append((text, output_file))
        data = b"FALLBACK:" + text.encode()
        if output_file:
            with open(output_file, "wb") as f:
                f.write(data)
            return None
        return data


_mod("config"); _mod("config.logger", setup_logging=lambda: _Log())
_mod("core"); _mod("core.providers"); _mod("core.providers.tts"); _mod("core.utils")
_mod("core.providers.tts.base", TTSProviderBase=_Base)
_mod("core.utils.tts", create_instance=lambda t, cfg, d: {"fake_fallback": FakeFallback}[t](cfg, d))
sys.path.insert(0, os.path.join(ROOT, "custom", "tts"))
import typecast  # noqa: E402


def make_wav(rate, frames=100, value=1000):
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes(struct.pack("<h", value) * frames)
    return buf.getvalue()


class Resp:
    def __init__(self, status=200, content=b""):
        self.status_code, self.content = status, content
        self.text = content.decode("utf-8", "replace") if status != 200 else ""


class FakeSession:
    def __init__(self, resp=None, exc=None):
        self.resp, self.exc, self.calls = resp, exc, []

    def post(self, url, **kw):
        self.calls.append((url, kw))
        if self.exc:
            raise self.exc
        return self.resp


class Msg:  # 서버 core/utils/dialogue.py의 Message(role·content 속성)
    def __init__(self, role, content):
        self.role, self.content = role, content


def conn_with(*msgs):
    return types.SimpleNamespace(dialogue=types.SimpleNamespace(dialogue=[Msg(r, c) for r, c in msgs]))


def provider(session, **cfg):
    typecast._session = session
    base = {"voice_id": "tc_test", "output_dir": OUT}
    base.update(cfg)
    return typecast.TTSProvider(base, False)


def speak(tts, text, output_file=None):
    return asyncio.run(tts.text_to_speak(text, output_file))


def body(session, i=-1):
    return session.calls[i][1]["json"]


def wav_info(data):
    w = wave.open(io.BytesIO(data)); n = w.getnframes()
    return w.getframerate(), n, w.readframes(n)


TESTS = []


def test(fn):
    TESTS.append(fn); return fn


@test
def 주소_머리글():
    s = FakeSession(Resp(200, make_wav(32000)))
    speak(provider(s), "안녕하세요.")
    url, kw = s.calls[0]
    assert url == "https://api.typecast.ai/v1/text-to-speech", url
    assert kw["headers"]["X-API-KEY"] == "test-key"
    assert UA in kw["headers"]["User-Agent"], kw["headers"]["User-Agent"]
    s = FakeSession(Resp(200, make_wav(32000)))
    speak(provider(s, key_env="OTHER_TC_KEY"), "안녕하세요.")
    assert s.calls[0][1]["headers"]["X-API-KEY"] == "other-key"


@test
def 본문_기본값():
    s = FakeSession(Resp(200, make_wav(32000)))
    speak(provider(s), "안녕하세요.")
    b = body(s)
    assert b["voice_id"] == "tc_test" and b["text"] == "안녕하세요."
    assert b["model"] == "ssfm-v31" and b["language"] == "kor"
    assert b["output"] == {"audio_format": "wav"}, b["output"]
    assert "prompt" not in b, b


@test
def 본문_빠르기_높낮이():
    s = FakeSession(Resp(200, make_wav(32000)))
    speak(provider(s, model="ssfm-v30", audio_tempo=1.1, audio_pitch=-2), "네.")
    b = body(s)
    assert b["model"] == "ssfm-v30"
    assert b["output"] == {"audio_format": "wav", "audio_tempo": 1.1, "audio_pitch": -2}, b["output"]


@test
def smart_앞사람말_이름표뗌():
    s = FakeSession(Resp(200, make_wav(32000)))
    tts = provider(s, emotion="smart")
    tts.conn = conn_with(("system", "규칙"), ("user", "[소유자] 처음 말"), ("assistant", "네."),
                         ("user", "[소유자] 오늘 기분이 너무 좋아!"), ("assistant", ""))
    speak(tts, "정말요? 다행이에요!")
    assert body(s)["prompt"] == {"emotion_type": "smart", "previous_text": "오늘 기분이 너무 좋아!"}, body(s)["prompt"]


@test
def smart_이름표없는말_그대로():
    s = FakeSession(Resp(200, make_wav(32000)))
    tts = provider(s, emotion="smart")
    tts.conn = conn_with(("user", "배고파"))
    speak(tts, "뭐 드실래요?")
    assert body(s)["prompt"]["previous_text"] == "배고파"


@test
def smart_conn없거나_user말없음():
    s = FakeSession(Resp(200, make_wav(32000)))
    tts = provider(s, emotion="smart")
    speak(tts, "음.")  # 미리 만드는 맞장구: conn 없음
    assert body(s)["prompt"] == {"emotion_type": "smart"}, body(s)["prompt"]
    tts.conn = conn_with(("system", "규칙"), ("assistant", "안녕하세요"))
    speak(tts, "음.")
    assert body(s)["prompt"] == {"emotion_type": "smart"}, body(s)["prompt"]
    tts.conn = conn_with(("user", "[소유자] "))
    speak(tts, "음.")
    assert body(s)["prompt"] == {"emotion_type": "smart"}, body(s)["prompt"]


@test
def preset_감정():
    s = FakeSession(Resp(200, make_wav(32000)))
    speak(provider(s, emotion="happy", emotion_intensity=1.5), "좋아요!")
    assert body(s)["prompt"] == {"emotion_type": "preset", "emotion_preset": "happy", "emotion_intensity": 1.5}
    speak(provider(s, emotion="sad"), "아쉬워요.")
    assert body(s)["prompt"] == {"emotion_type": "preset", "emotion_preset": "sad"}, body(s)["prompt"]
    speak(provider(s, emotion=""), "그냥요.")
    assert "prompt" not in body(s)


@test
def 기호만_조각은_호출없이_무음():
    s = FakeSession(Resp(200, make_wav(32000)))
    tts = provider(s, pause_ms=100)
    data = speak(tts, "😊…!")
    assert s.calls == [], s.calls
    rate, n, pcm = wav_info(data)
    assert n > 0 and pcm == b"\0" * len(pcm)
    speak(tts, "좋아요 😊")
    assert body(s)["text"] == "좋아요", body(s)["text"]


@test
def 표본화율_유지_쉼붙임():
    for rate in (32000, 24000):
        s = FakeSession(Resp(200, make_wav(rate, frames=100)))
        data = speak(provider(s, pause_ms=250), "안녕하세요.")
        got_rate, n, pcm = wav_info(data)
        assert got_rate == rate, (rate, got_rate)
        assert n == 100 + rate * 250 // 1000, (rate, n)
        assert pcm[:200] == struct.pack("<h", 1000) * 100
        assert pcm[200:] == b"\0" * (len(pcm) - 200)


@test
def 파일로_저장():
    s = FakeSession(Resp(200, make_wav(24000)))
    p = os.path.join(OUT, "sub", "a.wav")
    assert speak(provider(s), "파일이요.", p) is None
    assert wav_info(open(p, "rb").read())[0] == 24000


@test
def 실패시_대신말하기_경고한번():
    FB = {"type": "fake_fallback", "voice": "ko-KR-SunHiNeural"}
    cases = [(Resp(402, b"no credit"), None), (Resp(429, b"slow"), None), (Resp(500, b"oops"), None),
             (Resp(503, b"busy"), None), (None, requests.ConnectionError("down")), (None, requests.Timeout("slow"))]
    for resp, exc in cases:
        WARN.clear(); FakeFallback.made.clear()
        s = FakeSession(resp, exc)
        tts = provider(s, fallback=FB)
        assert len(FakeFallback.made) == 1 and FakeFallback.made[0].cfg == FB
        fb = FakeFallback.made[0]
        tts.conn = conn_with(("user", "안녕"))
        assert speak(tts, "첫 문장.") == "FALLBACK:첫 문장.".encode()
        assert speak(tts, "둘째 문장.") == "FALLBACK:둘째 문장.".encode()
        assert [c[0] for c in fb.calls] == ["첫 문장.", "둘째 문장."]
        assert fb.conn is tts.conn
        assert len(WARN) == 1, (resp and resp.status_code, exc, WARN)
        p = os.path.join(OUT, "fb.wav")
        assert speak(tts, "파일.", p) is None and open(p, "rb").read() == "FALLBACK:파일.".encode()
    # 오류 종류가 바뀌면 그 종류로 한 번 더 남긴다
    WARN.clear()
    s = FakeSession(Resp(402, b""))
    tts = provider(s, fallback=FB)
    speak(tts, "가."); speak(tts, "나.")
    s.resp = Resp(429, b""); speak(tts, "다."); speak(tts, "라.")
    assert len(WARN) == 2, WARN


@test
def 대신말하기_없으면_예외():
    for resp, exc in [(Resp(402, b"no credit"), None), (None, requests.ConnectionError("down"))]:
        s = FakeSession(resp, exc)
        try:
            speak(provider(s), "안녕.")
        except Exception:
            continue
        raise AssertionError("예외가 올라와야 함")


@test
def 키오류도_대신말하기():
    for code in (400, 401, 403):
        s = FakeSession(Resp(code, b"bad"))
        FakeFallback.made.clear()
        tts = provider(s, fallback={"type": "fake_fallback"})
        speak(tts, "안녕.")
        assert FakeFallback.made[0].calls, f"{code}도 대신 말해야 함"
        assert tts.used_fallback is True
    s = FakeSession(Resp(200, make_wav(24000)))
    tts = provider(s, fallback={"type": "fake_fallback"})
    speak(tts, "안녕.")
    assert tts.used_fallback is False


passed = 0
for fn in TESTS:
    try:
        fn(); passed += 1; print("OK ", fn.__name__)
    except Exception as e:
        print("BAD", fn.__name__, type(e).__name__, e)
print(f"통과 {passed}/{len(TESTS)}")
sys.exit(0 if passed == len(TESTS) else 1)
