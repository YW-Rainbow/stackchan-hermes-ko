"""말로 볼륨 바꾸기: "볼륨 3", "볼륨 70퍼센트", "소리 좀 줄여".

두뇌를 거치지 않고 서버가 로봇의 공식 MCP 도구 self.audio_speaker.set_volume(0~100)을 바로 부른다.
- 0~10은 단계(3 → 30%), 11~100은 퍼센트로 본다. 설정 화면도 0~100%(5% 간격)라 값이 그대로 보인다.
- 로봇은 이 값을 저장해 다시 켜도 유지된다(xiaozhi AudioCodec::SetOutputVolume → NVS). 재부팅하지 않는다.
- 너무 작아 답이 안 들리는 일이 없게 MIN_PERCENT 아래로는 내리지 않는다.
"""
import re
import time

MIN_PERCENT = 10
STEP = 10

_KO_NUM = {"영": 0, "공": 0, "일": 1, "하나": 1, "한": 1, "이": 2, "둘": 2, "두": 2, "삼": 3, "셋": 3, "세": 3,
           "사": 4, "넷": 4, "네": 4, "오": 5, "다섯": 5, "육": 6, "여섯": 6, "칠": 7, "일곱": 7,
           "팔": 8, "여덟": 8, "구": 9, "아홉": 9, "십": 10, "열": 10,
           "치": 7}   # '볼륨치.': 받아쓰기가 '칠'을 '치'로 적기도 한다. 볼륨 바로 뒤 숫자 자리에서만 본다
_DIGIT = {"일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9}
_SINO = r"백|[이삼사오육칠팔구]?십[일이삼사오육칠팔구]?"


def _ko_number(word):
    """'십'→10, '삼십'→30, '삼십오'→35, '백'→100, '셋'→3."""
    if word == "백":
        return 100
    if "십" in word:
        head, _, tail = word.partition("십")
        return _DIGIT.get(head, 1) * 10 + _DIGIT.get(tail, 0)
    return _KO_NUM.get(word)


_SUBJECT = r"(?:볼륨|음량|소리크기|스피커소리)"   # 띄어쓰기를 지운 글에서 찾는다('크 게'처럼 받아쓰기가 낱말 안을 띄움)
_UP = ("키워", "높여", "올려", "크게", "안들려", "작아")
_DOWN = ("줄여", "낮춰", "내려", "작게", "시끄러", "커")
_MAX = ("최대", "제일크게", "가장크게")
_GET = ("몇", "얼마", "어느정도", "며칠")   # '며칠'은 받아쓰기가 '볼륨 몇이야'를 '볼륨 며칠야'로 적기 때문이다
_NUMS = _SINO + "|" + "|".join(sorted(_KO_NUM, key=len, reverse=True))
RECENT_S = 60   # 볼륨을 바꾼 뒤 이 시간 안에는 '두 단계 낮춰'·'조금 더 크게'처럼 '볼륨'을 빼고 말해도 볼륨으로 본다
_last = {}


def mark(session_id):
    """볼륨을 바꿨거나 물었음을 기억한다(이어지는 '더 크게'를 알아듣기 위함)."""
    if len(_last) > 500:
        _last.clear()
    _last[session_id] = time.time()


def parse(text, session_id=None):
    """볼륨 요청이면 ('set', 퍼센트)·('add', 차이)·('get', None), 아니면 None."""
    if not isinstance(text, str):
        return None
    t = re.sub(r"[.,!?~]+", " ", text).strip()   # 받아쓰기는 '스택찬 볼륨십.'처럼 끝에 마침표를 붙인다
    compact = re.sub(r"\s+", "", t)
    if len(compact) > 24:   # 긴 말은 볼륨 이야기가 섞인 대화로 본다(두뇌가 답함)
        return None
    recent = session_id is not None and time.time() - _last.get(session_id, 0) < RECENT_S
    subject = re.search(_SUBJECT, compact)
    loud = re.search(r"소리(?:가|를|좀|조금|살짝|많이|더|한)*(?:" + "|".join(_UP + _DOWN) + ")", compact)
    if not subject and not loud and not recent:
        return None   # '무슨 소리야'처럼 '소리'만 있는 말은 아니다
    up = any(w in compact for w in _UP)
    down = any(w in compact for w in _DOWN)
    steps = re.search(r"(\d{1,2}|" + _NUMS + r")(?:단계|단|칸)", compact)
    if steps and (up or down):
        # '볼륨 2 단계 낮춰'는 2(20%)로 맞추기가 아니라 두 단계 내리기다
        n = int(steps.group(1)) if steps.group(1).isdigit() else (_ko_number(steps.group(1)) or 1)
        return ("add", (-STEP if down else STEP) * n)
    if subject:
        m = re.search(_SUBJECT + r"(?:을|를|은|는|운)?(\d{1,3})(%|퍼센트|프로)?", compact)
        if m:
            n = int(m.group(1))
            return ("set", n if (m.group(2) or n > 10) else n * STEP)
        # 한글 숫자: '볼륨 삼으로', '볼륨 세 단계', '볼륨십', '볼륨 삼십 퍼센트'.
        # '볼륨이 너무 커'의 '이'는 숫자가 아니다(뒤에 로·으로·단계·퍼센트·끝이 와야 숫자)
        m = re.search(_SUBJECT + r"(?:을|를|은|는|운)?(" + _NUMS + r")(%|퍼센트|프로)?(?:으로|로|단계|에|$)", compact)
        if m and not any(w in compact for w in _UP + _DOWN):
            n = _ko_number(m.group(1))
            if n is not None:
                return ("set", n if (m.group(2) or n > 10) else n * STEP)
        if any(w in compact for w in _GET):
            return ("get", None)
    if any(w in compact for w in _MAX):
        return ("set", 100)
    count = 2 if "많이" in compact else 1
    if down:
        return ("add", -STEP * count)
    if up:
        return ("add", STEP * count)
    return None


def clamp(pct):
    return max(MIN_PERCENT, min(100, int(round(pct / 5.0) * 5)))


def spoken(pct):
    """답 문구: 10 단위면 단계로(30 → 3), 아니면 퍼센트로."""
    return f"볼륨 {pct // STEP}" if pct % STEP == 0 else f"볼륨 {pct}퍼센트"


def _batchim(word):
    """읽는 소리의 마지막 받침: 'ㄹ'·'있음'·''. 숫자는 영·일·삼·육·칠·팔에 받침, 일·칠·팔은 ㄹ."""
    last = word[-1]
    if last in "178":
        return "ㄹ"
    return "있음" if last in "036" else ""


def _ro(pct):
    """'볼륨 3으로' / '볼륨 1로' / '35퍼센트로'."""
    word = spoken(pct)
    return word + ("으로" if _batchim(word) == "있음" else "로")


def _ieyo(pct):
    word = spoken(pct)
    return word + ("이에요" if _batchim(word) else "예요")


def reply(op, before, after, asked=None):
    """서버가 바로 읽을 답."""
    if op == "get":
        return f"지금 {_ieyo(after)}."
    if before is not None and after == before:
        if after >= 100:
            return "이미 가장 큰 소리예요."
        if after <= MIN_PERCENT:
            return "더 줄이면 제 말이 안 들릴 수 있어서 여기까지만 줄일게요."
    if op == "set" and asked is not None and asked < MIN_PERCENT:
        return f"그보다 작으면 제 말이 안 들려서 {_ro(after)} 맞췄어요."
    if op == "add" and before is not None:
        return f"네, {_ro(after)} {'올렸어요' if after > before else '내렸어요'}."
    return f"네, {_ro(after)} 맞췄어요."
