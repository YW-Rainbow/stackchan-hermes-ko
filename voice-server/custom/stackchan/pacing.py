"""소리 보내는 박자: 쉬었다가 다시 보낼 때 앞서 보내 두는 여유를 되살린다.

xiaozhi 서버는 답의 첫 프레임 몇 개(약 0.3초)를 한꺼번에 보내 로봇에 여유를 준 뒤 실제 속도로 보낸다.
그런데 보낼 소리가 잠깐 끊겼다가(맞장구 뒤 본론을 기다리는 동안) 다시 이어지면 그 여유 없이 실제 속도로만 보낸다.
그러면 Wi-Fi가 조금만 늦어도 로봇에서 소리가 끊긴다. 맞장구를 먼저 내보내는 우리 구성에서는 본론이 늘 이 경우다.

여기서는 다시 이어질 때 쉰 시간만큼(최대 lead_ms) 앞당겨 보내 여유를 처음과 같게 맞춘다.
쉰 시간보다 많이 앞당기지 않으므로 문장이 여러 개 이어져도 로봇 쪽에 소리가 쌓이지 않는다.
서버 원본 파일은 고치지 않고, 원본 박자 조절기의 두 함수만 감싼다. 값은 설정에서만 정한다.
"""
import time

_state = {"lead_ms": 0.0, "installed": False}


def install(lead_ms):
    """lead_ms가 0이면 원본 그대로 동작한다. 여러 번 불러도 한 번만 감싼다."""
    _state["lead_ms"] = max(0.0, float(lead_ms or 0))
    if _state["installed"]:
        return True
    try:
        from core.utils.audioRateController import AudioRateController as Controller
    except ImportError:
        return False
    needed = ("add_audio", "add_message", "queue", "play_position", "start_timestamp",
              "_last_queue_empty_time", "interval_ms")
    probe = Controller()
    if not all(hasattr(probe, name) for name in needed):
        return False   # 서버 판이 바뀌어 구조가 다르면 손대지 않는다

    def wrap(original):
        def wrapped(self, item):
            lead = _state["lead_ms"]
            idle_ms = 0.0
            if lead > 0 and len(self.queue) == 0 and self.play_position > 0:
                idle_ms = (time.monotonic() - self._last_queue_empty_time) * 1000
            original(self, item)
            # 원본은 interval_ms 이상 쉬었으면 기준 시각을 '지금'으로 다시 잡는다. 그때만 앞당긴다.
            if idle_ms >= self.interval_ms and self.start_timestamp is not None:
                self.start_timestamp -= min(lead, idle_ms) / 1000
        return wrapped

    Controller.add_audio = wrap(Controller.add_audio)
    Controller.add_message = wrap(Controller.add_message)
    _state["installed"] = True
    return True


_gap = {"ms": 0.0, "installed": False}


def install_start_gap(ms):
    """말 시작 알림(tts start) 뒤 ms 만큼 쉬었다가 소리를 보낸다. 0이면 원본 그대로.

    로봇은 tts start 를 받으면 '말하는 중'으로 바꾸면서 받아 둔 소리를 모두 비운다(공식 펌웨어
    application.cc 의 kDeviceStateSpeaking → AudioService::ResetDecoder). 서버가 start 직후 바로 소리를 보내면
    그 사이에 도착한 앞부분이 지워져 '어디 보자'가 '자'로만 들린다. 로봇이 상태를 바꿀 틈을 준다.
    """
    import asyncio
    _gap["ms"] = max(0.0, float(ms or 0))
    if _gap["installed"]:
        return True
    try:
        from core.handle import sendAudioHandle as mod
    except ImportError:
        return False
    original = getattr(mod, "send_tts_message", None)
    if original is None:
        return False

    async def wrapped(conn, state, text=None):
        result = await original(conn, state, text)
        if state == "start" and _gap["ms"] > 0:
            await asyncio.sleep(_gap["ms"] / 1000)
        return result

    mod.send_tts_message = wrapped   # send_stt_message 가 이 이름으로 부르므로 여기만 바꾸면 된다
    _gap["installed"] = True
    return True


def set_prebuffer(ms, frame_ms=60):
    """답 첫머리에 한꺼번에 보내 두는 소리 길이(원본 PRE_BUFFER_COUNT=5, 약 0.3초).
    모바일 데이터처럼 왕복 시간이 들쭉날쭉한 경로에서는 0.3초 여유로는 소리가 끊긴다.
    로봇은 1.2초(MAX_DECODE_PACKETS_IN_QUEUE)까지만 쌓고 넘치면 버리므로 1.1초 안으로 막는다."""
    try:
        from core.handle import sendAudioHandle
    except ImportError:
        return False
    if not hasattr(sendAudioHandle, "PRE_BUFFER_COUNT"):
        return False
    frames = max(1, min(int(float(ms) / frame_ms), int(1100 / frame_ms)))
    sendAudioHandle.PRE_BUFFER_COUNT = frames
    return frames


def install_send_watch(log, frame_ms=60):
    """서버 쪽 '소리 바닥' 기록: 로봇에 쌓였을 소리(보낸 길이 - 흐른 시간)를 어림해, 다음 조각이 오기 전에 바닥났으면 남긴다.
    이 기록이 있는 끊김은 서버·합성이 늦은 것이고, 없는데 끊겼으면 네트워크나 로봇 쪽이다."""
    try:
        from core.handle import sendAudioHandle as mod
    except ImportError:
        return False
    original = getattr(mod, "_do_send_audio", None)
    if original is None or getattr(original, "_sc_watch", False):
        return original is not None

    async def watched(conn, opus_packet, flow_control):
        now = time.monotonic()
        st = getattr(conn, "_sc_buf", None)
        if st is None or now - st["t"] > 3.0:   # 새 대답(3초 넘게 안 보냈으면 새로 센다)
            st = conn._sc_buf = {"t": now, "level": 0.0, "n": 0}
        else:
            level = st["level"] - (now - st["t"]) * 1000
            if level < 0 and st["n"] > 0:
                log(f"소리 바닥(서버 쪽): {int(-level)}ms 비었음, {st['n']}번째 조각 뒤, 문장 {flow_control.get('packet_count', 0)}번째 조각")
            st["level"], st["t"] = max(0.0, level), now
        st["level"] += frame_ms
        st["n"] += 1
        return await original(conn, opus_packet, flow_control)

    watched._sc_watch = True
    mod._do_send_audio = watched
    return True
