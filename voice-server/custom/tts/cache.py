"""실제 말하기 모델을 감싸, 자주 쓰는 문장(맞장구)은 미리 만들어 둔 소리를 바로 쓴다.

- 실제 말하기 모델은 설정의 `inner` 블록에서 고른다(type·목소리 등). 코드에 박지 않는다.
- 미리 만들 문장은 설정의 `phrases`(맞장구 목록과 같은 YAML 앵커)에서 읽는다.
- 저장 이름에 실제 말하기 모델 설정이 들어가므로, 목소리를 바꾸면 새 목소리로 다시 만든다.
- `lead_in`(선택): '음 생각해 볼게요'처럼 머뭇거리는 말로 시작하는 맞장구는 '음...'만 따로(예: 낮은 톤)
  만들어 뒤 문장 앞에 붙인다. 기쁨 감정으로 통째 만들면 '음'의 말꼬리가 올라가므로 내려가게 한다.
  되묻는 말('음 저요?')은 올라가는 게 자연스러워 그대로 둔다. 이 설정을 바꾸면 해당 맞장구 파일만 삭제하고 다시 만든다.
"""
import asyncio
import hashlib
import io
import json
import os
import re
import threading
import wave

from config.logger import setup_logging
from core.providers.tts.base import TTSProviderBase
from core.utils import tts as tts_factory

try:  # 공연 모드: 곡 표시 문장이면 미리 만든 공연 소리(custom/stackchan/show.py)
    from core.stackchan import show as _show
except ImportError:
    _show = None

TAG = __name__
logger = setup_logging()


def _norm(text):
    return re.sub(r"[\W_]+", "", text or "")


# 숫자 사이에 오는 기호(3.5, 0.9.9, 1,280, 15:30, 15：30)는 문장 끝이 아니다.
# 끊기 기호에 영문 마침표를 더하므로(아래 extra_punctuations) 공식 규칙만으로는 '3.5도'가 '3'과 '5도'로 갈린다.
if hasattr(TTSProviderBase, "_NUMERIC_COLONS"):
    class _NumberSafeBase(TTSProviderBase):
        """0.9.9: 공식 문장 나누기를 그대로 상속하고, 공식 숫자 구분 기호(쉼표, 전각 쌍점)에 . 과 : 만 더한다."""
        _NUMERIC_COLONS = TTSProviderBase._NUMERIC_COLONS | frozenset(".:")
else:
    from core.utils import textUtils

    _NUMBER_MARKS = frozenset(".,，:：")

    def _hide_number_marks(text):
        """숫자 사이 기호를 숫자 '0'으로 가린 사본을 돌려준다(길이는 같다).

        숫자 바로 뒤 기호가 글 끝에 있으면 다음 글자가 아직 안 왔으므로 가려 두고 다음 조각이나 마지막 처리에서 판정한다.
        다음 글자가 숫자가 아니면(공백, 글자, 기호) 가리지 않아 원래대로 문장 끝이 된다.
        """
        chars = None
        for i in range(1, len(text)):
            if text[i] in _NUMBER_MARKS and text[i - 1].isdigit() and (i + 1 == len(text) or text[i + 1].isdigit()):
                chars = chars or list(text)
                chars[i] = "0"
        return "".join(chars) if chars else text

    class _NumberSafeBase(TTSProviderBase):
        """0.9.8: 공식에 숫자 규칙이 없어, 가린 글로 자를 곳을 정하고 넘길 글은 원래 글에서 같은 범위를 잘라 만든다."""

        def _get_segment_text(self):
            full = "".join(self.tts_text_buff)
            start = self.processed_chars
            hidden = _hide_number_marks(full[start:])
            if hidden == full[start:]:
                return super()._get_segment_text()
            buff = self.tts_text_buff
            self.tts_text_buff = [full[:start] + hidden]
            try:
                segment = super()._get_segment_text()
            finally:
                self.tts_text_buff = buff
            if segment is None:
                return None
            if self.processed_chars > start:
                return textUtils.get_string_no_punctuation_or_emoji(full[start:self.processed_chars])
            return full[start:]  # 공식의 tts_stop_request 경로: 남은 글을 그대로 돌려준다


def _join_wav(a, b):
    """같은 형식의 WAV 두 개를 이어 붙인다. 형식이 다르면 None."""
    with wave.open(io.BytesIO(a)) as wa, wave.open(io.BytesIO(b)) as wb:
        pa, pb = wa.getparams(), wb.getparams()
        if (pa.nchannels, pa.sampwidth, pa.framerate) != (pb.nchannels, pb.sampwidth, pb.framerate):
            return None
        frames = wa.readframes(pa.nframes) + wb.readframes(pb.nframes)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(pa.nchannels)
        w.setsampwidth(pa.sampwidth)
        w.setframerate(pa.framerate)
        w.writeframes(frames)
    return out.getvalue()


class TTSProvider(_NumberSafeBase):
    def __init__(self, config, delete_audio_file):
        super().__init__(config, delete_audio_file)
        inner_cfg = dict(config["inner"])
        self.inner = tts_factory.create_instance(inner_cfg["type"], inner_cfg, delete_audio_file)
        self.audio_file_type = self.inner.audio_file_type
        self.output_file = self.inner.output_file
        sig = {k: v for k, v in inner_cfg.items() if "key" not in k.lower() and "token" not in k.lower()}
        self.sig = hashlib.sha1(json.dumps(sig, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:10]
        self.cache_dir = config.get("cache_dir", "data/tts-cache")
        # phrases는 문장 목록이거나 목록 여러 개의 묶음([*fillers, *refusals])이다.
        flat = []
        for item in config.get("phrases") or []:
            flat.extend(item if isinstance(item, list) else [item])
        self.phrases = {_norm(p): p for p in flat if _norm(p)}
        # lead_in: {words: [음, 흠], suffix: "...", inner: {emotion: tonedown, ...}}. inner 는 기본 inner 설정 위에 덮어쓸 값
        lead = config.get("lead_in") or {}
        self.lead = None
        if lead.get("words"):
            lead_cfg = {**inner_cfg, **(lead.get("inner") or {})}
            self.lead = tts_factory.create_instance(lead_cfg["type"], lead_cfg, delete_audio_file)
            words = "|".join(re.escape(w) for w in lead["words"])
            self.lead_re = re.compile(rf"^({words})\s+(.*[^?？\s])$")
            self.lead_suffix = lead.get("suffix", "...")
            # clips: {음: data/lead-in/음.wav}. 골라 둔 '음...' 소리다. 타입캐스트는 같은 seed를 줘도 억양이 가끔 달라지므로
            # 확인한 소리를 파일로 고정한다
            self.lead_clips = lead.get("clips") or {}
            # 머뭇말 맞장구는 lead 설정도 저장 이름에 넣는다 → lead만 바꾸면 그 파일만 새로 만든다
            self.lead_sig = hashlib.sha1((self.sig + json.dumps(lead, sort_keys=True, ensure_ascii=False)).encode()).hexdigest()[:10]
        os.makedirs(self.cache_dir, exist_ok=True)
        # 기본 문장 끊기 기호에 영문 마침표가 없어 한국어 답이 끝까지 한 덩어리가 된다 → 추가
        extra = tuple(config.get("extra_punctuations", [".", "…"]))
        self.punctuations = tuple(self.punctuations) + extra
        self.first_sentence_punctuations = tuple(self.first_sentence_punctuations) + extra
        # prebuild: false면 켤 때 한꺼번에 만들지 않고, 실제로 말한 문장만 그때 만들어 저장한다(목소리 시험 중 크레딧 아끼기)
        if config.get("prebuild", True):
            threading.Thread(target=self._warm, daemon=True).start()

    def generate_filename(self, extension=None):
        # 임시 파일 확장자를 실제 소리 형식(mp3 등)에 맞춘다. 기본값 .wav로 두면 변환이 실패한다.
        return self.inner.generate_filename("." + self.audio_file_type)

    def _path(self, text):
        h = hashlib.sha1(_norm(text).encode()).hexdigest()[:12]
        sig = self.lead_sig if self.lead and self.lead_re.match(text.strip()) else self.sig
        return os.path.join(self.cache_dir, f"{sig}-{h}.{self.audio_file_type}")

    def _fell_back(self):
        return getattr(self.inner, "used_fallback", False) or getattr(self.lead, "used_fallback", False)

    async def _make(self, text):
        """맞장구 한 문장을 만든다. '음 …'으로 시작하면 '음...'(lead 설정) + 나머지(inner)를 이어 붙인다."""
        m = self.lead_re.match(text.strip()) if self.lead else None
        if m:
            self.lead.conn = self.inner.conn
            self.lead.used_fallback = False
            clip = self.lead_clips.get(m.group(1))
            if clip and os.path.exists(clip):
                with open(clip, "rb") as f:
                    head = f.read()
            else:
                head = await self.lead.text_to_speak(m.group(1) + self.lead_suffix, None)
            rest = await self.inner.text_to_speak(m.group(2), None)
            if head and rest:
                joined = _join_wav(head, rest)
                if joined:
                    return joined
            logger.bind(tag=TAG).warning(f"머뭇말 이어 붙이기 실패, 통째로 만듦: {text}")
        if self.lead:
            self.lead.used_fallback = False
        return await self.inner.text_to_speak(text, None)

    def _warm(self):
        for text in self.phrases.values():
            p = self._path(text)
            if os.path.exists(p):
                continue
            try:
                data = asyncio.run(self._make(text))
                if data and not self._fell_back():  # 대신 말한 소리는 저장하지 않음(다음에 다시 만듦)
                    with open(p + ".part", "wb") as f:
                        f.write(data)
                    os.replace(p + ".part", p)
            except Exception as e:  # 미리 만들기 실패는 대화에 지장 없음(그때 만들면 됨)
                logger.bind(tag=TAG).warning(f"맞장구 미리 만들기 실패: {text}: {e}")

    async def text_to_speak(self, text, output_file):
        self.inner.conn = self.conn
        p = self._path(text) if _norm(text) in self.phrases else None
        data = _show.audio_for(text) if _show is not None else None
        if data:
            logger.bind(tag=TAG).info(f"공연 소리 사용: {text} ({len(data) // 1024}KB)")
        elif p and os.path.exists(p):
            with open(p, "rb") as f:
                data = f.read()
            logger.bind(tag=TAG).info(f"미리 만든 소리 사용: {text}")
        else:
            data = await (self._make(text) if p else self.inner.text_to_speak(text, None))
            if p and data and not self._fell_back():
                with open(p, "wb") as f:
                    f.write(data)
        if output_file:
            os.makedirs(os.path.dirname(output_file) or ".", exist_ok=True)
            with open(output_file, "wb") as f:
                f.write(data or b"")
            return None
        return data
