"""로봇 상태 기록: 끊김 원인을 가리려고 접속 중인 로봇의 Wi-Fi 신호·배터리와 왕복 시간을 서버 기록에 남긴다.

- 로봇이 원래 가진 MCP 도구 self.get_device_status 를 서버가 부른다(두뇌를 거치지 않는다).
- 접속 직후 한 번, 그 뒤 INTERVAL 초마다 한 번. 응답이 오기까지 걸린 시간(왕복)도 함께 적어
  Wi-Fi가 순간 느려지는지 볼 수 있게 한다.
- 무엇이든 실패하면 조용히 넘어간다(대화에는 영향이 없다).
"""
import asyncio
import json
import time

INTERVAL = 60   # 상태 조회도 로봇에는 일이므로 너무 자주 묻지 않는다
# 진단 도구가 있는 펌웨어에서 쓰는 도구(이름은 STATUS_TOOL, 설정 robot_status_tool 로 바꾼다)의 앱 상태 번호(xiaozhi device_state.h)
STATUS_TOOL = ["self.robot.status"]
STATES = ["모름", "시작", "Wi-Fi 설정", "대기", "연결 중", "듣기", "말하기", "알림", "업데이트", "활성화", "소리 시험", "오류"]
_log = [None]


def _say(text):
    if _log[0]:
        _log[0](text)


def set_status_tool(name):
    """펌웨어 진단 도구 이름을 바꾼다(설정 LLM 칸 robot_status_tool)."""
    if name:
        STATUS_TOOL[0] = str(name)


def start(conn, log=None):
    if log:
        _log[0] = log
    if getattr(conn, "_sc_devstat", False):
        return
    conn._sc_devstat = True
    try:
        asyncio.get_running_loop().create_task(_run(conn))
    except RuntimeError:
        pass


def _summary(text, ms):
    try:
        d = json.loads(text)
    except Exception:
        return f"로봇 상태: 왕복 {ms}ms, 응답 {str(text)[:80]}"
    net = d.get("network") or {}
    bat = d.get("battery") or {}
    spk = d.get("audio_speaker") or {}
    parts = [f"왕복 {ms}ms", f"신호 {net.get('signal', '-')}", f"Wi-Fi {net.get('ssid', '-')}"]
    if bat:
        parts.append(f"배터리 {bat.get('level', '-')}%{' 충전 중' if bat.get('charging') else ''}")
    if spk:
        parts.append(f"볼륨 {spk.get('volume', '-')}")
    return "로봇 상태: " + ", ".join(parts)


def _inside_summary(text):
    """터치·불빛이 멈췄을 때 어디가 멈췄는지 가리려는 기록(예: 초록불이 남은 채 터치가 먹지 않을 때)."""
    d = json.loads(text)
    app = d.get("app", 0)
    state = STATES[app] if 0 <= app < len(STATES) else str(app)
    ago = lambda ms: "-" if ms is None or ms < 0 else f"{ms / 1000:.1f}초 전"
    return (f"로봇 속: 상태 {state}, 준비 {d.get('ready')}, 대기 표시 {d.get('idle')}, 잠 {d.get('sleep')}, "
            f"불빛 {d.get('light')}{' 효과 중' if d.get('fx') else ''}, 마지막 터치 {ago(d.get('touch_ago'))}"
            f"(터치 {d.get('touches')}·대화 전환 {d.get('toggles')}), 화면 타이머 {ago(d.get('tick_ago'))}")


async def _inside(conn, call_mcp_tool, name):
    client = getattr(conn, "mcp_client", None)
    if client is None or not client.has_tool(name):
        return   # 진단 도구가 없는 펌웨어
    t = time.monotonic()
    try:
        text = await call_mcp_tool(conn, client, name, "{}", timeout=5)
        _say(_inside_summary(text))
    except Exception as e:
        _say(f"로봇 속: 응답 없음({type(e).__name__}, {int((time.monotonic() - t) * 1000)}ms)")


async def _run(conn):
    from core.providers.tools.device_mcp.mcp_handler import call_mcp_tool
    from core.utils.util import sanitize_tool_name
    name = sanitize_tool_name("self.get_device_status")   # 서버가 바꿔 적어 둔 이름으로 찾는다
    for _ in range(30):   # 접속 직후 로봇이 도구 목록을 보낼 때까지 최대 15초 기다린다
        client = getattr(conn, "mcp_client", None)
        if client is not None and client.has_tool(name):
            break
        await asyncio.sleep(0.5)
    else:
        _say("로봇 상태: 도구 목록이 오지 않아 기록하지 못함(접속 직후 15초)")
        return
    while not getattr(conn, "stop_event", None) or not conn.stop_event.is_set():
        ws = getattr(conn, "websocket", None)
        if ws is None or getattr(ws, "closed", False) or getattr(ws, "state", None) in (2, 3):
            return
        if getattr(conn, "client_is_speaking", False) or time.time() < getattr(conn, "sc_quiet_until", 0):
            await asyncio.sleep(2)   # 말하거나 움직이는 중에는 로봇에 일을 더 주지 않는다
            continue
        t = time.monotonic()
        try:
            text = await call_mcp_tool(conn, conn.mcp_client, name, "{}", timeout=5)
            _say(_summary(text, int((time.monotonic() - t) * 1000)))
        except Exception as e:
            _say(f"로봇 상태: 응답 없음({type(e).__name__}, {int((time.monotonic() - t) * 1000)}ms)")
        await _inside(conn, call_mcp_tool, sanitize_tool_name(STATUS_TOOL[0]))
        await asyncio.sleep(INTERVAL)
