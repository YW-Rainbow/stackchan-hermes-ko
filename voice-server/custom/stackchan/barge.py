"""말 겹침(끼어들기): 로봇이 말하는 중 사람이 말을 시작하면 로봇이 먼저 멈추고 그 말을 끝까지 듣는다.

- 듣기 방식이 realtime(로봇이 말하면서 듣는 펌웨어)일 때만 쓴다. 폰 manual·기존 auto·얼굴 터치로 듣기 꺼짐·공연 중에는 하지 않는다.
- 기본 꺼짐. 설정 data/.config.yaml 의 ASR.SherpaASR.barge.enabled 하나로 켜고 끈다(칸이 없어도 꺼짐).
- 멈추는 조건은 소리뿐이다(VAD가 이미 말로 본 프레임이 min_voice_ms 이어짐). 말한 사람 판정과 따로 간다.
  멈춤은 본인 확인이 아니다: 멈춘 뒤 받아 적은 말은 기존처럼 이름표·문지기를 거친다(custom/asr/sherpa_ko.py).
- 기기가 AEC 를 알려 와(conn.client_aec) 원본이 이미 소리마다 끊는 연결에서는 겹쳐 끊지 않는다.
- 같은 말에는 한 번만 멈춘다. 로봇이 말을 시작한 직후(guard_ms)의 소리, 띄엄띄엄한 단발 잡음, 서보 소리(body 의 마이크 막기),
  말하기 전부터 남아 있던 '말소리 있음' 표시는 세지 않는다.
- 멈춘 뒤 기기가 듣기 시작(listen start)을 보내면 원본은 모아 둔 소리를 비운다. 그러면 멈추게 한 말의 앞부분이 사라지므로
  멈춘 직후 keep_s 초 안의 listen start 에서는 모아 둔 소리와 VAD 상태를 되살린다(앞 10프레임 보관은 원본 그대로, 더 붙이지 않는다).
  xiaozhi-server 0.9.9 는 listen start 에서 받아쓰기 대기열(discard_queued_audio)도 비운다. 이때는 그 비우기 한 번만 건너뛰어
  기다리던 프레임을 그대로 둔다(꺼내 다시 넣지 않는다). 0.9.8은 다시 듣기를 시작할 때 대기열을 비우지 않는다.
  같은 말이 아직 보호 중이고 realtime 그대로일 때만 지킨다. 모드가 바뀌었거나 공연 중, 듣기를 껐다 켠 뒤(listen stop),
  받아쓰기 준비 전이면 원본대로 비우고, 한 번 비운 뒤에는 보호를 되살리지 않는다.
- 기록은 숫자만 남긴다(말 길이·로봇 말 시작 뒤 시각). 소리는 저장하지 않는다.

여러 사람(설정 barge.multi.enabled, 기본 꺼짐. 칸이 없거나 꺼져 있으면 위 동작과 완전히 같다):
- 로봇이 말하지 않을 때 시작해 끝까지 로봇 말과 겹치지 않은 말 가운데 [다른 사람] 판정이 window_s 초 안에 min_others 번
  이상이면 이 연결을 '여러 사람' 상태로 둔다. 로봇 말과 겹친 말의 판정은 세지 않는다. 소유자 말도 로봇 말과 겹치면
  에코 때문에 [다른 사람]으로 나올 수 있다. 마지막 [다른 사람] 말에서 window_s 초가 지나면 저절로 풀린다.
- 여러 사람 상태에서는 소리로 멈추지 않는다(multi.sound_stop 기본 false). 옆 사람끼리 나누는 말소리에 로봇이 답을 끊지 않는다.
  sound_stop 이 true 면 소리 기준을 multi.guard_ms·multi.min_voice_ms 로 높여서 쓴다.
- 다만 말소리가 이어지는 동안 모인 소리가 목소리 판정기가 판정하는 길이(speaker.min_seconds)에 이르면 판정기를 이벤트 루프 밖에서
  한 번 돌려 등록한 목소리로 나오면 그때 멈춘다(소유자 말은 빨리 멈춘다). 판정이 judge_timeout_s 보다 늦거나 실패하면 그 결과는 버린다
  (sound_stop true 면 소리 기준만 남고, false 면 받아쓰기 뒤의 '그만'류·부르는 말로만 멈춘다).
- '그만'류와 부르는 말(names.call_words 로 시작하거나 끝나는 말)은 누가 말했든 받아쓰기 뒤에 멈춘다(custom/asr/sherpa_ko.py).
"""
import asyncio
import re
import time

_DEFAULT = {"enabled": False, "min_voice_ms": 360, "gap_ms": 120, "guard_ms": 300, "keep_s": 3.0,
            "end_ms": 1500, "stop_words": ["그만", "잠깐", "멈춰", "스톱", "조용"], "stop_max_chars": 6}   # '이제그만만해'(6자)까지. '잠깐만 다른 얘기'(7자)는 답한다
_MULTI = {"enabled": False, "window_s": 180.0, "min_others": 2, "guard_ms": 1500.0, "min_voice_ms": 900.0, "judge_timeout_s": 1.0,
          "sound_stop": False}
_cfg = dict(_DEFAULT, multi=dict(_MULTI))
_log = [None]
_judge = [None, 0.0]   # (pcm 바이트 → 등록한 목소리인가, 판정에 필요한 말 길이 ms). sherpa_ko 가 판정기가 켜졌을 때만 넣는다


def configure(config, log=None):
    """ASR 설정의 barge 칸을 읽는다. 켜졌으면 True. 켜질 때만 listen start 보호를 끼운다."""
    config = config if isinstance(config, dict) else {}
    _cfg.clear()
    _cfg.update(_DEFAULT)
    for k in _DEFAULT:
        if config.get(k) is not None:
            _cfg[k] = config[k]
    _cfg["enabled"] = bool(_cfg["enabled"])
    for k in ("min_voice_ms", "gap_ms", "guard_ms", "keep_s", "end_ms", "stop_max_chars"):
        _cfg[k] = float(_cfg[k])
    _cfg["stop_words"] = [_core(w) for w in _cfg["stop_words"] if _core(w)]
    multi, given = dict(_MULTI), config.get("multi") if isinstance(config.get("multi"), dict) else {}
    for k in _MULTI:
        if given.get(k) is not None:
            multi[k] = given[k]
    multi["enabled"], multi["sound_stop"] = bool(multi["enabled"]), bool(multi["sound_stop"])
    for k in ("window_s", "guard_ms", "min_voice_ms", "judge_timeout_s"):
        multi[k] = float(multi[k])
    multi["min_others"] = max(1, int(multi["min_others"]))
    _cfg["multi"] = multi
    _judge[0], _judge[1] = None, 0.0
    _log[0] = log
    if _cfg["enabled"]:
        _cfg["enabled"] = _install_keep()
    return _cfg["enabled"]


def enabled():
    return _cfg["enabled"]


def multi_enabled():
    """설정에서 여러 사람 칸이 켜졌는지(끼어들기가 켜졌을 때만 뜻이 있다)."""
    return bool(_cfg["enabled"] and _cfg["multi"]["enabled"])


def set_judge(fn, need_ms):
    """여러 사람 상태의 소유자 빠른 멈춤에 쓸 판정기. fn(pcm 바이트) → 등록한 목소리면 True. need_ms 는 판정기가 판정하는 최소 길이."""
    _judge[0], _judge[1] = fn, float(need_ms)


def _say(text):
    if _log[0]:
        _log[0](text)


def _core(text):
    return re.sub(r"[\W_]+", "", text or "")


def _state(conn):
    st = getattr(conn, "_sc_barge", None)
    if st is None:
        st = {"speaking": False, "since": 0.0, "run": 0.0, "gap": 0.0, "fired": False, "keep_until": 0.0, "count": 0,
              "utt": False, "utt_id": 0, "overlap": False,   # 여러 사람: 지금 말(첫 말소리부터 받아쓰기 직전까지)이 로봇 말과 겹쳤나
              "others": [], "multi": False,                  # 겹치지 않은 [다른 사람] 말 시각, 여러 사람 상태
              "orun": 0.0, "opcm": [], "judged": -1, "judging": None}   # 소유자 말 빠른 판정: 말소리 길이·소리·판정한 말 번호·판정 중
        conn._sc_barge = st
    return st


def _multi_active(st):
    """여러 사람 상태인지. 마지막 [다른 사람] 말에서 window_s 가 지났으면 여기서 푼다."""
    if not st["multi"]:
        return False
    last = st["others"][-1] if st["others"] else 0.0
    gone = time.monotonic() - last
    if gone > _cfg["multi"]["window_s"]:
        st["multi"], st["others"], st["orun"], st["opcm"], st["judging"] = False, [], 0.0, [], None
        _say(f"여러 사람: 꺼짐(마지막 [다른 사람] 말 뒤 {gone:.0f}초)")
        return False
    return True


def multi_active(conn):
    st = getattr(conn, "_sc_barge", None)
    return bool(multi_enabled() and st and _multi_active(st))


def heard(conn, is_other, overlapped):
    """받아쓰기 뒤 한 번: 이 말의 판정이 [다른 사람]이고 로봇 말과 겹치지 않았으면 센다. 겹친 말은 세지 않는다."""
    if not multi_enabled() or conn is None or not is_other or overlapped:
        return
    st, m, now = _state(conn), _cfg["multi"], time.monotonic()
    st["others"] = [t for t in st["others"] if now - t <= m["window_s"]] + [now]
    if not st["multi"] and len(st["others"]) >= m["min_others"]:
        st["multi"] = True
        rule = (f"멈춤 기준 {m['guard_ms'] / 1000:g}초 뒤·말소리 {m['min_voice_ms'] / 1000:g}초" if m["sound_stop"]
                else "소리로는 멈추지 않음")
        _say(f"여러 사람: 켜짐(최근 {m['window_s']:g}초 안 [다른 사람] {len(st['others'])}번, {rule})")


def overlapped(conn):
    """이번 말이 로봇 말과 겹쳤는지 알려 주고 말 구간을 닫는다(말 끝 받아쓰기 직전에 한 번). 모르면 겹친 것으로 본다(세지 않음)."""
    st = getattr(conn, "_sc_barge", None)
    if not st or not st["utt"]:
        return True
    ov = st["overlap"]
    st["utt"], st["overlap"], st["judging"] = False, False, None
    return ov


def _track(st, pcm_frame, have_voice, speaking, gap_before, ms):
    """여러 사람 칸이 켜졌을 때만: 말 구간·겹침을 적고, 여러 사람 상태면 소유자 판정에 쓸 말소리를 모은다. 여러 사람 상태면 True."""
    if have_voice and (not st["utt"] or gap_before >= _cfg["end_ms"]):
        st["utt"], st["utt_id"], st["overlap"] = True, st["utt_id"] + 1, False
    if st["utt"] and speaking:
        st["overlap"] = True
    active = _multi_active(st)
    if not active or not speaking:
        st["orun"], st["opcm"] = 0.0, []
        return active
    if have_voice:
        if st["orun"] == 0.0:
            st["opcm"] = []
        st["orun"] += ms
        st["opcm"].append(pcm_frame)
    elif st["orun"] > 0.0:
        if st["gap"] > _cfg["gap_ms"]:
            st["orun"], st["opcm"] = 0.0, []
        else:
            st["opcm"].append(pcm_frame)
    if st["since"] < _cfg["guard_ms"]:   # 소유자 말은 혼자일 때와 같은 보호 시간만 둔다
        st["orun"], st["opcm"] = 0.0, []
    return True


def _quiet(f):
    if not f.cancelled():
        f.exception()   # 늦게 끝난 판정의 오류는 기록 없이 거둔다(이미 소리 기준으로 넘어감)


async def _owner_fast(conn, st):
    """여러 사람 상태: 말소리가 판정기 최소 길이만큼 모이면 판정을 루프 밖에서 한 번 돌리고, 등록한 목소리면 멈춘다."""
    m = _cfg["multi"]
    then = "소리 기준으로" if m["sound_stop"] else "멈추지 않음"
    if st["judging"] is not None:
        uid, f, t0, done_at = st["judging"]
        took = (done_at[0] if f.done() and done_at[0] else time.monotonic()) - t0   # 끝난 판정은 끝난 시각으로 잰다
        if f.done() and took <= m["judge_timeout_s"]:
            st["judging"] = None
            err = f.cancelled() or f.exception() is not None
            if not err and bool(f.result()) and uid == st["utt_id"]:
                await _fire(conn, st, "등록한 목소리로 판정돼 로봇 말 멈춤",
                            f"여러 사람, 말소리 {st['orun'] / 1000:.2f}초, 판정 {took:.2f}초, ")
                return True
            _say(f"끼어들기: 여러 사람 중 빠른 판정 {took:.2f}초, {'판정 실패' if err else '등록한 목소리 아님'}, {then}")
        elif took > m["judge_timeout_s"]:   # 늦게 돌아온 판정 결과는 쓰지 않는다
            st["judging"] = None
            _say(f"끼어들기: 여러 사람 중 빠른 판정이 {m['judge_timeout_s']:g}초를 넘어 {then}")
        return False
    if _judge[0] is None or _judge[1] <= 0 or st["judged"] == st["utt_id"] or st["orun"] < _judge[1]:
        return False
    st["judged"] = st["utt_id"]   # 같은 말에는 한 번만
    f = asyncio.get_running_loop().run_in_executor(None, _judge[0], b"".join(st["opcm"]))
    done_at = [None]
    f.add_done_callback(_quiet)
    f.add_done_callback(lambda _f: done_at.__setitem__(0, time.monotonic()))
    st["judging"] = (st["utt_id"], f, time.monotonic(), done_at)
    return False


async def _fire(conn, st, head, extra=""):
    st["fired"], st["count"] = True, st["count"] + 1
    st["keep_until"] = time.monotonic() + float(_cfg["keep_s"])
    _say(f"끼어들기: {head}({extra}로봇 말 시작 뒤 {st['since'] / 1000:.2f}초, 이 연결 {st['count']}번째)")
    await _abort(conn)


def watching(conn):
    """이 연결에서 끼어들기를 볼지. 원본 AEC 끊기와 겹치지 않게 client_aec 연결은 뺀다."""
    return (_cfg["enabled"] and getattr(conn, "client_listen_mode", "") == "realtime"
            and not getattr(conn, "client_aec", False) and not getattr(conn, "sc_listen_off", False)
            and not getattr(conn, "sc_show", None))


async def _abort(conn):
    from core.handle.abortHandle import handleAbortMessage
    await handleAbortMessage(conn)


async def feed(conn, pcm_frame, have_voice):
    """VAD 를 거친 프레임 하나마다 부른다(ASR.receive_audio 앞). 로봇 말을 멈췄으면 True."""
    st = _state(conn)
    ms = len(pcm_frame or b"") / 32.0   # 16kHz·16비트 한 채널: 32바이트 = 1ms
    speaking = bool(getattr(conn, "client_is_speaking", False))
    gap_before = st["gap"]
    if speaking and not st["speaking"]:   # 로봇이 (다시) 말하기 시작: 그 전의 말소리 표시는 세지 않는다
        st["since"], st["run"], st["gap"] = 0.0, 0.0, 0.0
        st["orun"], st["opcm"] = 0.0, []
    st["speaking"] = speaking
    if speaking:
        st["since"] += ms
    if have_voice:
        st["run"] += ms
        st["gap"] = 0.0
    else:
        st["gap"] += ms
        if st["gap"] > _cfg["gap_ms"]:
            st["run"] = 0.0
        if st["fired"] and st["gap"] >= _cfg["end_ms"]:
            st["fired"] = False   # 받아쓰기로 가지 않고 끝난 말(너무 짧아 원본이 버림): 다음 말을 위해 푼다
    multi = multi_enabled() and _track(st, pcm_frame, have_voice, speaking, gap_before, ms)
    if not speaking or st["fired"] or not watching(conn):
        return False
    if multi and await _owner_fast(conn, st):
        return True
    if multi and not _cfg["multi"]["sound_stop"]:
        return False   # 여러 사람 상태: 소리로는 멈추지 않는다('그만'류·부르는 말은 받아쓰기 뒤에 sherpa_ko 가 멈춘다)
    guard, need = (_cfg["multi"]["guard_ms"], _cfg["multi"]["min_voice_ms"]) if multi else (_cfg["guard_ms"], _cfg["min_voice_ms"])
    if st["since"] < guard:
        st["run"] = 0.0   # 로봇 소리가 막 나기 시작한 때의 울림·남은 소리
        return False
    if st["run"] < need:
        return False
    await _fire(conn, st, f"말소리 {st['run'] / 1000:.2f}초 이어져 로봇 말 멈춤", "여러 사람, " if multi else "")
    return True


def take(conn):
    """이번 말이 로봇 말을 멈추게 한 말인지 알려 주고 표시를 지운다(말 끝 받아쓰기 직전에 한 번)."""
    st = getattr(conn, "_sc_barge", None)
    if not st or not st["fired"]:
        return False
    st["fired"], st["keep_until"] = False, 0.0
    return True


def stop_only(text):
    """'그만'·'잠깐만'·'이제 그만만해'처럼 멈추라는 짧은 말이면 True(멈추기만 하고 답하지 않는다)."""
    core = _core(text)
    return 0 < len(core) <= int(_cfg["stop_max_chars"]) and any(w in core for w in _cfg["stop_words"])


def calls_robot(text):
    """부르는 말(설정 assistant.call_words, 예: '스택찬')로 시작하거나 끝나는 말이면 True(부르는 말 보정 뒤 글로 본다)."""
    from core.stackchan import names
    core = _core(text)
    words = [w for w in (_core(x) for x in names.call_words()) if w]
    return bool(core) and any(core.startswith(w) or core.endswith(w) for w in words)


def echo_of_robot(conn, text):
    """받아 적은 말이 로봇이 방금 하던 문장(body 가 적는 sc_prev_text) 안에 그대로 있으면 로봇 소리가 덜 지워진 것으로 본다.
    짧은 대답('알겠어')은 우연히 겹치기 쉬워 네 글자 이상만 본다. 다만 '그만'류는 로봇 문장에 있으면 남은 소리로 본다."""
    core, said = _core(text), _core(getattr(conn, "sc_prev_text", "") if conn is not None else "")
    return bool(core) and core in said and (len(core) >= 4 or stop_only(text))


async def stop(conn, why):
    """소리로는 너무 짧아 못 멈춘 '그만' 같은 말: 받아쓰기 뒤에 멈춘다."""
    _say(f"끼어들기: {why}")
    await _abort(conn)


_SNAP = ("client_have_voice", "client_voice_stop", "last_is_voice", "vad_last_voice_time")


def _keeping(conn, msg_json):
    """멈춘 직후 같은 말의 listen start 인지. realtime 그대로이고, 공연·AEC·듣기 꺼짐이 아니며, 받아쓰기가 준비돼 있어야 한다."""
    st = getattr(conn, "_sc_barge", None)
    if not (_cfg["enabled"] and st and st["fired"] and time.monotonic() < st["keep_until"]):
        return False
    if msg_json.get("mode", "realtime") != "realtime" or not watching(conn):
        return False
    # 0.9.9: 받아쓰기 준비 전에 모인 대기열이나 미뤄 둔 stop 이 있으면 원본대로 비운다(0.9.8 에는 이 칸이 없다)
    return getattr(conn, "_asr_ready", True) and not getattr(conn, "_pending_voice_stop", False)


def _drop_keep(conn):
    """보호를 끝낸다. 한 번 원본대로 비운 말은 뒤의 listen start 에서 되살리지 않는다."""
    st = getattr(conn, "_sc_barge", None)
    if st:
        st["keep_until"] = 0.0


async def _without_queue_discard(conn, call):
    """0.9.9 원본은 listen start 에서 discard_queued_audio 로 대기열도 비운다. 보호할 때만 그 한 번을 건너뛴다.
    대기열을 꺼내 다시 넣지 않으므로 기다리던 프레임의 내용·순서가 그대로이고 겹치지 않는다. 0.9.8에는 이 메서드가 없다."""
    if not callable(getattr(conn, "discard_queued_audio", None)):
        return await call()
    conn.discard_queued_audio = lambda: None   # 이 연결에서만, 원본 처리 동안만
    try:
        return await call()
    finally:
        del conn.discard_queued_audio


def _install_keep():
    try:
        from core.handle.textHandler.listenMessageHandler import ListenTextMessageHandler as H
    except ImportError as e:
        _say(f"끼어들기 끔: 듣기 메시지 처리를 찾지 못함({e})")
        return False
    if getattr(H, "_sc_barge_keep", False):
        return True
    original = H.handle

    async def handle(self, conn, msg_json):
        state = msg_json.get("state")
        if state != "start" or not _keeping(conn, msg_json):
            if state in ("start", "stop"):
                _drop_keep(conn)   # 지킬 수 없는 재시작이나 듣기 끄기 뒤에는 보호를 이어 가지 않는다
            return await original(self, conn, msg_json)
        audio, buf = list(conn.asr_audio), bytes(conn.client_audio_buffer)
        window = list(conn.client_voice_window)
        flags = {k: getattr(conn, k) for k in _SNAP}
        # 원본: 모드 적기 + reset_audio_states(0.9.9 는 discard_queued_audio 도). 대기열 비우기만 건너뛴다
        result = await _without_queue_discard(conn, lambda: original(self, conn, msg_json))
        conn.asr_audio[:0] = audio   # 그사이 들어온 프레임이 있으면 그 앞에 붙인다
        conn.client_audio_buffer[:0] = buf
        conn.client_voice_window.extend(window)
        for k, v in flags.items():
            setattr(conn, k, v)
        q = getattr(conn, "asr_audio_queue", None)
        waiting = f", 대기 {q.qsize()}프레임" if q is not None else ""
        _say(f"끼어들기: 듣기 시작 알림에도 모아 둔 말 {len(audio)}프레임{waiting} 지킴")
        return result

    H.handle = handle
    H._sc_barge_keep = True
    return True
