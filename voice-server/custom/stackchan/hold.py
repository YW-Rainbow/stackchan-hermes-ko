"""말하다 '음…' 하고 쉬면 그 앞 조각을 답하지 않고 들고 있다가, 이어지는 말 앞에 붙인다.

VAD 는 0.5초 조용하면 말이 끝났다고 본다. '그래 오늘… 음…' 처럼 생각하며 쉬면 '그래 오늘'만 받아써져
로봇이 답하거나(목소리 확인이 안 되면) '다시 말씀해 주세요'라고 한다. 끝 판단 시간을 늘리면
모든 대답이 늦어지므로, 덜 끝난 조각만 골라 기다린다. 빈 글을 돌려주면 서버는 답하지 않고 로봇은 계속 듣는다.
"""
import re
import time

try:  # '볼륨 3.'처럼 짧아도 다 끝난 명령은 기다리지 않는다
    from core.stackchan import volume as _volume
except ImportError:
    _volume = None
try:  # '스택찬 예시곡.'처럼 짧은 공연 말도 기다리지 않는다
    from core.stackchan import show as _show
except ImportError:
    _show = None

_cfg = {"tail_max_chars": 12, "release_s": 2.5, "max_wait_s": 6.0, "max_chars": 4, "ok_short": [], "tails": [], "particles": []}
_held = {}   # session_id -> (글, 시각)


def configure(config):
    config = config or {}
    _cfg["max_wait_s"] = float(config.get("max_wait_s", 6))
    _cfg["release_s"] = float(config.get("release_s", 2.5) or 0)
    _cfg["tail_max_chars"] = int(config.get("tail_max_chars", 12) or 0)
    _cfg["max_chars"] = int(config.get("max_chars", 4))
    _cfg["ok_short"] = [_core(w) for w in config.get("ok_short") or []]
    _cfg["tails"] = [_core(w) for w in config.get("tails") or []]
    _cfg["particles"] = [_core(w) for w in config.get("particles") or []]
    _cfg["answer_s"] = float(config.get("answer_s", 30) or 0)


_asked = {}   # session_id -> 로봇 답이 물음표로 끝난 시각


def note_reply(session_id, text):
    """로봇 답이 끝나면 부른다. 물음으로 끝났으면 이어지는 짧은 말을 그 대답으로 본다."""
    # '어느 지역 날씨를 알려드릴까요? 도시나 동네 이름을 말씀해 주세요'처럼 물음 뒤에 부탁이 붙기도 한다
    tail = (text or "").strip()[-80:]
    if "?" in tail or re.search(r"(주세요|주시겠어요|할까요|일까요|드릴까요)\W*$", tail):
        if len(_asked) > 500:
            _asked.clear()
        _asked[session_id] = time.time()
    else:
        _asked.pop(session_id, None)


def asked_recently(session_id):
    """로봇이 방금(answer_s 안) 물었는가."""
    return bool(_cfg.get("answer_s")) and time.time() - _asked.get(session_id, 0) < _cfg["answer_s"]


def _core(text):
    return re.sub(r"[\W_]+", "", text or "")


# 대화 박자(barge.rhythm_enabled, realtime 만): 짧아도 분명한 물음·부탁으로 끝난 말('몇 살이냐', '몇 시야.')은 다 끝난 말이다.
# 머뭇거림(tails)·조사(particles)를 먼저 보므로 '그런데'·'내가'·'오늘은'은 그대로 기다린다.
# 이름씨와 끝 글자가 겹치는 끝맺음('어'·'아'·'해'·'네'·'요': 영어·단어·아시아·올해·동네·필요)은 물음말('몇'·'뭐'·'어디' 등)이
# 있을 때만 끝난 말로 본다. '까'·'래'는 앞 글자에 ㄹ 받침이 있을 때만('할까'·'갈래', '아까'·'노래'는 기다린다).
_CLEAR = ("야", "냐", "죠", "줘", "봐", "세요", "까요", "나요", "어요", "아요", "해요", "예요", "에요", "줘요", "봐요", "래요")
_WITH_Q = ("어", "아", "요", "지", "니", "해", "래", "까")
_QWORDS = ("뭐", "몇", "언제", "어디", "누구", "누가", "왜", "어떻게", "무슨", "얼마", "어느")
_STILL = {"있지", "있잖아", "있자나", "저기요", "근데요", "그런데요", "그러니까요", "올해", "아까", "영어", "한국어", "단어",
          "분야", "이야", "아야"}


def _rieul_before(word):
    """마지막 글자 앞 글자에 ㄹ 받침이 있는가('할까', '갈래')."""
    if len(word) < 2 or not "가" <= word[-2] <= "힣":
        return False
    return (ord(word[-2]) - 0xAC00) % 28 == 8


def complete_short(text):
    """짧은 말이 분명한 물음·부탁으로 끝났는가(마지막 낱말 두 글자 이상)."""
    words = [_core(w) for w in (text or "").split() if _core(w)]
    last = words[-1] if words else _core(text)
    if len(last) < 2 or last in _STILL:
        return False
    if last.endswith(_CLEAR) or (last.endswith(("까", "래")) and _rieul_before(last)):
        return True
    return last.endswith(_WITH_Q) and any(q in _core(text) for q in _QWORDS)


def unfinished(text, done_check=False):
    """덜 끝난 조각인가: 마지막 낱말이 머뭇거리는 말이거나 조사로 끝나거나, 아주 짧은데 짧은 대답 목록에 없다.
    머뭇거림은 낱말 단위로 본다('알겠어'의 끝 '어'를 머뭇거림 '어'로 보지 않게).
    done_check(대화 박자 켜짐): 짧아도 문장 끝맺음으로 끝났으면 기다리지 않는다(complete_short)."""
    core = _core(text)
    if not core or (text or "").rstrip().endswith("?"):
        return False   # 물음표가 붙으면 받아쓰기가 끝난 물음으로 본 것('어디 가?')
    words = [_core(w) for w in (text or "").split() if _core(w)]
    last = words[-1] if words else core
    # 한 글자 머뭇거림('어'·'아'·'음')은 아주 짧은 말에서만: '나왔 어'처럼 받아쓰기가 말끝을 띄어 쓰면
    # 다 끝난 말을 붙잡고 기다리게 된다
    limit = 5 if len(last) == 1 else _cfg["tail_max_chars"]
    if last in _cfg["tails"] and (not limit or len(core) <= limit):
        return True   # 긴 문장 끝 '같 아'(받아쓰기 띄어쓰기)를 머뭇거림 '아'로 보지 않게 짧은 말에서만
    if len(last) >= 2 and any(last.endswith(p) for p in _cfg["particles"]):
        return True   # '내가', '조금 천천히 말을' 처럼 조사로 끝나면 말이 이어진다
    if done_check and complete_short(text):
        return False
    return len(core) <= _cfg["max_chars"] and core not in _cfg["ok_short"]


def unfinished_tail(text):
    """짧은 대답이어도 머뭇거림('음', '그')·조사로 끝나면 덜 끝난 말이다."""
    words = [_core(w) for w in (text or "").split() if _core(w)]
    last = words[-1] if words else _core(text)
    return last in _cfg["tails"] or (len(last) >= 2 and any(last.endswith(p) for p in _cfg["particles"]))


def held(session_id):
    """지금 들고 있는 (글, 시각) 또는 None."""
    return _held.get(session_id)


def release(session_id, item):
    """들고 있는 것이 item 그대로면 내려놓고 글을 돌려준다(그사이 이어 붙었으면 None)."""
    if _held.get(session_id) is item:
        _held.pop(session_id, None)
        return item[0]
    return None


def take(session_id, text, done_check=False, max_age=None):
    """(답할 글, 기록할 말). 답할 글이 빈 글이면 들고 기다린다. done_check 는 unfinished 에 넘긴다(대화 박자).
    max_age: 들고 있는 조각에 이어 붙일 최대 나이(초, 기본 max_wait_s). 대화 박자는 받아쓰는 동안 조금 더 늘린다."""
    now = time.time()
    prev = _held.pop(session_id, None)
    if prev and now - prev[1] > (_cfg["max_wait_s"] if max_age is None else max_age):
        prev = None
    joined = f"{prev[0].rstrip(' .')} {text}".strip() if prev else text
    if _volume is not None and _volume.parse(joined, session_id):
        return joined, (f"이어 붙임: '{joined}'" if prev else "이어 듣기 안 함: 볼륨 말")
    if _show is not None and _show.parse(joined, session_id):
        return joined, (f"이어 붙임: '{joined}'" if prev else "이어 듣기 안 함: 공연 말")
    if not prev and asked_recently(session_id) and not unfinished_tail(joined):
        # 로봇이 '어느 지역요?'처럼 방금 물었으면 '서울' 같은 짧은 말은 대답이다: 기다리지 않는다
        return joined, "이어 듣기 안 함: 로봇 물음에 대한 대답"
    if unfinished(joined, done_check) and not (prev and len(_core(joined)) > _cfg["max_chars"] * 3):
        _held[session_id] = (joined, now)
        return "", f"이어 듣기: '{joined}' 들고 기다림"
    return joined, (f"이어 붙임: '{joined}'" if prev else "")
