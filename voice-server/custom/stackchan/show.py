"""공연 모드: "스택찬, 공연하자!" →소개 멘트 + 곡 + 마무리 멘트를 틀며 박자에 맞춰 고개·표정·LED.

- 펌웨어를 고치지 않는다(지금 MCP 도구: set_head_angles·set_led_color·led_effect, 표정은 llm emotion 메시지).
- 공연 소리와 안무표는 미리 만들어 data/show/<id>.wav·<id>.json 으로 둔다(안무표 형식은 README). 소리는 말하기 모델
  캐시(custom/tts/cache.py)가 곡 표시 문장(marker) 대신 그대로 내보낸다.
- 시각 0 = 공연 소리의 첫 조각을 로봇에 보낸 순간(_do_send_audio 감쌈). 로봇은 첫 조각이 닿자마자 틀고 명령도
  같은 길로 가므로 네트워크 지연은 서로 지운다. 남는 고정 차이는 설정 offset_ms(동작은 head_lead_ms 만큼 먼저)로 맞춘다.
- 얼굴 터치(abort)·말이 끊기면 멈추고 정면·상태 불빛·볼륨을 되돌린다.
"""
import asyncio
import json
import os
import re
import time

_cfg = {"songs": {}, "call": [], "verbs": [], "sing": [], "sing_verbs": [], "again": [], "follow_s": 300, "volume": 0,
        "offset_ms": 0, "head_lead_ms": 80}
_shows = {}      # id -> {"marker", "events", "length_ms", "wav"}
# 로봇은 한 대이고 얼굴 터치마다 연결(세션)이 새로 열리므로 공연 기억은 세션이 아니라 로봇 하나에 둔다
_state = {"last_end": 0.0, "last_song": None, "asked": 0.0}
_log = [None]


def _n(text):
    return re.sub(r"[\W_]+", "", text or "").lower()


def _say(text):
    if _log[0]:
        _log[0](text)


def configure(config, root="data/show", log=None):
    """설정 칸(show). 곡 안무표가 없으면 그 곡은 빠진다. 켜진 곡 수를 돌려준다."""
    config = config or {}
    _log[0] = log
    _shows.clear()
    if not config.get("enabled", True):
        return 0
    for key in ("call", "verbs", "sing", "sing_verbs", "again"):
        _cfg[key] = [_n(w) for w in config.get(key) or [] if _n(w)]
    for key in ("follow_s", "volume", "offset_ms", "head_lead_ms"):
        if key in config:
            _cfg[key] = float(config[key] or 0)
    _cfg["ask"] = config.get("ask_reply", "어떤 곡을 할까요?")
    # 곡을 묻지 않고 바로 부르는 말 → 곡 id(예: 'Sing for me' → 정해 둔 곡)
    _cfg["direct"] = {_n(k): v for k, v in (config.get("direct") or {}).items() if _n(k)}
    _cfg["songs"] = {}
    for sid, s in (config.get("songs") or {}).items():
        path = os.path.join(root, f"{sid}.json")
        if not os.path.exists(path) or not os.path.exists(os.path.join(root, f"{sid}.wav")):
            _say(f"공연: {sid} 안무표·소리 없음({root}/{sid}.json, {sid}.wav)")
            continue
        data = json.load(open(path, encoding="utf-8"))
        _shows[sid] = {"marker": s["marker"], "events": data["events"], "length_ms": data["length_ms"],
                       "wav": os.path.join(root, f"{sid}.wav")}
        _cfg["songs"][sid] = [_n(w) for w in s.get("words") or [] if _n(w)]
    return len(_shows)


def parse(said, session_id=None, now=None):
    """곡 id, 'ask'(어느 곡인지 물어야 함), 또는 None. 누가 말했든 받는다(공연은 누구나 부를 수 있다).
    - '공연하자'(call) 또는 '노래 해 줘·불러 줘'(sing + sing_verbs) → 곡 낱말로 고르고, 없으면 '한 번 더·다시'(again)일 때
      방금 한 곡, 아니면 묻기.
    - 공연이 끝나고 follow_s 안에는 '그 곡 한번 가자'처럼 곡 낱말 + 하자는 말(verbs)만으로도 받는다.
    - 방금 어떤 곡을 할지 물었으면(60초) 곡 낱말만으로 받는다."""
    if not _shows or not isinstance(said, str):
        return None
    text = _n(said)
    song = next((sid for sid, words in _cfg["songs"].items() if any(w in text for w in words)), None)
    direct = next((sid for w, sid in _cfg.get("direct", {}).items() if w in text and sid in _shows), None)
    if song and any(v in text for v in _cfg["sing_verbs"]):
        return song   # '예시곡 틀어 줘'·'예시곡 불러 줘': '공연하자' 없이도 곡 이름 + 부르는 말이면
    if not song and any(v in text for v in _cfg["sing_verbs"]):
        song = _near_song(text)   # 받아쓰기가 곡 이름 한 글자를 틀린 경우
        if song:
            _say(f"공연: 곡 이름 비슷하게 맞춤 → {song}")
            return song
    if direct:
        return direct
    # 설정 songs 에 dance 곡이 있으면 춤 요청('춤춰 줘')에 쓴다(곡 앞부분에 맞춘 짧은 안무)
    if not song and "dance" in _shows and _wants_dance(said):
        return "dance"
    sing = any(w in text for w in _cfg["sing"]) and any(v in text for v in _cfg["sing_verbs"])
    if sing or any(w in text for w in _cfg["call"]):
        if song:
            return song
        if _state["last_song"] and any(w in text for w in _cfg["again"]):
            return _state["last_song"]
        return "ask"
    now = now or time.time()
    if song and now - _state["asked"] <= 60:   # 방금 물은 것에 대한 대답(곡 이름만)
        return song
    if song and now - _state["last_end"] <= _cfg["follow_s"] and any(v in text for v in _cfg["verbs"]):
        return song
    return None


def song_by_name(text):
    """두뇌가 고른 곡 이름('♪곡 이름') → 곡 id. 발음이 흐려 잘못 받아쓴 곡 이름은 두뇌가 맥락으로 알아챈다."""
    n = _n(text)
    return next((sid for sid, words in _cfg["songs"].items() if any(w in n for w in words)), None)


def _near_song(text):
    """세 글자 이상 곡 낱말(sing 에도 있는 것)과 한 글자만 다른 말이 있으면 그 곡. 낱말 목록에 잘못 들린 말을 하나씩 넣지 않는다
    부르는 말(sing_verbs)이 함께 있을 때만 쓴다."""
    for sid, words in _cfg["songs"].items():
        for w in words:
            if len(w) < 3 or w not in _cfg["sing"]:   # 곡 이름에 '노래'가 든 것(예: '아침노래')만. 다른 곡은 '공연하자'와 함께 부른다
                continue
            for i in range(len(text) - len(w) + 1):
                if sum(a != b for a, b in zip(text[i:i + len(w)], w)) == 1:
                    return sid
    return None


def _wants_dance(said):
    """춤 부르는 말은 몸 설정 한 곳(body.dance_words)을 쓴다."""
    try:
        from core.stackchan import body
    except ImportError:
        return False
    return body.wants_dance(said)


def ask_reply(session_id=None):
    _state["asked"] = time.time()
    return _cfg["ask"]


def marker(sid):
    return _shows[sid]["marker"]


def audio_for(text):
    """말하기 모델 캐시가 부른다: 곡 표시 문장이면 공연 소리(wav 바이트), 아니면 None."""
    key = _n(text)
    for s in _shows.values():
        if _n(s["marker"]) == key:
            with open(s["wav"], "rb") as f:
                return f.read()
    return None


# ---- 진행 ----
def start(session_id, sid):
    """두뇌 줄(다른 스레드)에서 부른다. 볼륨을 올리고 첫 조각을 기다리게 걸어 둔 뒤 곡 표시 문장을 돌려준다.
    xiaozhi 가 이 문장을 말하기 모델에 넘기면 캐시가 공연 소리로 바꿔 보낸다."""
    from core.stackchan import body
    _state["asked"] = 0.0
    if _cfg["songs"].get(sid):   # 곡 낱말이 있는 곡만 '한 번 더'로 다시 부른다(춤은 빼고)
        _state["last_song"] = sid
    conn = body._conns.get(session_id)
    before = None
    if _cfg["volume"]:
        try:
            before, _ = body.set_volume(session_id, "get", 0)
            if before is not None and before >= _cfg["volume"]:
                before = None   # 이미 공연 볼륨 이상이면 그대로 둔다(더 낮추지 않는다)
            else:
                body.set_volume(session_id, "set", int(_cfg["volume"]))
        except Exception as e:
            _say(f"공연 볼륨 못 바꿈: {type(e).__name__}: {e}")
    if conn is not None:
        conn.sc_show = {"sid": sid, "armed": True, "volume": before}
        _install_send_hook()
    _say(f"공연 시작: {sid}(볼륨 {before}→{int(_cfg['volume']) or '그대로'})")
    return marker(sid)


def _install_send_hook():
    from core.handle import sendAudioHandle as mod
    original = mod._do_send_audio
    if getattr(original, "_sc_show", False):
        return

    async def hooked(conn, opus_packet, flow_control):
        st = getattr(conn, "sc_show", None)
        if st and st.get("armed"):
            st["armed"] = False
            st["t0"] = time.monotonic()
            st["task"] = asyncio.ensure_future(_run(conn, st))
        return await original(conn, opus_packet, flow_control)

    hooked._sc_show = True
    mod._do_send_audio = hooked


async def _run(conn, st):
    from core.stackchan import body
    sid, t0 = st["sid"], st["t0"]
    show = _shows[sid]
    off, lead = _cfg["offset_ms"] / 1000, _cfg["head_lead_ms"] / 1000
    sent, why = 0, "끝까지"
    try:
        for ms, kind, v in show["events"]:
            at = t0 + ms / 1000 + off - (lead if kind == "head" else 0)
            delay = at - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            # 서버는 소리를 로봇보다 0.5초쯤 앞서 다 보내고 '말 끝'으로 바꾸므로, 끝 1.5초 안에서는 말 끝을 멈춤으로 보지 않는다
            stopped = 1.0 < ms / 1000 < show["length_ms"] / 1000 - 1.5 and not getattr(conn, "client_is_speaking", False)
            if getattr(conn, "client_abort", False) or stopped:
                why = "멈춤(터치 또는 말 끝남)"
                break
            asyncio.ensure_future(_fire(conn, kind, v))   # 응답을 기다리지 않는다(다음 박이 밀리지 않게)
            sent += 1
        waited = 0.0
        while getattr(conn, "client_is_speaking", False) and waited < 5:
            await asyncio.sleep(0.1)
            waited += 0.1
    except asyncio.CancelledError:
        why = "취소"
    finally:
        fix = ""
        conn.sc_show = None
        _state["last_end"] = time.time()
        try:
            await asyncio.sleep(0.6)   # 로봇에 남은 마무리 멘트 소리
            conn.sc_quiet_until = time.time() + 0.8   # 정면으로 돌아오는 서보 소리를 말로 치지 않는다(body.mic_mute)
            await body._tool(conn, "self.robot.set_head_angles", {"yaw": 0, "pitch": 0, "speed": 400})
            # 모터는 목표 4~5° 앞에서 멈출 수 있다. 크게 돈 뒤 정면이 약간 옆이면 그만큼 반대로 한 번 더 보낸다
            await asyncio.sleep(0.8)
            yaw = await _probe(conn)
            if isinstance(yaw, (int, float)) and abs(yaw) >= 3:
                await body._tool(conn, "self.robot.set_head_angles", {"yaw": int(-yaw), "speed": 300})
                await asyncio.sleep(0.6)
                fix = f", 끝 정면 {yaw}° → 보정 뒤 {await _probe(conn)}°"
            else:
                fix = f", 끝 정면 {yaw}°"
            if body._has_tool(conn, "self.robot.restore_status_light"):
                await body._tool(conn, "self.robot.restore_status_light", {})
            if st.get("volume") is not None:
                await body._volume(conn, "set", st["volume"])
        except Exception as e:
            _say(f"공연 정리 실패: {type(e).__name__}: {e}")
        pr = _probes.pop(id(conn), [])
        reach = ", ".join("→".join(str(x) for x in t) for t in pr)
        _say(f"공연 끝: {sid}, {why}, 명령 {sent}/{len(show['events'])}, {time.monotonic() - t0:.1f}초, 볼륨 {st.get('volume')}로 되돌림"
             + (f", 쫙 목표→실제(0.45초·1.3초 뒤): {reach}" if reach else "") + fix)


async def _probe(conn):
    """크게 돈 뒤 실제 각도를 읽어 목표까지 갔는지 기록한다."""
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    from core.utils.util import sanitize_tool_name
    name = sanitize_tool_name("self.robot.get_head_angles")
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(name):
        return
    try:
        return json.loads(await call_mcp_tool(conn, client, name, "{}", timeout=3)).get("yaw")
    except Exception:
        return None


_probes = {}


async def _fire(conn, kind, v):
    from core.stackchan import body
    try:
        if kind == "head":
            args = {"pitch": v["pitch"], "speed": v["speed"]}
            if "yaw" in v:   # 좌우를 빼면 펌웨어가 좌우는 그대로 둔다(도는 중에 다시 계산하지 않게)
                args["yaw"] = v["yaw"]
            await body._tool(conn, "self.robot.set_head_angles", args)
            if v.get("probe"):   # 0.45초 뒤와 1.3초 뒤 실제 각도
                got = []
                for wait in (0.45, 0.85):
                    await asyncio.sleep(wait)
                    got.append(await _probe(conn))
                _probes.setdefault(id(conn), []).append((v["yaw"], *got))
        elif kind == "led":
            await body._tool(conn, "self.robot.set_led_color", {"red": v["r"], "green": v["g"], "blue": v["b"]})
        elif kind == "fx":
            await body._tool(conn, "self.robot.led_effect", {"effect": v["effect"], "red": v["r"], "green": v["g"],
                                                             "blue": v["b"], "ms": max(200, min(10000, v["ms"]))})
        elif kind == "face":
            await conn.websocket.send(json.dumps({"type": "llm", "text": "", "emotion": v["emotion"],
                                                  "session_id": conn.session_id}))
    except Exception as e:
        _say(f"공연 명령 실패({kind}): {type(e).__name__}: {e}")
