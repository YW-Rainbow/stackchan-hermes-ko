"""대화 박자: StackChan(realtime 듣기)에서 말이 끝나고 답이 나오기까지 불필요하게 기다리지 않게 하고, 그 시간을 잰다.

- 기본 꺼짐. 설정 data/.config.yaml 의 ASR.SherpaASR.barge.rhythm_enabled 하나로 켜고 끈다(barge.enabled 와 따로).
  켜져도 듣기 방식이 realtime 인 연결에만 쓴다. 폰 manual·기존 auto 는 그대로다.
- 이어 듣기(custom/stackchan/hold.py)에 들고 있는 조각은 다음 말이 시작됐거나(VAD 말소리) 받아쓰는 중이면 풀지 않는다.
  예전에는 '최근 1초 VAD'만 봐서, 다음 말을 받아쓰는 동안 조각이 먼저 풀려 같은 말에 두 번 답할 수 있었다.
  max_wait_s 가 됐을 때 다음 말을 받아쓰는 중이면 ASR_GRACE_S 까지만 더 기다려 그 말에 이어 붙인다.
- 이어 붙인 조각의 이름표는 조각들의 판정을 합쳐 정한다(서로 다른 사람 조각·판정 못 한 조각을 합쳐 권한이 오르지 않게, join_label).
- 이 모듈의 함수는 custom/asr/sherpa_ko.py 가 부른다. 이어 듣기 칸(hold)이 없으면 시간 계측만 남는다.
- 얼굴 터치로 듣기를 끄면 들고 있던 조각을 버린다(listen_stopped).
- 시간 계측: 한 턴에 한 줄, 숫자만(문장·연결 ID·프레임별 기록 없음). 첫 소리는 원본 sendAudioMessage 가 그 문장 소리
  바로 앞에 보내는 '문장 시작(sentence_start)' 알림으로 잰다(원본 패킷 송신 함수는 건드리지 않는다).
"""
import time

_on = [False]
_log = [None]
_VOICE_RECENT = 0.3   # VAD 가 말소리를 막 판정하기 시작한 때(창 5개 중 3개 전)의 틈을 메우는 여유


# max_wait_s 가 됐을 때 다음 말을 받아쓰는 중이면 이만큼 더 기다려 그 말에 이어 붙인다(따로 먼저 답하지 않게).
# 받아쓰기가 이보다 오래 걸리면 들고 있던 조각을 그 조각의 판정으로 따로 답한다(끝없이 기다리지 않는다).
ASR_GRACE_S = 6.0


def configure(on, log=None):
    _on[0] = bool(on)
    _log[0] = log
    if _on[0]:
        _install_cue()
        _install_listen_off()
    return _on[0]


def hold_limit(max_wait_s):
    """대화 박자에서 들고 있는 조각에 이어 붙일 수 있는 최대 나이(초)."""
    return max_wait_s + ASR_GRACE_S


def _install_listen_off():
    try:
        from core.stackchan import body
    except ImportError:
        return
    if listen_stopped not in body.listen_off_hooks:
        body.listen_off_hooks.append(listen_stopped)


def listen_stopped(conn):
    """얼굴 터치로 듣기를 끄면(body 의 sc_listen_off 경로) 들고 있던 조각을 버린다. 곧바로 다시 켜도 묵은 말에 답하지 않게."""
    if not active(conn):
        return
    from core.stackchan import hold
    sid = getattr(conn, "session_id", None)
    if hold._held.pop(sid, None) is not None:
        _say("듣기 꺼짐이라 들고 있던 조각 버림")
    state(conn)["held"] = None


def enabled():
    return _on[0]


def active(conn):
    """이 연결에서 박자 개선을 쓸지."""
    return _on[0] and conn is not None and getattr(conn, "client_listen_mode", "") == "realtime"


def _say(text):
    if _log[0]:
        _log[0](text)


def state(conn):
    st = getattr(conn, "_sc_rhythm", None)
    if st is None:
        st = {"voice_at": 0.0, "busy": 0, "turn": None, "held": None, "last": None}
        conn._sc_rhythm = st
    return st


def heard(conn, have_voice):
    """VAD 를 거친 프레임마다(ASR.receive_audio). 기록은 남기지 않고 마지막 말소리 시각만 적는다."""
    if have_voice and active(conn):
        state(conn)["voice_at"] = time.monotonic()


def busy(conn, delta):
    st = state(conn)
    st["busy"] = max(0, st["busy"] + delta)


def speaking_again(conn):
    """다음 말이 이어지는 중인가: VAD 가 말소리로 보고 있거나(말 끝 전), 그 말을 받아쓰는 중."""
    st = state(conn)
    return bool(getattr(conn, "client_have_voice", False) or st["busy"]
                or time.monotonic() - st["voice_at"] < _VOICE_RECENT)


def join_label(prev, cur, unsure, names=()):
    """이어 붙인 말의 (이름표, 판정함, 끼어든 말). prev·cur 는 (이름표, 판정함, 끼어든 말) 또는 None.
    names 는 등록한 사람 이름표(권한이 있는 쪽).

    - 둘 다 판정했고 같으면 그 이름표, 다르면 '확인 안 됨'(다른 사람 조각 + 소유자 조각이 소유자가 되지 않게).
    - 하나만 판정했으면: 판정한 쪽이 등록한 사람이면 '확인 안 됨'(판정 못 한 조각 + 소유자 조각이 소유자가 되지 않게),
      아니면 판정한 쪽(판정 못 한 짧은 말이 직전 소유자 이름표를 이어받지 않게). 결과는 '판정함'이라 이어받지 않는다.
    - 둘 다 판정 못 했으면 뒤 조각 그대로(기존과 같다).
    """
    if not cur or not cur[0]:
        return prev
    if not prev or not prev[0]:
        return cur
    barged = bool(prev[2] or cur[2])
    if prev[1] and cur[1]:
        return (cur[0] if prev[0] == cur[0] else unsure), True, barged
    if prev[1] or cur[1]:
        judged = (prev if prev[1] else cur)[0]
        return (unsure if judged in names else judged), True, barged
    return cur[0], False, barged


# ---- 시간 계측 ----
def turn_start(conn):
    """말 끝(VAD)으로 받아쓰기를 시작할 때. 마지막 말소리 시각을 이 턴의 '말끝'으로 잡는다."""
    st = state(conn)
    now = time.monotonic()
    st["turn"] = {"vad": st["voice_at"] or now, "asr": None, "chat": None, "first": None, "second": None}


def mark(conn, key):
    """'asr'(받아쓰기 끝), 'chat'(문지기·Hermes Agent로 넘김) 시각."""
    t = state(conn).get("turn")
    if t is not None and t.get(key) is None:
        t[key] = time.monotonic()


def _cue(conn, state_name, text):
    st = getattr(conn, "_sc_rhythm", None)
    t = st and st.get("turn")
    if not t or t.get("chat") is None:
        return
    now = time.monotonic()
    if state_name == "sentence_start" and text:
        if t["first"] is None:
            t["first"] = now
        elif t["second"] is None:
            t["second"] = now
            _report(st, t)
    elif state_name == "stop":
        if t["first"] is not None:
            _report(st, t)
        else:
            st["turn"] = None   # 첫 소리 전에 멈춘 턴은 남기지 않는다


def _report(st, t):
    st["turn"] = None
    vad = t["vad"]
    asr = (t["asr"] or t["chat"]) - vad
    hi = t["second"]
    last = {"asr": asr, "wait": t["chat"] - (t["asr"] or t["chat"]), "first": t["first"] - vad,
            "body_lo": t["first"] - vad, "body_hi": (hi - vad) if hi else None}
    st["last"] = last
    body = f"{last['body_lo']:.2f}~{last['body_hi']:.2f}" if hi else f"{last['body_lo']:.2f}~(문장 하나)"
    _say(f"박자(초, 마지막 말소리 기준): 인식 {last['asr']:.2f}, 인식→두뇌로 {last['wait']:.2f}, "
         f"첫 소리 {last['first']:.2f}, 본론 시작 {body}")


def _install_cue():
    """원본 send_tts_message 앞에서 시각만 적는다(문장 시작·끝 알림). 보내는 내용과 순서는 그대로다."""
    try:
        from core.handle import sendAudioHandle as mod
    except ImportError as e:
        _say(f"박자 계측 꺼짐: 소리 보내기 모듈을 찾지 못함({e})")
        return False
    if getattr(mod, "_sc_rhythm_cue", False):
        return True
    original = mod.send_tts_message

    async def wrapped(conn, state, text=None):
        if _on[0]:
            try:
                _cue(conn, state, text)
            except Exception as e:   # 계측이 실패해도 소리는 보낸다
                _say(f"박자 계측 건너뜀: {type(e).__name__}")
        return await original(conn, state, text)

    mod.send_tts_message = wrapped
    mod._sc_rhythm_cue = True
    return True
