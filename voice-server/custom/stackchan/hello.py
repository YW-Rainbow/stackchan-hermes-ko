"""첫 인사(hello) 처리에 스택찬 쪽 일을 더한다. 서버 원본 파일은 고치지 않고 hello 처리 함수 하나만 감싼다.

1. 연결을 body.py 에 적어 둔다(표정·고개를 서버에서 움직일 때 쓴다). devstat.py 로 로봇 상태 기록을 시작한다.
2. glyph_push: 로봇이 알린 글꼴(text_font)을 받아 두고, 이 연결로 나가는 글 메시지에
   로봇 글꼴에 없는 글자 모양을 붙인다(glyphs.py). 원본은 text_font 를 버리므로 여기서 받아 둔다.
3. (선택) 응답의 sample_rate 를 서버가 실제로 보내는 값(24000)으로 바꾼다. 원본은 로봇이 보낸 마이크 값(16000)을
   그대로 돌려준다. 바꾸면 소리 끊김이 더 심해질 수 있어 기본은 끈다(announce_rate=False).
"""

_state = {"installed": False, "announce_rate": False, "glyphs": None, "log": None}


def _say(text):
    if _state["log"]:
        _state["log"](text)


def _wrap_send(conn, capability):
    glyphs = _state["glyphs"]
    ws = getattr(conn, "websocket", None)
    if glyphs is None or ws is None or getattr(ws, "_sc_glyphs", False):
        return
    orig_send = ws.send

    async def send(data, *args, **kwargs):
        if isinstance(data, str):
            try:
                data = glyphs.attach_to_json(data, capability)
            except Exception as e:   # 글자 붙이기가 실패해도 글은 그대로 보낸다
                _say(f"글자 모양 붙이기 건너뜀: {type(e).__name__}")
        return await orig_send(data, *args, **kwargs)

    try:
        ws.send = send
        ws._sc_glyphs = True
    except AttributeError:
        _say("글자 모양 보내기: 이 연결에는 붙일 수 없음")


def install(announce_rate=False, glyph_module=None, log=None):
    """여러 번 불러도 한 번만 감싼다(설정 값은 매번 갱신). 서버 구조가 다르면 손대지 않고 False."""
    _state["announce_rate"] = bool(announce_rate)
    _state["glyphs"] = glyph_module
    _state["log"] = log
    if _state["installed"]:
        return True
    try:
        from core.handle.textHandler import helloMessageHandler as handler
    except ImportError:
        return False
    original = getattr(handler, "handleHelloMessage", None)
    if original is None:
        return False
    try:
        from core.stackchan import body
    except ImportError:
        body = None
    try:
        from core.stackchan import devstat   # 로봇 Wi-Fi 신호·왕복 시간 기록(끊김 원인 찾기)
    except ImportError:
        devstat = None

    async def wrapped(conn, msg_json):
        if isinstance(msg_json, dict):
            if body is not None:
                body.register(conn)
            if devstat is not None:
                devstat.start(conn, log=_state["log"])
            features = msg_json.get("features") or {}
            if features.get("glyph_push") and msg_json.get("text_font"):
                _wrap_send(conn, {"features": features, "text_font": msg_json.get("text_font")})
            params = msg_json.get("audio_params")
            rate = getattr(conn, "sample_rate", None)
            if _state["announce_rate"] and isinstance(params, dict) and rate and params.get("sample_rate") != rate:
                msg_json = dict(msg_json)
                msg_json["audio_params"] = dict(params, sample_rate=rate)
        return await original(conn, msg_json)

    handler.handleHelloMessage = wrapped
    _state["installed"] = True
    return True
