"""로봇 몸(표정·고개·LED)을 서버에서 움직인다.

- 표정: 두뇌 답 맨 앞의 표정 표시(이모지) 하나를 떼어 로봇 표정으로 보낸다. 어떤 이모지가 어떤 표정·동작·빛인지는
  설정(data/.config.yaml 의 LLM.Hermes.body)에서만 정한다.
- 고개: 로봇이 알려 준 MCP 도구 self.robot.set_head_angles 를 서버가 직접 부른다(두뇌를 거치지 않아 늦어지지 않는다).
  중립은 yaw 0, pitch 0 이고 pitch 는 0~90(위쪽)만 된다.
- LED: self.robot.set_led_color 는 LED 전체 색을 바꾼다. 로봇은 듣는 중·말하는 중 표시를 왼쪽 첫 LED에만 다시 칠하므로
  나머지 LED가 표정 색을 보여 준다. 동작이 끝나면 끈다.
- 연결(conn)은 첫 인사 때 hello.py 가 register()로 적어 둔다. 대화 번호(session_id)로 찾는다.
- 무엇이든 실패하면 대화는 그대로 이어진다(몸만 안 움직인다).
"""
import asyncio
import time
import json
import random
import re
import weakref

_conns = weakref.WeakValueDictionary()   # session_id -> 연결
_tasks = {}                              # session_id -> 지금 도는 동작
_cfg = {"emotions": {}, "motions": {}, "thinking": None, "dance_words": [], "dance": None, "led_off": True, "led_hold": 1.5, "commands": [], "motion_on": True, "led_on": True, "after_speech": True, "settle": 0.4, "wait_max": 30.0}
_log = [None]


def aborted(session_id):
    """이 대화에서 사용자가 얼굴을 눌러 답을 멈췄는가(원본 abort 처리가 conn.client_abort를 켠다)."""
    conn = _conns.get(session_id)
    return bool(conn is not None and getattr(conn, "client_abort", False))


def _install_mic_mute():
    """고개가 움직이는 동안(+ 잠깐) 들어온 소리는 말소리로 치지 않는다(VAD 를 건너뜀).
    서보 소리가 말로 잡히면 엉뚱한 받아쓰기나 목소리 확인 실패가 난다."""
    try:
        from core.providers.vad.silero import VADProvider
    except ImportError:
        return False
    if getattr(VADProvider, "_sc_mute", False):
        return True
    original = VADProvider.is_vad

    def is_vad(self, conn, pcm_frame):
        if time.time() < getattr(conn, "sc_quiet_until", 0):
            return False
        voice = original(self, conn, pcm_frame)
        if voice:
            conn.sc_voice_at = time.time()   # 사람이 말하기 시작하면 몸 동작을 건너뛴다(_play)
        return voice

    VADProvider.is_vad = is_vad
    VADProvider._sc_mute = True
    return True


listen_off_hooks = []   # 얼굴 터치로 듣기를 끌 때 부를 함수(conn). 대화 박자가 켜지면 rhythm 이 넣는다


def _install_listen_off():
    """얼굴을 눌러 듣기를 끄면(listen stop, 초록불 꺼짐) 다시 눌러 켤 때(listen start)까지 아무 말에도 답하지 않는다.
    원본은 stop 을 '말 끝'으로 보고 모아 둔 소리를 받아써 답하므로, 터치 소리에도 답을 시작할 수 있다."""
    try:
        from core.handle.textHandler.listenMessageHandler import ListenTextMessageHandler as H
    except ImportError:
        return False
    if getattr(H, "_sc_listen_off", False):
        return True
    original = H.handle

    async def handle(self, conn, msg_json):
        state = msg_json.get("state")
        # manual(누르는 동안 말하기·가짜 로봇)에서는 stop이 '말 끝, 받아써라'라서 원본대로 둔다(막으면 말이 버려진다)
        if state == "stop" and getattr(conn, "client_listen_mode", "auto") != "manual":
            conn.sc_listen_off = True
            conn.reset_audio_states()   # 모아 둔 소리를 버려 원본이 받아쓰지 않게
            for hook in listen_off_hooks:   # 대화 박자: 들고 있던 조각 버리기(rhythm.listen_stopped)
                try:
                    hook(conn)
                except Exception as e:
                    _say(f"듣기 꺼짐 뒤처리 건너뜀: {type(e).__name__}")
        elif state == "start":
            conn.sc_listen_off = False
        return await original(self, conn, msg_json)

    H.handle = handle
    H._sc_listen_off = True
    return True


def listen_off(session_id):
    conn = _conns.get(session_id)
    return conn is not None and getattr(conn, "sc_listen_off", False)


def _install_face_cue():
    """표정을 '다음 문장 소리 직전'에 바꾼다. 답의 감정은 맞장구가 나오는 중에 정해지는데, 그때 바로 바꾸면
    말하는 중 화면 바꾸기가 되어 소리가 끊길 수 있고, 말이 끝난 뒤 바꾸면 의미가 없다.
    conn.sc_face_next 에 맡겨 둔 표정을 문장 시작 알림(sentence_start) 바로 앞에 보낸다. 서버는 이 알림을
    소리 박자 큐에 앞 문장 소리 뒤로 넣으므로, 맞장구 소리를 다 보낸 뒤 답의 첫 소리 앞에 바뀐다."""
    try:
        from core.handle import sendAudioHandle as mod
    except ImportError:
        return False
    if getattr(mod, "_sc_face_cue", False):
        return True
    original = mod.send_tts_message

    async def wrapped(conn, state, text=None):
        face = getattr(conn, "sc_face_next", None)
        if face and state == "sentence_start" and text:
            conn.sc_face_next = None
            try:
                await conn.websocket.send(face)
            except Exception as e:
                _say(f"표정 보내기 실패: {type(e).__name__}: {e}")
        elif state == "stop":
            conn.sc_face_next = None   # 이번 답에 문장이 더 없으면 버린다
        cues = getattr(conn, "sc_face_cues", None)
        if cues and state == "sentence_start" and text:
            flat = "".join(ch for ch in text if ch.isalnum())
            for i, (snip, cue) in enumerate(list(cues)):
                if snip in flat[:len(snip) + 6]:   # 답 가운데 표정 표시가 붙은 문장이 시작될 때(FaceCues)
                    del cues[:i + 1]
                    try:
                        await conn.websocket.send(cue)
                        _say(f"문장 표정: {json.loads(cue).get('emotion')}")
                    except Exception as e:
                        _say(f"표정 보내기 실패: {type(e).__name__}: {e}")
                    break

        if state == "sentence_start" and text:
            if getattr(conn, "sc_answer_pending", False):
                conn.sc_answer_pending = False   # 답의 첫 문장: 감정 동작은 아래 go 로 시작한다
                conn.sc_answer_on = True
            elif getattr(conn, "sc_answer_on", False):
                _boundary(conn, getattr(conn, "sc_prev_text", "") or "")   # 답 안의 문장 사이
            conn.sc_prev_text = text
        elif state == "stop":
            conn.sc_answer_pending = conn.sc_answer_on = False
        go = getattr(conn, "sc_motion_go", None)
        if go is not None and ((state == "sentence_start" and text) or state == "stop"):
            conn.sc_motion_go = None
            conn.sc_motion_why = state
            go.set()   # 문장 경계에서 몸 동작 시작(_play). 소리를 늦추지 않도록 기다리지 않는다
        result = await original(conn, state, text)
        if state == "stop":
            # 서버는 마지막 문장의 sentence_start 를 소리 박자 큐에 넣고 stop 은 바로 부른다(stop 이 소리를 다 보낼 때까지
            # 기다림). 그래서 문장 표정 예약은 stop 이 끝난 뒤에 버린다. 앞에서 버리면 둘째 문장부터 표정이 빠진다
            conn.sc_face_cues = []
        return result

    mod.send_tts_message = wrapped   # sendAudioMessage 가 부를 때 이 이름을 찾으므로 여기만 바꾸면 된다
    mod._sc_face_cue = True
    return True


def configure(config, log=None):
    """설정 칸(body)을 읽는다. 칸이 없으면 몸 움직이기가 꺼진다."""
    config = config or {}
    _cfg["emotions"] = dict(config.get("emotions") or {})
    _cfg["motions"] = dict(config.get("motions") or {})
    _cfg["thinking"] = config.get("thinking")
    _cfg["dance_words"] = [w for w in (config.get("dance_words") or []) if w]
    _cfg["dance_match"] = config.get("dance_match") or None   # 띄어쓰기 뺀 글에 맞추는 정규식(받아쓰기가 '춤 한 쳐줘'처럼 깨뜨린다)
    _cfg["dance"] = config.get("dance")
    _cfg["face_tour"] = dict(config.get("face_tour") or {})   # 표정 차례로 보여 주기(words, faces, hold)
    _cfg["commands"] = [c for c in (config.get("commands") or []) if isinstance(c, dict) and c.get("do")]
    _cfg["reactions"] = [c for c in (config.get("reactions") or []) if isinstance(c, dict) and c.get("do")]
    _cfg["face_quiet"] = bool(config.get("face_quiet", True)) and _install_face_cue()   # 로봇이 말하는 중이면 표정은 다음 문장 소리 직전에
    _cfg["led_off"] = bool(config.get("led_off", True))
    _cfg["led_hold"] = float(config.get("led_hold", 1.5) or 0)
    _cfg["motion_on"] = bool(config.get("motion_on", True))   # 끄면 표정만 바꾸고 고개는 움직이지 않는다
    _cfg["led_on"] = bool(config.get("led_on", True))         # 끄면 LED 를 건드리지 않는다
    _cfg["face_on"] = bool(config.get("face_on", True))       # 끄면 표정을 바꾸지 않는다(말하는 중 화면 바꾸기와 끊김 비교 시험)
    _cfg["busy_led"] = config.get("busy_led")   # 움직이느라 못 듣는 동안 LED 색(예: 노랑). 끝나면 펌웨어 상태 불빛으로 되돌린다
    _cfg["boundary"] = dict(config.get("boundary") or {})   # 답 안의 문장 사이 작은 끄덕임(확률·간격)
    _cfg["at_sentence"] = bool(config.get("at_sentence", False))   # 고개·LED 를 답의 첫 문장 시작(맞장구와 답 사이)에. 켜기 전에 소리 시험(sound_test)으로 끊김이 없는지 본다
    _cfg["after_speech"] = bool(config.get("after_speech", True)) and not _cfg["at_sentence"]   # 고개·LED 는 말소리가 끝난 뒤에. 로봇이 말하면서 움직이면 소리와 동작이 끊길 수 있다
    _cfg["settle"] = float(config.get("settle", 0.4) or 0)        # 말이 끝나고 움직이기까지 틈(로봇에 남은 소리 재생)
    _cfg["wait_max"] = float(config.get("wait_max", 30) or 30)    # 이보다 오래 말하면 움직이지 않고 넘어간다
    _cfg["mute_after"] = float(config.get("mute_after", 0.4) or 0)   # 고개가 멈춘 뒤에도 이만큼은 마이크 소리를 말로 치지 않는다
    _cfg["mic_mute"] = bool(config.get("mic_mute", True)) and _install_mic_mute()
    _install_listen_off()
    _log[0] = log
    return bool(_cfg["emotions"])


def _say(text):
    if _log[0]:
        _log[0](text)


def register(conn):
    sid = getattr(conn, "session_id", None)
    if sid:
        _conns[sid] = conn


def split_emoji(text):
    """글 맨 앞(공백 뒤)의 설정된 이모지를 떼어 (이모지, 나머지 글)로 돌려준다. 없으면 (None, 글)."""
    stripped = (text or "").lstrip()
    for emoji in sorted(_cfg["emotions"], key=len, reverse=True):
        if stripped.startswith(emoji):
            return emoji, stripped[len(emoji):].lstrip()
    return None, text


class FaceCues:
    """답 가운데(둘째 문장부터)의 표정 표시를 글에서 떼고, 그 문장 소리가 시작될 때 표정만 바꾼다. 고개는 그대로 두어
    모터 소리나 마이크 막기 없이 표정만 바꾼다. 표시 뒤 글자 몇 개를 문장 찾기 표지로 쓴다.
    졸린 얼굴은 펌웨어 잠들기를 켜므로 답 가운데서는 쓰지 않는다."""
    SNIP = 4

    def __init__(self, session_id, on=True):
        self.last = ""   # 지금까지 내보낸 마지막 글자(문장 끝인지 보려고)
        self.conn = _conns.get(session_id) if on and _cfg["face_on"] and _cfg["face_quiet"] else None
        if on and self.conn is None:
            _say(f"문장 표정 꺼짐: 연결 {session_id in _conns}, face_quiet {_cfg['face_quiet']}")
        self.keys = sorted(_cfg["emotions"], key=len, reverse=True)
        self.wait, self.snip = None, ""

    def feed(self, text):
        if not text or not self.keys:
            return text
        out, i = [], 0
        while i < len(text):
            k = next((k for k in self.keys if text.startswith(k, i)), None)
            if k:
                self._register()
                self.wait, self.snip, i = k, "", i + len(k)
                if self.conn is not None and self.last and self.last not in ".!?~。":
                    # '반갑고, 😊 쑥스럽고'처럼 문장 가운데 표시: 표정은 문장 시작에만 바꿀 수 있어 여기서 문장을 끊는다
                    while out and out[-1].isspace():
                        out.pop()
                    if out and out[-1] == ",":
                        out[-1] = ". "
                    else:
                        out.append(". ")
                    self.last = "."
                while i < len(text) and text[i] in "\ufe0f\u200d":
                    i += 1
                if i < len(text) and text[i] == " ":
                    i += 1
                continue
            ch = text[i]
            out.append(ch)
            if not ch.isspace():
                self.last = ch
            if self.wait and ch.isalnum():   # 표지는 글자만: 서버가 문장 끝 '.'을 떼고 보낸다('슬퍼요.' ≠ '슬퍼요')
                self.snip += ch
                if len(self.snip) >= self.SNIP:
                    self._register()
            i += 1
        return "".join(out)

    def close(self):
        self._register()

    def _register(self):
        k, snip = self.wait, self.snip
        self.wait, self.snip = None, ""
        item = _cfg["emotions"].get(k) if k else None
        emotion = (item or {}).get("emotion")
        if self.conn is None or not snip or not emotion or emotion == "sleepy":
            return
        face = json.dumps({"type": "llm", "text": k, "emotion": emotion, "session_id": self.conn.session_id})
        cues = getattr(self.conn, "sc_face_cues", None)
        if cues is None:
            cues = self.conn.sc_face_cues = []
        cues.append((snip, face))
        _say(f"문장 표정 예약: {emotion} '{snip}'")


def wants_face_tour(said):
    """'표정 순서대로 해 봐'·'다양한 표정 보여 줘' → 서버가 표정을 차례로 보여 준다. 두뇌 답에 맡기면 짧은 문장마다
    표정이 바뀌어 거의 보이지 않는다."""
    c = _cfg.get("face_tour") or {}
    text = re.sub(r"\s+", "", said or "")
    return bool(c.get("faces")) and "표정" in text and any(w in text for w in c.get("words") or [])


async def _face_tour(conn):
    c = _cfg["face_tour"]
    hold = float(c.get("hold", 1.6))
    for _ in range(30):   # 맞장구·답이 시작되기를 잠깐 기다렸다가, 말이 끝난 뒤에 보여 준다
        if getattr(conn, "client_is_speaking", False):
            break
        await asyncio.sleep(0.1)
    if not await _wait_quiet(conn):
        _say("표정 차례로 건너뜀: 말이 길게 이어짐")
        return
    shown = []
    for emotion in c["faces"]:
        if getattr(conn, "client_is_speaking", False):
            break   # 그 사이 다시 말하기 시작하면 멈춘다
        await conn.websocket.send(json.dumps({"type": "llm", "text": "", "emotion": emotion, "session_id": conn.session_id}))
        shown.append(emotion)
        await asyncio.sleep(hold)
    await conn.websocket.send(json.dumps({"type": "llm", "text": "", "emotion": "neutral", "session_id": conn.session_id}))
    _say(f"표정 차례로: {', '.join(shown)}")


def face_tour(session_id):
    return _start(session_id, _face_tour)


def wants_dance(said):
    """춤 부르는 말. '춤추는 거 좋아해?'·'춤출 줄 알아?' 같은 물음은 빼고, '춤춰 볼래?'처럼 부탁으로 끝나는 물음은 받는다."""
    text = re.sub(r"[\s.!~]+", "", said or "")
    if not any(w in text for w in _cfg["dance_words"]) and not (_cfg.get("dance_match") and re.search(_cfg["dance_match"], text)):
        return False
    if text.endswith("?") and not re.search(r"(봐|줘|래|자|줄래|볼래|춰|볼까|출까)\?$", text):
        return False
    return True


def _first_match(rules, said, negatable=False):
    """negatable: '안 아파', '아프지 않아'처럼 부정한 말은 맞는 것으로 치지 않는다
    ('이제 안 아파서 좋아'에 슬픈 표정이 나오지 않게)."""
    text = (said or "").replace(" ", "")

    def hit(w):
        if not w or w not in text:
            return False
        return not (negatable and ("안" + w in text or "못" + w in text or w + "지않" in text))

    for rule in rules:
        if any(hit(w) for w in rule.get("words") or []):
            return rule.get("do")
    return None


def command_for(said):
    """'고개 좌우로 흔들어' 같은 몸 움직이기 요청이면 설정(commands)의 동작 항목을, 아니면 None.
    띄어쓰기를 빼고 words 중 하나라도 들어 있으면 맞는 것으로 본다. 위에서부터 먼저 맞는 것 하나."""
    text = (said or "").replace(" ", "")
    for cmd in _cfg["commands"]:
        if any(w and w in text for w in cmd.get("words") or []):
            return cmd.get("do")
    return None


async def _tool(conn, name, args):
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    from core.utils.util import sanitize_tool_name
    name = sanitize_tool_name(name)   # 서버는 도구 이름을 바꿔 적어 둔다(self.robot.x → self_robot_x). 원래 이름으로는 못 찾는다
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(name):
        return
    await call_mcp_tool(conn, client, name, json.dumps(args), timeout=5)


def _has_tool(conn, name):
    """되돌리는 도구가 없는 옛 펌웨어에서는 노랑이 남으므로 아예 칠하지 않는다."""
    from core.utils.util import sanitize_tool_name
    client = getattr(conn, "mcp_client", None)
    return client is not None and client.has_tool(sanitize_tool_name(name))


async def _wait_quiet(conn):
    """로봇이 말을 마칠 때까지 기다린다(서버의 client_is_speaking: tts start~stop). 제때 끝나면 True."""
    waited = 0.0
    while getattr(conn, "client_is_speaking", False):
        if waited >= _cfg["wait_max"]:
            return False
        await asyncio.sleep(0.1)
        waited += 0.1
    conn.sc_quiet_at = time.time()
    if waited:
        await asyncio.sleep(_cfg["settle"])
    return not getattr(conn, "client_is_speaking", False)


_FX_BY_MOTION = {"dance": "rainbow", "nod": "pulse", "nod_big": "pulse", "shake": "sweep"}


async def _play(conn, emotion=None, emoji="", steps=(), led=None, now=False, motion=None, keep=False, why=""):
    """keep: 시킨 동작(끄덕끄덕 해 봐·춤)은 로봇 말이 끝나도 끝까지 한다. 감정 동작은 말이 끝나면 멈춘다.
    why: 기록용(생각·답 시작·문장 사이·요청)."""
    steps = steps if _cfg["motion_on"] else ()
    moved = False
    if not now:
        conn.sc_answer_pending = True   # 다음 문장 시작이 답의 첫 문장(문장 사이 끄덕임 세기 시작)
    # 불빛: 새 펌웨어(led_effect 도구)에서는 움직일 때만 효과를 낸다. 말하는 동안의 감정 색은 펌웨어가 칠한다.
    # 옛 펌웨어에서는 led_on 설정을 따른다.
    if _has_tool(conn, "self.robot.led_effect"):
        led = led if steps else None
    else:
        led = led if _cfg["led_on"] else None
    try:
        if emotion and _cfg["face_on"]:
            face = json.dumps({"type": "llm", "text": emoji or "", "emotion": emotion, "session_id": conn.session_id})
            if not now and _cfg["face_quiet"] and getattr(conn, "client_is_speaking", False):
                conn.sc_face_next = face   # 맞장구 중: 답의 첫 소리 직전에(_install_face_cue)
            else:
                conn.sc_face_next = None
                await conn.websocket.send(face)
        if (steps or led) and _cfg["at_sentence"] and not now and getattr(conn, "client_is_speaking", False):
            # 맞장구가 나오는 중: 답의 첫 문장이 시작될 때(문장 사이) 움직인다. 답이 그대로 끝나면(마지막 문장 끝) 움직이지 않는다
            go = asyncio.Event()
            conn.sc_motion_go = go
            try:
                await asyncio.wait_for(go.wait(), timeout=_cfg["wait_max"])
            except asyncio.TimeoutError:
                conn.sc_motion_go = None
                _say("몸 움직이기 건너뜀: 다음 문장이 오지 않음")
                return
            if getattr(conn, "sc_motion_why", "") != "sentence_start":
                _say("몸 움직이기 건너뜀: 말이 끝남(마지막 문장 끝에는 움직이지 않음)")
                return
        if (steps or led) and _cfg["after_speech"] and not await _wait_quiet(conn):
            _say(f"몸 움직이기 건너뜀: 말이 {_cfg['wait_max']:.0f}초 넘게 이어짐")
            return
        # 로봇 말이 끝나자마자 사람이 대답하기 시작했으면 동작을 하지 않는다. 동작 중에는 마이크를 막으므로
        # 초록불을 기다리지 않고 바로 말하면 말이 끊긴다. 사람 말이 몸짓보다 먼저다.
        if (steps or led) and _cfg["after_speech"] and getattr(conn, "sc_voice_at", 0) >= getattr(conn, "sc_quiet_at", 0) - 0.3 \
                and getattr(conn, "sc_quiet_at", 0):
            _say("몸 움직이기 건너뜀: 사람이 먼저 말하기 시작함")
            return
        # 새 펌웨어: 말 없이 움직이는 동안의 불빛 효과를 한 번에 맡기고, 끝나면 펌웨어가 상태 불빛으로 되돌린다
        # (춤은 일곱 색 돌기, 끄덕은 박자 깜박, 도리도리는 좌우로 흐름, 그 밖은 표정 색 잠깐)
        fx = bool(led and _has_tool(conn, "self.robot.led_effect"))
        if fx:
            ms = int((sum(float((list(st) + [0, 0, 0, 0.3])[3] or 0) for st in steps) + _cfg["mute_after"] + _cfg["led_hold"]) * 1000)
            await _tool(conn, "self.robot.led_effect", {"effect": _FX_BY_MOTION.get(motion, "hold"),
                                                        "red": led[0], "green": led[1], "blue": led[2], "ms": max(300, ms)})
        elif led:
            await _tool(conn, "self.robot.set_led_color", {"red": led[0], "green": led[1], "blue": led[2]})
        talking = bool(getattr(conn, "client_is_speaking", False))   # 말하면서 움직이면 못 듣는 노랑은 쓰지 않는다
        if steps:
            conn.sc_gesture_at = time.time()
        busy = bool(not fx and steps and not talking and _cfg.get("mic_mute") and _cfg.get("busy_led") and _has_tool(conn, "self.robot.restore_status_light"))
        if busy:   # 초록(듣는 중)으로 보이는데 실제로는 못 들으면 헷갈리므로 못 듣는 동안은 노랑
            b = _cfg["busy_led"]
            await _tool(conn, "self.robot.set_led_color", {"red": b[0], "green": b[1], "blue": b[2]})
        if steps and _cfg.get("mic_mute"):
            conn.sc_quiet_until = float("inf")   # 움직이는 동안 서보 소리를 말로 치지 않는다
        for step in steps:   # [yaw, pitch, speed, 기다릴 초]. yaw·pitch 가 null 이면 그 축은 그대로
            yaw, pitch, speed, wait = (list(step) + [None, None, 150, 0.3])[:4]
            args = {"speed": int(speed or 150)}
            if yaw is not None:
                args["yaw"] = int(yaw)
            if pitch is not None:
                args["pitch"] = int(pitch)
            if _cfg["after_speech"] and getattr(conn, "client_is_speaking", False):
                await _tool(conn, "self.robot.set_head_angles", {"speed": 300, "pitch": 0, "yaw": 0})
                _say("몸 움직이기 멈춤: 다시 말하기 시작함")
                break
            if not keep and talking and not getattr(conn, "client_is_speaking", False):
                # 로봇 말이 끝났다: 감정 동작은 멈추고 정면으로(사람 차례에 모터 소리로 마이크를 막지 않게)
                await _tool(conn, "self.robot.set_head_angles", {"speed": 500, "pitch": 0, "yaw": 0})
                _say(f"몸 움직이기 멈춤: 로봇 말이 끝남({why or motion or '-'})")
                break
            await _tool(conn, "self.robot.set_head_angles", args)
            moved = True
            await asyncio.sleep(float(wait or 0))
        if steps and _cfg.get("mic_mute"):
            conn.sc_quiet_until = time.time() + _cfg["mute_after"]
        if busy:
            await asyncio.sleep(_cfg["mute_after"])   # 다시 들을 수 있을 때 원래 상태 불빛으로
            await _tool(conn, "self.robot.restore_status_light", {})
        _say(f"몸 움직이기: 표정 {emotion or '-'}, 고개 {len(steps)}번{f'({motion}, {why})' if steps else ''}, LED {'켬' if led else '-'}{', 말하면서' if talking and steps else ''}")
        if led and not fx and _cfg["led_off"]:
            await asyncio.sleep(_cfg["led_hold"])   # 바로 끄면 깜박임처럼 보인다
            # 상태 불빛(듣기 초록·말하기 파랑)은 펌웨어가 왼쪽 첫 LED에만 다시 칠한다. 여기서 초록으로 되돌려 두면
            # 나머지 LED는 상태와 상관없이 초록으로 남아 헷갈린다. 그래서 표정 색을 보인 뒤에는 끈다
            await _tool(conn, "self.robot.set_led_color", {"red": 0, "green": 0, "blue": 0})
    except asyncio.CancelledError:
        conn.sc_quiet_until = 0
        if moved:   # 다음 동작에 밀려 중간에 끊기면 고개가 돌아간 채 남지 않게 정면으로
            try:
                await _tool(conn, "self.robot.set_head_angles", {"speed": 500, "pitch": 0, "yaw": 0})
            except Exception:
                pass
        raise
    except Exception as e:
        conn.sc_quiet_until = 0
        _say(f"몸 움직이기 건너뜀: {type(e).__name__}: {e}")


def _start(session_id, coro_factory):
    conn = _conns.get(session_id)
    loop = getattr(conn, "loop", None)
    if conn is None or loop is None:
        return False

    async def runner():
        old = _tasks.get(session_id)
        if old is not None and not old.done():
            old.cancel()
        task = asyncio.current_task()
        _tasks[session_id] = task
        await coro_factory(conn)

    asyncio.run_coroutine_threadsafe(runner(), loop)
    return True


def _boundary(conn, prev_text):
    """답 안의 문장 사이(다음 문장이 시작될 때) 작게 한 번. 사람도 구절 끝마다가 아니라 가끔, 고르지 않게 끄덕인다
    (확실한 구절 끝의 30~40%, Ishi 외 2014). 물음 뒤에는 살짝 갸웃. 마지막 문장 끝에는 오지 않는다(다음 문장이 없으므로)."""
    c = _cfg["boundary"]
    if not c or not _cfg["motion_on"] or random.random() > float(c.get("chance", 0)):
        return
    if time.time() - getattr(conn, "sc_gesture_at", 0) < float(c.get("min_gap", 4)):
        return
    sid = getattr(conn, "session_id", None)
    old = _tasks.get(sid)
    if old is not None and not old.done():
        return   # 감정 동작이 아직 도는 중
    name = c.get("question_motion") if prev_text.rstrip().endswith("?") else c.get("motion")
    steps = _cfg["motions"].get(name) or ()
    if steps:
        conn.sc_gesture_at = time.time()
        _start(sid, lambda conn: _play(conn, None, "", steps, None, True, name, why="문장 사이"))


def emote(session_id, emoji=None, item=None, now=False, keep=False):
    """이모지(설정의 emotions 키) 또는 설정 항목(item: {emotion, motion, led})으로 표정·동작·빛을 낸다.
    now: 말하는 중이어도 표정을 바로 바꾼다(사람 말이 끝난 순간의 첫 반응)."""
    item = item if item is not None else _cfg["emotions"].get(emoji)
    if not item:
        return False
    steps = _cfg["motions"].get(item.get("motion")) or ()
    why = "요청" if keep else ("생각" if now else "답 시작")
    return _start(session_id, lambda conn: _play(conn, item.get("emotion"), emoji or "", steps, item.get("led"), now,
                                                 item.get("motion"), keep=keep, why=why if steps else ""))


_last_think = [None]


def thinking(session_id, said=None):
    """사람 말이 끝난 순간의 첫 반응. 받아쓴 글이 reactions 에 맞으면 그 표정, 아니면 thinking 목록에서
    직전과 다른 것 하나(맞장구마다 같은 동작이 나오면 단조롭다)."""
    item = _first_match(_cfg["reactions"], said, negatable=True)
    if item is None:
        pool = _cfg["thinking"]
        if isinstance(pool, dict):
            pool = [pool]
        pool = [p for p in (pool or []) if p]
        if not pool:
            return False
        choices = [p for p in pool if p is not _last_think[0]] or pool
        item = random.choice(choices)
        _last_think[0] = item
    return emote(session_id, item=item, now=True)


# 소리 시험: 말하는 동안 움직이면 소리가 끊기는 원인을 가린다. 같은 글을 읽으며 조건만 바꾼다.
# 1 아무것도 안 함(기준) 2 고개 명령만, 각도 0(실제로 안 움직임) 3 작고 느리게 4 지금 크기 5 불빛 효과만
SOUND_TEST_TEXT = ("소리 시험을 시작할게요. 지금부터 같은 글을 천천히 읽어 볼게요. "
                   "오늘 아침에는 하늘이 맑고 바람이 조금 불었어요. 길가의 나무들은 벌써 노랗게 물들었고요. "
                   "따뜻한 차 한 잔을 마시면서 하루 계획을 세워 보면 좋겠어요. "
                   "제 소리가 중간에 끊기거나 늘어지면 알려 주세요. 소리 시험을 마칠게요.")
SOUND_TESTS = {1: "기준(움직임·불빛 없음)", 2: "고개 명령만(각도 0)", 3: "작고 느리게(10도, 속도 200)",
               4: "지금 크기(40도, 속도 700)", 5: "불빛 효과만"}


async def _sound_test(conn, n):
    waited = 0.0
    while not getattr(conn, "client_is_speaking", False) and waited < 10:
        await asyncio.sleep(0.1)
        waited += 0.1
    _say(f"소리 시험 {n} 시작: {SOUND_TESTS[n]}")
    t0, sent, up, ticks = time.time(), 0, False, 0
    try:
        while getattr(conn, "client_is_speaking", False) and time.time() - t0 < 40:
            if n == 2:
                await _tool(conn, "self.robot.set_head_angles", {"speed": 200, "pitch": 0, "yaw": 0})
            elif n in (3, 4):
                up = not up
                angle, speed = (10, 200) if n == 3 else (40, 700)
                await _tool(conn, "self.robot.set_head_angles", {"speed": speed, "pitch": angle if up else 0})
            elif n == 5 and ticks % 3 == 0:
                await _tool(conn, "self.robot.led_effect", {"effect": "pulse", "red": 160, "green": 60, "blue": 20,
                                                            "ms": 1500})
            if n in (2, 3, 4) or (n == 5 and ticks % 3 == 0):
                sent += 1
            ticks += 1
            await asyncio.sleep(0.5)   # 평소 끄덕임과 같은 간격(0.45초 안팎)
    finally:
        if n in (3, 4) and up:
            await _tool(conn, "self.robot.set_head_angles", {"speed": 200, "pitch": 0})
        _say(f"소리 시험 {n} 끝: {time.time() - t0:.1f}초, 명령 {sent}번")


def sound_test(session_id, n):
    return _start(session_id, lambda conn: _sound_test(conn, n))


def dance(session_id):
    return emote(session_id, item=_cfg["dance"], keep=True) if _cfg["dance"] else False


async def _look_ahead_and_shoot(conn, question, timeout):
    """도는 동작을 멈추고 고개를 정면으로 둔 뒤 로봇 카메라로 찍어 설명을 받는다(로봇이 서버 /mcp/vision/explain 에 올림)."""
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    from core.utils.util import sanitize_tool_name
    old = _tasks.get(getattr(conn, "session_id", None))
    if old is not None and not old.done():
        old.cancel()
    await _tool(conn, "self.robot.set_head_angles", {"speed": 500, "pitch": 0, "yaw": 0})
    await asyncio.sleep(0.6)   # 고개가 멈춘 뒤 찍는다(흔들린 사진 방지)
    name = sanitize_tool_name("self.camera.take_photo")
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(name):
        raise LookupError("카메라 도구 없음")
    return await call_mcp_tool(conn, client, name, json.dumps({"question": question}), timeout=timeout)


def take_photo(session_id, question, timeout=25):
    """두뇌 줄(다른 스레드)에서 부른다. 로봇 답(JSON 글)을 돌려준다. 실패하면 예외."""
    conn = _conns.get(session_id)
    loop = getattr(conn, "loop", None)
    if conn is None or loop is None:
        raise LookupError("연결 없음")
    fut = asyncio.run_coroutine_threadsafe(_look_ahead_and_shoot(conn, question, timeout), loop)
    return fut.result(timeout + 3)


def is_remote(session_id):
    """외부 네트워크에서 들어온 연결인가. 내부망에서도 같은 공개 주소로 접속할 수 있으므로 머리글 유무가 아니라
    원래 주소로 본다: 내부망에서 오면 사설 주소(리버스 프록시가 본 주소), 외부에서 오면 공인 주소다."""
    import ipaddress
    conn = _conns.get(session_id)
    h = getattr(conn, "headers", None) or {}
    ip = (h.get("cf-connecting-ip") or h.get("x-real-ip") or (h.get("x-forwarded-for") or "").split(",")[0]).strip()
    if not ip:
        return False
    try:
        return not ipaddress.ip_address(ip).is_private
    except ValueError:
        return True


def is_speaking(session_id):
    conn = _conns.get(session_id)
    return bool(getattr(conn, "client_is_speaking", False))


# ---- 사진 설명, 대화 연결로 받기(사진 도구 self.camera.snapshot 이 있는 펌웨어) ----
# 로봇이 사진을 따로 올리지 않고(새 보안 연결을 맺는 시간을 아낀다) 이 대화 연결의 MCP 답으로 돌려준다.
# 설명 모델은 서버 설정 VLLM에서 고른다.
SNAPSHOT_TOOL = "self.camera.snapshot"


def _trim_photo_logs():
    """사진(base64)이 서버 기록에 남지 않게 한다. xiaozhi는 받은 MCP 메시지를 통째로 INFO로 적는다.
    사진은 파일·기록으로 남기지 않는다."""
    import re
    from loguru import logger as _lg
    pat = re.compile(r"[A-Za-z0-9+/]{400,}={0,2}")

    def patcher(record):
        msg = record["message"]
        if len(msg) > 1500 and pat.search(msg):
            record["message"] = pat.sub(lambda m: f"<사진 자료 {len(m.group(0))}자 생략>", msg)
    _lg.configure(patcher=patcher)


try:
    _trim_photo_logs()
except Exception:   # 기록 다듬기가 안 돼도 서버는 돈다
    pass


def has_snapshot(session_id):
    from core.utils.util import sanitize_tool_name
    conn = _conns.get(session_id)
    client = getattr(conn, "mcp_client", None)
    return bool(client is not None and client.has_tool(sanitize_tool_name(SNAPSHOT_TOOL)))


async def _call_tool_raw(conn, client, name, args, timeout):
    """call_mcp_tool과 같되, 답을 글로 바꾸거나 통째로 기록하지 않고 받은 그대로 돌려준다(사진이 든 답)."""
    from core.providers.tools.device_mcp.mcp_handler import send_mcp_message
    tid = await client.get_next_id()
    fut = asyncio.get_running_loop().create_future()
    await client.register_call_result_future(tid, fut)
    actual = client.name_mapping.get(name, name)
    await send_mcp_message(conn, {"jsonrpc": "2.0", "id": tid, "method": "tools/call",
                                  "params": {"name": actual, "arguments": args}})
    try:
        return await asyncio.wait_for(fut, timeout)
    except BaseException:
        await client.cleanup_call_result(tid)
        raise


async def _look_ahead_and_snap(conn, timeout):
    from core.utils.util import sanitize_tool_name
    old = _tasks.get(getattr(conn, "session_id", None))
    if old is not None and not old.done():
        old.cancel()
    await _tool(conn, "self.robot.set_head_angles", {"speed": 500, "pitch": 0, "yaw": 0})
    await asyncio.sleep(0.6)   # 고개가 멈춘 뒤 찍는다(흔들린 사진 방지)
    name = sanitize_tool_name(SNAPSHOT_TOOL)
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(name):
        raise LookupError("사진 돌려주기 도구 없음")
    raw = await _call_tool_raw(conn, client, name, {}, timeout)
    if not isinstance(raw, dict) or raw.get("isError"):
        raise RuntimeError(f"찍기 실패: {str(raw)[:120]}")
    item = (raw.get("content") or [{}])[0]
    img = item.get("image")
    if isinstance(img, str):
        img = json.loads(img)
    data = (img or {}).get("data")
    if not data:
        raise RuntimeError("사진 자료 없음")
    return data


def snapshot(session_id, timeout=25):
    """두뇌 줄(다른 스레드)에서 부른다. 사진 JPEG의 base64를 돌려준다. 도구가 없으면 LookupError."""
    conn = _conns.get(session_id)
    loop = getattr(conn, "loop", None)
    if conn is None or loop is None:
        raise LookupError("연결 없음")
    fut = asyncio.run_coroutine_threadsafe(_look_ahead_and_snap(conn, timeout), loop)
    return fut.result(timeout + 3)


def explain_photo(session_id, question, b64):
    """서버 설정의 VLLM으로 사진을 설명한다. 공식 사진 처리기와 같은 고르기 방식."""
    from core.utils.vllm import create_instance
    conn = _conns.get(session_id)
    cfg = getattr(conn, "config", None) or {}
    sel = (cfg.get("selected_module") or {}).get("VLLM")
    if not sel:
        raise LookupError("VLLM 설정 없음")
    vcfg = cfg["VLLM"][sel]
    return create_instance(vcfg.get("type", sel), vcfg).response(question, b64)


# ---- 말로 볼륨 바꾸기(custom/stackchan/volume.py) ----
async def _volume(conn, op, value):
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    from core.utils.util import sanitize_tool_name
    client = getattr(conn, "mcp_client", None)
    set_name = sanitize_tool_name("self.audio_speaker.set_volume")
    if client is None or not client.has_tool(set_name):
        raise LookupError("볼륨 도구 없음")
    current = None
    if op in ("add", "get"):
        raw = await call_mcp_tool(conn, client, sanitize_tool_name("self.get_device_status"), "{}", timeout=5)
        current = int(json.loads(raw)["audio_speaker"]["volume"])
        if op == "get":
            return current, current
        value = current + value
    from core.stackchan import volume as _v
    target = _v.clamp(value)
    await call_mcp_tool(conn, client, set_name, json.dumps({"volume": target}), timeout=5)
    return current, target


def set_volume(session_id, op, value):
    """두뇌 줄(다른 스레드)에서 부른다. (이전 값 또는 None, 새 값)을 돌려준다."""
    conn = _conns.get(session_id)
    loop = getattr(conn, "loop", None)
    if conn is None or loop is None:
        raise LookupError("연결 없음")
    return asyncio.run_coroutine_threadsafe(_volume(conn, op, value), loop).result(12)

