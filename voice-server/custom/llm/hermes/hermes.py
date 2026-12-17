"""스택찬 두뇌 연결: 두뇌 답이 오기 전에 맞장구 한 문장을 먼저 내보낸다.

- 말한 사람 이름표를 사용자 말 앞에 붙이고, 소유자가 아닌 말은 문지기(custom/stackchan/gate.py)를 거친다.
- 문지기가 막은 말(안내로 답했거나 다시 여쭌 말)과 그 답은 두뇌로 보내는 대화 기록에서 뺀다.
  빼지 않으면 뒤이은 가벼운 말이 통과할 때 두뇌가 앞서 막힌 질문에 답해 개인 정보가 새어 나갈 수 있다.
- 실제 두뇌 호출은 xiaozhi 기본 openai 연결을 그대로 쓴다.
- 맞장구 목록과 표정 이모지는 설정(data/.config.yaml)에서만 정한다. 코드에 박지 않는다.
- 맞장구 소리는 말하기 모델 쪽(cache)에서 미리 만들어 둔 것을 바로 쓴다.
- 맞장구 뒤 본론을 기다리느라 소리가 끊겼다 이어질 때의 여유는 custom/stackchan/pacing.py가 맞춘다(resume_lead_ms).
- 몸(표정·고개·LED)은 custom/stackchan/body.py 가 서버에서 직접 움직인다: 맞장구 때 '생각 중', 두뇌 답 맨 앞 표정 표시로
  표정·동작, '춤' 같은 말에는 춤 동작. 로봇 글꼴에 없는 글자는 custom/stackchan/glyphs.py 가 보낸다(hello.py 가 붙인다).
"""
import json
import queue
import random
import time
import re
import threading

from core.providers.llm.openai.openai import LLMProvider as OpenAIProvider

from config.logger import setup_logging

try:  # 말한 사람 이름표·문지기(custom/stackchan). 마운트가 없으면 둘 다 없이 그대로 동작한다.
    from core.stackchan import gate as gate_module
    from core.stackchan import speaker
except ImportError:
    gate_module = speaker = None
try:  # 소유자·로봇 이름(설정 맨 위 owner·assistant 칸, custom/stackchan/names.py)
    from core.stackchan import names
except ImportError:
    names = None
try:  # 소리 보내는 박자(custom/stackchan/pacing.py). 없으면 서버 원본 박자 그대로다.
    from core.stackchan import pacing
except ImportError:
    pacing = None
try:  # 외부 접속 문단속(custom/stackchan/edge_guard.py). 없으면 서버 원본 인증 그대로다.
    from core.stackchan import edge_guard
except ImportError:
    edge_guard = None
try:  # 이어 듣기(custom/stackchan/hold.py): 로봇이 물었는지 기억
    from core.stackchan import hold
except ImportError:
    hold = None
try:  # 첫 인사 처리·몸·글자 모양·로봇 상태 기록(custom/stackchan). 없으면 그 기능만 빠진다.
    from core.stackchan import body, devstat, glyphs, hello
except ImportError:
    body = glyphs = hello = None
try:  # 말로 볼륨 바꾸기(custom/stackchan/volume.py)
    from core.stackchan import volume
except ImportError:
    volume = None
try:  # 공연 모드(custom/stackchan/show.py)
    from core.stackchan import show
except ImportError:
    show = None
try:  # 소유자 용어집(custom/stackchan/terms.py)
    from core.stackchan import terms
except ImportError:
    terms = None
try:  # 말에 맞는 맞장구 고르기(custom/stackchan/fillers.py)
    from core.stackchan import fillers as filler_rules
except ImportError:
    filler_rules = None

TAG = __name__
logger = setup_logging()
_LABEL = re.compile(r"^\[[^\]]*\] ")


_AMPM_END = re.compile(r"\b([apAP])\.\s?[mM]\.(?=\s+[A-Z가-힣]|\s*$)")   # 문장 끝 'p.m.'은 마침표를 남긴다
_AMPM = re.compile(r"\b([ap])\.\s?m\.", re.I)


def _ampm(text):
    text = _AMPM_END.sub(lambda m: m.group(1).upper() + "M.", text)
    return _AMPM.sub(lambda m: m.group(1).upper() + "M", text)
_AMPM_TAIL = re.compile(r"\b[ap](\.(\s?m\.?)?)?$", re.I)


def _speakable(chunks, keep_type):
    """'9 a.m.'의 마침표에서 문장이 잘리면 'm'만 따로 읽혀 '음…'처럼 들린다 → 'AM'·'PM'으로 바꾼다.
    조각 끝이 'a'·'p.'·'a.m'처럼 걸쳐 있으면 다음 조각까지 들고 있다가 함께 바꾼다. keep_type(맞장구 조각)은 그대로 보낸다."""
    buf = ""
    for c in chunks:
        if isinstance(c, keep_type) or not isinstance(c, str):
            yield c
            continue
        buf = _ampm(buf + c)
        m = _AMPM_TAIL.search(buf)
        out, buf = (buf[:m.start()], buf[m.start():]) if m else (buf, "")
        if out:
            yield out
    if buf:
        yield _ampm(buf)


def _with_photo_note(dialogue, note):
    """마지막 사용자 말 끝에 카메라 결과를 붙인 새 목록."""
    out = [dict(m) for m in dialogue]
    for m in reversed(out):
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            m["content"] = f"{m['content']}\n[카메라로 방금 본 장면: {note}]"
            break
    return out


def _with_terms(dialogue):
    """사용자 말의 용어를 바로잡고(terms.fix) 지시문 끝에 용어 목록을 붙인 새 목록. (목록, 바꾼 용어)."""
    out, changed = [], []
    for m in dialogue:
        m = dict(m)
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            m["content"], c = terms.fix(m["content"])
            changed += c
        elif m.get("role") == "system" and isinstance(m.get("content"), str) and terms.note():
            m["content"] = m["content"].rstrip() + "\n" + terms.note()
        out.append(m)
    return out, changed


def _without_blocked(dialogue, blocked):
    """막힌 사용자 말과 바로 뒤의 답을 뺀 새 목록."""
    if not blocked:
        return dialogue
    out, skip_answer = [], False
    last_user = max((i for i, m in enumerate(dialogue) if m.get("role") == "user"), default=-1)
    for i, msg in enumerate(dialogue):
        role, content = msg.get("role"), msg.get("content")
        # 지금 답할 마지막 말은 빼지 않는다. 같은 말이 앞에서 '다시 여쭘'으로 막혔다가 다시 통과하면
        # 그 말까지 빠져 두뇌가 '잘 못 들었어요'라고 답한다
        if role == "user" and i != last_user and isinstance(content, str) and _LABEL.sub("", content, count=1) in blocked:
            skip_answer = True
            continue
        if role == "assistant" and skip_answer:
            skip_answer = False
            continue
        skip_answer = False
        out.append(msg)
    return out


_NUM = {"1": 1, "2": 2, "3": 3, "4": 4, "5": 5, "일": 1, "하나": 1, "한": 1, "이": 2, "둘": 2, "두": 2,
        "삼": 3, "셋": 3, "세": 3, "사": 4, "넷": 4, "네": 4, "오": 5, "다섯": 5}


def _sound_test_number(said):
    """'소리 시험 3', '소리 시험 삼 번' → 3 (받아쓰기가 '소리시험'을 붙여 쓰거나 숫자를 글자로 적는다)."""
    m = re.search(r"소리\s*시험\s*(\d|하나|다섯|[일이삼사오한두세네둘셋넷])\s*번?\s*[.?!]?\s*$", said.strip())
    return _NUM.get(m.group(1)) if m else None


class LLMProvider(OpenAIProvider):
    def __init__(self, config):
        super().__init__(config)
        if names is not None:
            logger.bind(tag=TAG).info(f"이름: {names.summary()}")
        self.fillers = list(config.get("fillers") or [])
        self.filler_emoji = config.get("filler_emoji") or ""
        self._last = None
        self._blocked = {}   # session_id -> 문지기가 막은 사용자 말
        self.waits = list(config.get("waits") or [])         # 본론이 늦을 때 한 번 더 내는 미리 녹음한 말
        self.effort = config.get("reasoning_effort") or None  # 이 로봇의 요청에만 싣는 생각 단계(Hermes model_options, 전역 설정 그대로)
        self.rules_on = bool(filler_rules is not None and filler_rules.configure(config.get("filler_rules"),
                                                                                   log=lambda m: logger.bind(tag=TAG).warning(m)))
        self.wait_after = float(config.get("wait_after_s", 5) or 5)
        mark = config.get("glitch_mark") or {}                 # '방금 끊겼어' → 서버 기록에 시각 표시
        self.glitch_words = [w.replace(" ", "") for w in (mark.get("words") or [])]
        self.glitch_reply = mark.get("reply") or ""
        log = lambda m: logger.bind(tag=TAG).warning(m)
        if edge_guard is not None and (config.get("edge_guard") or {}).get("devices"):
            ok = edge_guard.install(config["edge_guard"]["devices"], log=log,
                                    public_websocket=config["edge_guard"].get("public_websocket", ""))
            logger.bind(tag=TAG).info(f"외부 접속 문단속: {'적용' if ok else '적용 못 함'}")
        if pacing is not None and config.get("start_gap_ms"):
            ok = pacing.install_start_gap(config["start_gap_ms"])
            logger.bind(tag=TAG).info(f"말 시작 틈: {config['start_gap_ms']}ms {'적용' if ok else '적용 못 함'}")
        if pacing is not None and config.get("prebuffer_ms"):
            ok = pacing.set_prebuffer(config["prebuffer_ms"])
            logger.bind(tag=TAG).info(f"첫머리 여유: {ok and ok * 60}ms {'적용' if ok else '적용 못 함'}")
        if pacing is not None and config.get("send_watch"):
            ok = pacing.install_send_watch(log)
            logger.bind(tag=TAG).info(f"소리 바닥 기록: {'켜짐' if ok else '적용 못 함'}")
        if pacing is not None and config.get("resume_lead_ms"):
            ok = pacing.install(config["resume_lead_ms"])
            logger.bind(tag=TAG).info(f"소리 박자: 다시 이어 보낼 때 여유 {config['resume_lead_ms']}ms {'적용' if ok else '적용 못 함(서버 구조가 다름)'}")
        if terms is not None:
            terms.configure(config.get("terms"), config.get("terms_hint", ""))
            logger.bind(tag=TAG).info(f"용어집: {len(config.get('terms') or [])}개")
        self.body_on = bool(body is not None and body.configure(config.get("body"), log=log))
        logger.bind(tag=TAG).info(f"몸 움직이기: {'켜짐' if self.body_on else '꺼짐'}")
        if show is not None and self.body_on:
            n = show.configure(config.get("show"), log=log)
            logger.bind(tag=TAG).info(f"공연 모드: 곡 {n}개")
        glyph_module = None
        if glyphs is not None and (config.get("glyphs") or {}).get("manifest"):
            try:
                glyph_module = glyphs if glyphs.load(config["glyphs"]["manifest"]) else None
            except Exception as e:
                log(f"글자 모양 글꼴 읽기 실패: {type(e).__name__}: {e}")
        logger.bind(tag=TAG).info(f"글자 모양 보내기: {'켜짐' if glyph_module else '꺼짐'}")
        if hello is not None and config.get("robot_status_tool"):   # 펌웨어 진단 도구 이름(옛 펌웨어는 이름이 다르다)
            devstat.set_status_tool(config["robot_status_tool"])
        if hello is not None:
            ok = hello.install(announce_rate=config.get("announce_output_rate"), glyph_module=glyph_module, log=log)
            logger.bind(tag=TAG).info(f"첫 인사 감싸기: {'적용' if ok else '적용 못 함(서버 구조가 다름)'}")
        eye = config.get("vision") or {}
        self.look_words = [w.replace(" ", "") for w in (eye.get("words") or []) if w]   # 이 말이 들어 있으면 카메라로 보고 답한다
        self.look_timeout = float(eye.get("timeout_s", 25) or 25)
        self.look_fail = eye.get("fail_note") or "사진을 찍지 못함"
        self.look_remote = eye.get("remote_note") or self.look_fail
        self.look_send_fail = eye.get("send_fail_note") or "사진은 찍었지만 서버로 보내지 못함"
        self.look_explain_fail = eye.get("explain_fail_note") or "사진은 받았지만 설명하지 못함(잠시 뒤 다시 해 볼 수 있음)"
        self.look_via_chat = bool(eye.get("via_chat", True))   # 사진 도구가 있는 펌웨어면 사진을 대화 연결로 받는다
        self.look_lan_only = bool(eye.get("lan_only", False))   # 사진 올리는 주소(server.vision_explain)가 내부망 주소일 때만 켠다
        self.look_again = [w.replace(" ", "") for w in (eye.get("again_words") or []) if w]   # 방금 본 뒤 '다시 봐' 같은 말
        self._looked = {}   # session_id -> 마지막으로 카메라를 쓴 시각
        self.follow_max_chars = int((config.get("speaker_follow") or {}).get("max_chars", 10))   # 로봇 물음 뒤 이 글자 수 이하 대답은 직전 판정 이어받기
        self.look_hints = [w.replace(" ", "") for w in (eye.get("hint_words") or []) if w]   # 카메라는 안 켜지만 '다시'를 보기로 받게 하는 말
        self._look_hint = {}   # session_id -> 마지막 보라는 투의 말 시각
        # 로봇이 '카메라로 볼까요?'처럼 카메라를 꺼낸 뒤 offer_s 안의 짧은 대답('응'·'봐줘')은 보기로 본다.
        # 발음이 깨져 '카메라'로 받아 적히지 않아도 대답만으로 보게 하려는 것이다
        self.look_offer_s = float(eye.get("offer_s", 60) or 60)
        self.look_offer_yes = [w.replace(" ", "") for w in (eye.get("offer_yes") or []) if w]
        self.look_offer_max = int(eye.get("offer_max_chars", 12) or 12)
        self._look_offer = {}   # session_id -> 로봇이 카메라를 꺼낸 시각
        self.gate = None
        if gate_module is not None and config.get("gate"):
            self.gate = gate_module.Gate(config["gate"], log=log)
            logger.bind(tag=TAG).info(f"문지기: {'켜짐' if self.gate.enabled else '꺼짐'}")
            if self.gate.enabled:   # 결정 모델 첫 연결(약 1초)을 미리 해 둔다
                threading.Thread(target=self.gate.warm_up, daemon=True).start()

    def _note_reply(self, session_id, chunks, spoken):
        """두뇌 답을 그대로 흘려보내며 모았다가, 끝나면 물음으로 끝났는지 이어 듣기에 알린다."""
        for chunk in chunks:
            if not isinstance(chunk, self._Filler) and isinstance(chunk, str):
                spoken.append(chunk)
            yield chunk
        if hold is not None:
            hold.note_reply(session_id, "".join(spoken))
        if self.look_offer_yes and "카메라" in "".join(spoken):
            self._look_offer[session_id] = time.time()

    def _wants_look(self, session_id, said):
        text = said.replace(" ", "")
        if any(w in text for w in self.look_words):
            return True
        bare = re.sub(r"[.,!?~…]", "", text)
        if (time.time() - self._look_offer.get(session_id, 0) < self.look_offer_s and len(bare) <= self.look_offer_max
                and any(w in bare for w in self.look_offer_yes)):
            self._look_offer.pop(session_id, None)
            logger.bind(tag=TAG).info(f"카메라 제안에 대답: {said}")
            return True
        # '다시 시도해 봐': 방금(90초 안) 카메라를 썼거나 보라는 투의 말(look_hints)이 있었으면 다시 보라는 말도 보기로
        recent = max(self._looked.get(session_id, 0), self._look_hint.get(session_id, 0))
        again = time.time() - recent < 90 and any(w in text for w in self.look_again)
        if any(w in text for w in self.look_hints):
            self._look_hint[session_id] = time.time()
        return again

    def _look(self, session_id, said):
        """로봇 카메라로 찍어 사진 설명(custom/vllm/vision.py)의 장면 설명을 돌려준다. 실패하면 그 사정(두뇌가 말로 풀어 답함).
        카메라가 없는 펌웨어면 None(사진 없이 두뇌가 답함)."""
        started = time.time()
        self._looked[session_id] = started
        if self.look_lan_only and body.is_remote(session_id):   # 사진 올리는 주소가 내부망 주소면 외부 연결에서는 기다려도 실패한다
            logger.bind(tag=TAG).info("카메라로 보기 건너뜀: 외부 연결")
            return self.look_remote
        if self.look_via_chat and body.has_snapshot(session_id):
            return self._look_via_chat(session_id, said, started)
        try:
            raw = body.take_photo(session_id, said, timeout=self.look_timeout)
        except LookupError as e:
            logger.bind(tag=TAG).warning(f"카메라로 보기 건너뜀: {e}")
            return None
        except Exception as e:
            remote = body.is_remote(session_id)
            logger.bind(tag=TAG).warning(f"카메라로 보기 실패({'외부' if remote else '내부'}, {time.time() - started:.1f}초): {type(e).__name__}: {e}")
            if self.look_lan_only and remote:
                return self.look_remote
            # 로봇이 찍고 나서 서버에 올리지 못함('Failed to connect to explain URL'·'upload') vs 찍기 자체 실패
            sent_fail = any(k in str(e) for k in ("explain URL", "upload", "HTTP"))
            return self.look_send_fail if sent_fail else self.look_fail
        try:
            text = raw if isinstance(raw, str) else json.dumps(raw)
            data = json.loads(text)
            answer = data.get("response") if data.get("success") else None
        except Exception:
            answer = None
        logger.bind(tag=TAG).info(f"카메라로 보기: {time.time() - started:.1f}초, {'답 받음' if answer else '실패 ' + str(raw)[:80]}")
        if not answer:
            return self.look_remote if body.is_remote(session_id) else self.look_fail
        return answer

    def _look_via_chat(self, session_id, said, started):
        """로봇이 찍은 사진을 대화 연결로 받아(새 보안 연결 없음) 서버 설정의 설명 모델에 보낸다."""
        try:
            b64 = body.snapshot(session_id, timeout=self.look_timeout)
        except Exception as e:
            logger.bind(tag=TAG).warning(f"카메라로 보기 실패(대화 연결, {time.time() - started:.1f}초): {type(e).__name__}: {e}")
            return self.look_fail
        got = time.time()
        try:
            answer = body.explain_photo(session_id, said, b64)
        except Exception as e:
            logger.bind(tag=TAG).warning(f"사진 설명 실패: {type(e).__name__}: {e}")
            return self.look_explain_fail
        logger.bind(tag=TAG).info(f"카메라로 보기(대화 연결): {time.time() - started:.1f}초"
                                  f"(찍어 받기 {got - started:.1f}초, 사진 {len(b64) * 3 // 4 // 1024}KB), 답 받음")
        return answer

    def _apply_thinking_disabled(self, request_params):
        super()._apply_thinking_disabled(request_params)
        if self.effort:
            request_params.setdefault("extra_body", {}).setdefault("model_options", {})["reasoning_effort"] = self.effort

    def _pick(self):
        choices = [f for f in self.fillers if f != self._last] or self.fillers
        self._last = random.choice(choices)
        return self._last

    class _Filler(str):
        """두 번째 맞장구 조각. 답의 첫 조각(표정 표시)으로 세지 않는다."""

    def _with_wait(self, chunks, started, session_id=None):
        """두뇌 답을 옆 줄에서 받아 오면서, wait_after 초가 지나도록 첫 조각이 없으면 미리 녹음한 말을 한 번 낸다."""
        q, done = queue.Queue(), object()

        def run():
            try:
                for c in chunks:
                    q.put(c)
            except Exception as e:   # 원래처럼 바깥으로 넘긴다
                q.put(e)
            finally:
                q.put(done)

        threading.Thread(target=run, daemon=True).start()
        waited = not self.waits
        while True:
            try:
                item = q.get(timeout=None if waited else max(0.0, started + self.wait_after - time.time()))
            except queue.Empty:
                waited = True
                if body is not None and session_id and body.aborted(session_id):   # 얼굴을 눌러 멈춘 뒤에는 내지 않는다
                    logger.bind(tag=TAG).info("두 번째 맞장구 안 냄: 사용자가 멈춤")
                    continue
                logger.bind(tag=TAG).info(f"두 번째 맞장구: 본론이 {self.wait_after:.0f}초 넘게 늦음")
                # 답의 첫 조각으로 세면 뒤이어 오는 답의 표정 표시(😶 등)를 못 보고 지나쳐 표정이 빠진다
                yield self._Filler(f"{random.choice(self.waits)} ")
                continue
            if item is done:
                return
            if isinstance(item, Exception):
                raise item
            waited = True
            yield item

    def response(self, session_id, dialogue, **kwargs):
        started = time.time()
        if terms is not None:
            dialogue, fixed = _with_terms(dialogue)
            if fixed:
                logger.bind(tag=TAG).info(f"용어 바로잡음: {', '.join(dict.fromkeys(fixed))}")
        said = next((m.get("content") for m in reversed(dialogue) if m.get("role") == "user"), "")
        if speaker is not None:
            # 사용자 말 앞에 "[소유자] "처럼 목소리로 판정한 이름표를 붙여 Hermes 기록에 남긴다.
            # 공연·끊김·소리 시험처럼 일찍 끝나는 길보다 먼저 붙인다. 뒤에 붙이면 그 말의 판정이 남아
            # 점수가 분명한 다음 말도 이름표를 잃고 [확인 안 됨]이 된다.
            follow = None
            if (self.gate is not None and hold is not None and isinstance(said, str) and hold.asked_recently(session_id)
                    and len(re.sub(r"[\W_]+", "", said)) <= self.follow_max_chars and not self.gate.is_toggle(said)):
                follow = self.gate.owner   # 로봇 물음에 대한 짧은 대답(문지기 설정의 여닫는 말은 빼고)
            dialogue = speaker.tag_dialogue(session_id, dialogue, follow_owner=follow)
            if speaker.take_followed(session_id):
                logger.bind(tag=TAG).info(f"말한 사람: 짧은 대답이라 점수는 애매하지만 직전 {self.gate.owner} 대화로 봄")
        if self.glitch_words and isinstance(said, str) and any(w in said.replace(" ", "") for w in self.glitch_words):
            _owner = names.owner() if names is not None else "소유자"
            _josa = names.josa if names is not None else (lambda w, a, b: a)
            logger.bind(tag=TAG).warning(f"끊김 표시: {_owner}{_josa(_owner, '이', '가')} 방금 끊겼다고 함 ({said.strip()[:30]})")
            if self.glitch_reply:
                yield self.glitch_reply   # 두뇌를 부르지 않는다
            return
        n = _sound_test_number(said) if self.body_on and isinstance(said, str) else None
        if n:
            logger.bind(tag=TAG).info(f"소리 시험 {n}: 두뇌를 거치지 않고 같은 글을 읽는다")
            yield body.SOUND_TEST_TEXT
            body.sound_test(session_id, n)
            return
        # 공연·노래 요청은 누가 말했든 받는다. 개인 정보가 없어 문지기 앞에서 처리한다.
        song = show.parse(said, session_id) if self.body_on and show is not None else None
        if song == "ask":   # 곡 이름 없이 '공연하자'·'노래해 줘': 어느 곡인지 묻는다
            yield show.ask_reply(session_id)
            return
        if song:   # 공연: 두뇌를 거치지 않고 곡 표시 문장을 내면 말하기 캐시가 공연 소리로 바꿔 보낸다(custom/stackchan/show.py)
            if speaker is not None:
                logger.bind(tag=TAG).info(f"공연 요청: [{speaker.current_label(session_id)}] 문지기 거치지 않음")
            try:
                yield show.start(session_id, song)
            except Exception as e:
                logger.bind(tag=TAG).warning(f"공연 시작 실패: {type(e).__name__}: {e}")
                yield "공연 준비가 아직 안 됐어요."
            return
        if speaker is not None:
            label = speaker.current_label(session_id)
            if self.gate is not None and label is not None and isinstance(said, str):
                ok, refusal, why = self.gate.check(session_id, label, said, unsure=speaker.in_unsure_band(session_id))
                logger.bind(tag=TAG).info(f"문지기: [{label}] {why}")
                if not ok:
                    if len(self._blocked) > 500:
                        self._blocked.clear()
                    self._blocked.setdefault(session_id, set()).add(said)
                    yield refusal   # 두뇌를 부르지 않고 미리 녹음한 안내로 답한다
                    if self.body_on:   # xiaozhi 가 첫 조각에 붙이는 기본 표정(기쁨) 대신 담담한 얼굴
                        body.emote(session_id, item={"emotion": "neutral"})
                    return
        dialogue = _without_blocked(dialogue, self._blocked.get(session_id))
        vol = volume.parse(said, session_id) if self.body_on and volume is not None else None
        if vol:   # '볼륨 3' 같은 말은 두뇌를 거치지 않고 서버가 바로 바꾼다(재부팅 없음, 로봇이 값을 저장)
            try:
                before, after = body.set_volume(session_id, *vol)
                logger.bind(tag=TAG).info(f"말로 볼륨: {vol[0]} {vol[1]} → {before} → {after}")
                volume.mark(session_id)
                yield volume.reply(vol[0], before, after, asked=vol[1] if vol[0] == "set" else None)
            except Exception as e:
                logger.bind(tag=TAG).warning(f"말로 볼륨 실패: {type(e).__name__}: {e}")
                yield "볼륨을 바꾸지 못했어요. 설정 화면에서 바꿔 주세요."
            return
        if self.rules_on and isinstance(said, str):   # 인사만 한 말은 두뇌 없이 바로 답한다(첫 턴은 두뇌가 느려 맞장구 뒤 한참 있다 인사하게 된다)
            label = speaker.current_label(session_id) if speaker is not None else None
            owner = self.gate is None or label == getattr(self.gate, "owner", None)
            quick = filler_rules.local_reply(said, owner=owner)
            if quick:
                logger.bind(tag=TAG).info(f"바로 답함(두뇌 없이): {quick}")
                if self.body_on:   # 두뇌를 거치지 않아도 두뇌가 🤗로 인사할 때처럼 반가운 얼굴·끄덕임
                    body.emote(session_id, "🤗")
                yield quick
                return
        dancing = False
        if self.fillers:
            # 첫 조각을 받으면 xiaozhi 가 그 이모지로 표정을 하나 보낸다(connection.py get_emotion).
            # 첫 반응 표정은 그 뒤에 보내 덮어쓴다. 맞장구 소리는 TTS 를 거쳐 나가므로 표정이 소리보다 먼저 닿는다.
            if self.rules_on and isinstance(said, str):   # 말에 맞는 맞장구(인사·짧은 대답은 맞장구 없이)
                kind, word = filler_rules.pick(said, self.fillers)
                logger.bind(tag=TAG).info(f"맞장구: {kind} → {word or '없음'}")
                if word:
                    yield f"{self.filler_emoji}{word} "
            else:
                yield f"{self.filler_emoji}{self._pick()} "
        if self.body_on:
            body.thinking(session_id, said if isinstance(said, str) else None)
            if isinstance(said, str) and body.wants_dance(said):
                dancing = body.dance(session_id)
            elif isinstance(said, str) and body.wants_face_tour(said):   # '표정 순서대로 해 봐': 말이 끝난 뒤 서버가 차례로
                dancing = body.face_tour(session_id)
            elif isinstance(said, str) and body.command_for(said):   # '고개 좌우로' 같은 요청은 서버가 바로 움직인다
                dancing = body.emote(session_id, item=body.command_for(said), keep=True)
        if self.body_on and not dancing and self.look_words and isinstance(said, str) and self._wants_look(session_id, said):
            seen = self._look(session_id, said)
            if seen is not None:
                # 사진 설명을 말에 붙여 두뇌가 답한다: 이 말과 답이 Hermes 기록에 그대로 남는다
                # (사진 설명이 바로 답하면 Hermes 는 그 턴을 저장하지 않아 나중에 기억하지 못한다)
                dialogue = _with_photo_note(dialogue, seen)
        first, head, spoken, music = True, "", [], None
        cues = body.FaceCues(session_id, on=self.body_on and not dancing)   # 답 가운데 표정 표시(문장마다 표정)
        for chunk in self._note_reply(session_id, _speakable(self._with_wait(super().response(session_id, dialogue, **kwargs), started, session_id), self._Filler), spoken):
            if isinstance(chunk, self._Filler):
                yield str(chunk)
                continue
            if music is not None:
                music += chunk or ""
                continue
            if not first:
                chunk = cues.feed(chunk)
                if chunk:
                    yield chunk
                continue
            head += chunk or ""
            if len(head.strip()) < 2:   # 맨 앞 표정 표시를 확인할 만큼 모은다
                continue
            first = False
            emoji, rest = body.split_emoji(head) if self.body_on else (None, head)
            if show is not None and self.body_on and rest.lstrip().startswith("♪"):
                music = rest   # 두뇌가 '♪곡 이름'으로 답함: 발음이 깨진 곡 요청을 두뇌가 알아챘다(아래에서 공연)
                continue
            if emoji and not dancing:
                body.emote(session_id, emoji)
            rest = cues.feed(rest)
            if rest:
                yield rest
        if first and head.strip():
            emoji, rest = body.split_emoji(head) if self.body_on else (None, head)
            if emoji and not dancing:
                body.emote(session_id, emoji)
            rest = cues.feed(rest)
            if rest:
                yield rest
        cues.close()
        if music is not None:
            song = show.song_by_name(music)
            logger.bind(tag=TAG).info(f"공연 요청(두뇌가 알아챔): {music.strip()} → {song}")
            yield show.start(session_id, song) if song else "어떤 노래인지 다시 말해 줄래요?"
