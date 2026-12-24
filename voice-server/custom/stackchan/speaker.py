"""말한 사람 표시: 등록한 목소리와 비교해 말마다 이름표를 붙인다.

- 듣기 연결(custom/asr/sherpa_ko.py)이 말이 끝날 때마다 label()로 판정하고 note()로 적어 둔다.
- 두뇌 연결(custom/llm/hermes/hermes.py)이 tag_dialogue()로 사용자 말 앞에 "[이름표] "를 붙여 Hermes로 보낸다.
  Hermes 대화 기록에 이름표가 함께 남아, 누구 말인지에 따라 보관 기간을 달리할 수 있다.
- 모델 파일, 등록 파일, 기준값, 이름표 문구는 설정(data/.config.yaml)에서만 정한다.
- 목소리 판정은 틀릴 수 있다. 본인 확인 수단으로 쓰지 않는다.
"""
import json
import threading
import time

import numpy as np

_lock = threading.Lock()
_last = {}   # session_id -> (이름표, 적은 시각): 방금 끝난 말의 판정
_tags = {}   # session_id -> [이름표, ...]: 사용자 말 순서대로 붙인 이름표
_band = {}   # session_id -> 가장 최근 말이 '판정은 했는데 점수가 애매한' 경우인지(너무 짧아 판정을 못 한 말은 아님)
_state = {"unsure": None}   # 표시가 켜져 있으면 '확인 안 됨' 이름표 문구, 꺼져 있으면 None
_MAX_SESSIONS = 200
_FRESH_SECONDS = 30.0


class SpeakerLabeler:
    def __init__(self, config, log=None):
        config = config or {}
        self.log = log
        self.accept = float(config.get("accept", 0.55))
        self.reject = float(config.get("reject", 0.40))
        self.min_seconds = float(config.get("min_seconds", 1.5))
        self.unsure_label = config.get("unsure_label", "확인 안 됨")
        self.other_label = config.get("other_label", "다른 사람")
        self.names, self.refs, self.extractor = [], None, None
        self.enabled = False
        model, enroll = config.get("model"), config.get("enroll")
        if not model or not enroll:
            return
        try:
            self.extractor = make_extractor(model, int(config.get("num_threads", 2)))
            with open(enroll, encoding="utf-8") as f:
                data = json.load(f)
            # 한 사람에 기준 벡터가 여럿일 수 있다(마이크별: 로봇·폰). 값이 숫자 목록이면 기준 하나,
            # {마이크: 숫자 목록}이면 마이크마다 하나. 판정은 모든 기준 중 가장 높은 점수로 한다
            names, refs = [], []
            for n, v in data["speakers"].items():
                for vec in (v.values() if isinstance(v, dict) else [v]):
                    names.append(n)
                    refs.append(vec)
            self.names = names
            refs = np.array(refs, dtype=np.float32)
            self.refs = refs / np.linalg.norm(refs, axis=1, keepdims=True)
            self.groups = {n: (list(v.keys()) if isinstance(v, dict) else ["-"]) for n, v in data["speakers"].items()}
            self.enabled = len(self.names) > 0
            if self.enabled:
                _state["unsure"] = self.unsure_label
        except Exception as e:  # 실패하면 표시 없이 대화는 계속한다
            self._say(f"말한 사람 표시를 끕니다: {e}")

    def _say(self, text):
        if self.log:
            self.log(text)

    def label(self, samples, sample_rate):
        """(이름표, 점수)를 돌려준다. 판정할 수 없으면 (확인 안 됨, None)."""
        if not self.enabled:
            return None, None
        try:
            if len(samples) < self.min_seconds * sample_rate:
                return self.unsure_label, None
            scores = self.refs @ embed(self.extractor, samples, sample_rate)
            best = int(np.argmax(scores))
            score = float(scores[best])
            if score >= self.accept:
                return self.names[best], score
            if score < self.reject:
                return self.other_label, score
            return self.unsure_label, score
        except Exception as e:
            self._say(f"말한 사람 판정 실패: {e}")
            return self.unsure_label, None


def make_extractor(model, num_threads=2):
    import sherpa_onnx

    cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=model, num_threads=num_threads)
    return sherpa_onnx.SpeakerEmbeddingExtractor(cfg)


def embed(extractor, samples, sample_rate):
    stream = extractor.create_stream()
    stream.accept_waveform(sample_rate=sample_rate, waveform=samples)
    stream.input_finished()
    e = np.array(extractor.compute(stream), dtype=np.float32)
    return e / np.linalg.norm(e)


_barged = set()   # 로봇 말을 끊고 들어온 말이 섞인 사용자 말: 직전 이름표·소유자 대화를 이어받지 않는다


def note(session_id, label, inherit=False, barge=False):
    """방금 끝난 말의 이름표를 적어 둔다(두뇌 연결이 곧 가져간다).

    inherit=True(너무 짧아 판정하지 못한 말)이면 같은 대화의 직전 말 이름표를 이어받는다.
    barge=True(로봇 말을 끊은 말)이면 다음 tag_dialogue 에서 이어받기를 하지 않는다. 이어 듣기로 뒤 조각과 합쳐져도 유지한다.
    """
    if label:
        with _lock:
            _last[session_id] = (label, time.monotonic(), inherit)
            if barge:
                _barged.add(session_id)


def forget(session_id):
    """답하지 않고 버린 말의 판정을 지운다. 남겨 두면 다음 말의 판정이 빠졌을 때 그 이름표가 밀려 붙는다."""
    with _lock:
        _last.pop(session_id, None)
        _barged.discard(session_id)


_followed = {}   # session_id -> 가장 최근 말을 대답 이어받기로 소유자로 봤는지(기록용, 한 번 읽으면 지움)


def take_followed(session_id):
    return _followed.pop(session_id, False)


def current_label(session_id):
    """tag_dialogue가 가장 최근 사용자 말에 붙인 이름표. 표시가 꺼져 있으면 None."""
    with _lock:
        tags = _tags.get(session_id)
        return tags[-1] if tags else None


def in_unsure_band(session_id):
    """가장 최근 사용자 말이 점수가 애매한 구간(accept와 reject 사이)에 들었는지.

    너무 짧아 판정하지 못한 말은 다시 말해도 짧아서 해당하지 않는다.
    """
    with _lock:
        return _band.get(session_id, False)


def tag_dialogue(session_id, dialogue, follow_owner=None):
    """사용자 말 앞에 "[이름표] "를 붙인 새 목록을 돌려준다. 이미 붙인 말은 같은 이름표를 유지한다.

    표시가 꺼져 있으면(등록 파일·모델 없음) 받은 목록을 그대로 돌려준다.
    """
    unsure_label = _state["unsure"]
    if unsure_label is None:
        return dialogue
    with _lock:
        tags = _tags.setdefault(session_id, [])
        if len(_tags) > _MAX_SESSIONS:
            for old in list(_tags)[: len(_tags) - _MAX_SESSIONS]:
                if old != session_id:
                    _tags.pop(old, None)
                    _last.pop(old, None)
                    _band.pop(old, None)
                    _barged.discard(old)
        out, n = [], 0
        for msg in dialogue:
            if msg.get("role") == "user" and isinstance(msg.get("content"), str):
                if n >= len(tags):
                    label, at, inherit = _last.pop(session_id, (None, 0.0, False))
                    barged = session_id in _barged
                    _barged.discard(session_id)
                    fresh = label and time.monotonic() - at <= _FRESH_SECONDS
                    if fresh and inherit and tags and not barged:
                        label = tags[-1]   # 짧은 말: 직전 말의 판정을 이어받는다
                    if follow_owner and not barged and fresh and label == unsure_label and tags and tags[-1] == follow_owner:
                        # 로봇이 방금 소유자에게 물었고 그 대답이 짧아 점수만 애매하면 소유자로 본다
                        label = follow_owner
                        _followed[session_id] = True
                    tags.append(label if fresh else unsure_label)
                    _band[session_id] = bool(fresh and not inherit and label == unsure_label)
                msg = dict(msg, content=f"[{tags[n]}] {msg['content']}")
                n += 1
            out.append(msg)
        return out
