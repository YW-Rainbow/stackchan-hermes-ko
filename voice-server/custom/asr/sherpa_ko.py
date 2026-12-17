"""스택찬 듣기 연결: 받아쓰기는 xiaozhi 기본 sherpa 연결 그대로 쓰고, 말한 사람 판정만 더한다.

- 판정은 받아쓰기와 동시에 돌려 늘어나는 시간을 줄인다.
- 판정 결과는 core/stackchan/speaker.py에 적어 두고, 두뇌 연결(llm/hermes)이 사용자 말 앞에 이름표로 붙인다.
- 모델·등록 파일·기준값은 설정(data/.config.yaml)의 ASR 항목 speaker 칸에서만 정한다.
- 판정이 실패해도 받아쓰기 결과는 그대로 돌려준다.
- 받아 적은 글 맨 앞의 부르는 말 오인식은 설정 fix_prefix 칸대로 고친다(core/stackchan/prefix_fix.py).
- 로봇이 말하는 중에 들어온 말은 등록한 사람 목소리이고 세 글자 이상일 때만 넘긴다. 로봇이 말하면서 듣는(끼어들기) 펌웨어에서
  에코가 덜 지워진 자기 목소리·잡음·다른 사람 말이 로봇 말을 끊지 않게 하려는 것이다. 설정 barge_in_owner_only 로 끈다.
"""
import asyncio
import hashlib
import re
import time

import numpy as np

from config.logger import setup_logging
from core.stackchan import names, prefix_fix, speaker
try:  # 로봇이 말하는 중인지(custom/stackchan/body.py). 없으면 말하는 중 거르기만 빠진다.
    from core.stackchan import body
except ImportError:
    body = None
try:  # 말하다 쉬면 덜 끝난 조각을 들고 기다린다(custom/stackchan/hold.py)
    from core.stackchan import hold
except ImportError:
    hold = None
from core.providers.asr.sherpa_onnx_local import ASRProvider as SherpaProvider

TAG = __name__
logger = setup_logging()
SAMPLE_RATE = 16000   # xiaozhi가 로봇 소리를 풀어 놓는 형식(16kHz, 16비트, 한 채널)



_OTHERS = re.compile(r"^\W*(엄마|아빠|형아|형|누나|언니|오빠|할머니|할아버지|선생님)\1*(?=[\s,.!?~]|$)")   # 부르는 말 뒤에 바로 띄어쓰기·쉼표(형광펜·선생님이 ✗)


def _to_someone_else(text):
    """'엄마, 이거 봐요'처럼 다른 사람을 부르며 시작하고 로봇 이름·부르는 말(설정 assistant 칸)이 없는 말은 로봇에게 한 말이 아니다.
    옆 사람끼리 나누는 말에 로봇이 끼어들지 않게 한다."""
    return bool(_OTHERS.match(text or "")) and not names.addressed(text)

class ASRProvider(SherpaProvider):
    def __init__(self, config: dict, delete_audio_file: bool):
        super().__init__(config, delete_audio_file)
        self._fix_language(config.get("language"))
        self.labeler = speaker.SpeakerLabeler(
            config.get("speaker"), log=lambda m: logger.bind(tag=TAG).warning(m)
        )
        state = "켜짐" if self.labeler.enabled else "꺼짐"
        logger.bind(tag=TAG).info(f"말한 사람 표시: {state} (등록 {len(set(self.labeler.names))}명, 기준 {len(self.labeler.names)}개)")
        self.prefix = prefix_fix.PrefixFixer(config.get("fix_prefix"))
        self.barge_in_owner_only = bool(config.get("barge_in_owner_only", True))
        self.hold = config.get("hold")
        if self.hold and hold is not None:
            hold.configure(self.hold)
        logger.bind(tag=TAG).info(f"부르는 말 보정: {'켜짐' if self.prefix.enabled else '꺼짐'}")

    async def _release_later(self, session_id, item):
        """들고 있던 조각을 release_s 초 동안 이어지는 말이 없으면 그대로 답한다. 그렇지 않으면 사용자가
        기다리는 동안 아무 일도 일어나지 않아 로봇이 멈춘 것처럼 보인다."""
        waited, step = hold._cfg["release_s"], 0.5
        await asyncio.sleep(waited)
        conn = body._conns.get(session_id) if body is not None else None
        if conn is None:
            logger.bind(tag=TAG).warning("이어 듣기 풀기 못 함: 연결을 찾지 못함")
            return
        # 말소리가 이어지는 중이면 그 말의 받아쓰기가 이어 붙이기를 기다린다. 그래도 max_wait_s 안에는 반드시 푼다.
        # 다른 소리로 기다리다 문장을 통째로 놓치지 않게 하려는 것이다
        while time.time() - getattr(conn, "sc_voice_at", 0) < 1.0 and waited < hold._cfg["max_wait_s"] - step:
            await asyncio.sleep(step)
            waited += step
        text = hold.release(session_id, item)
        if not text:
            return   # 그사이 다음 말에 이어 붙었다
        if body.listen_off(session_id):
            logger.bind(tag=TAG).info(f"듣기 꺼짐(얼굴 터치)이라 들고 있던 말 버림: {text}")
            return
        if _to_someone_else(text):
            logger.bind(tag=TAG).info(f"다른 사람을 부른 말이라 넘어감: {text}")
            return
        logger.bind(tag=TAG).info(f"이어 듣기 풀림: {waited:g}초 기다려 '{text}'(으)로 답함")
        try:
            from core.handle.receiveAudioHandle import startToChat
            await startToChat(conn, text)
        except Exception as e:
            logger.bind(tag=TAG).warning(f"이어 듣기 풀기 실패: {type(e).__name__}: {e}")

    async def handle_voice_stop(self, conn, asr_audio_task):
        """같은 말을 두 번 받아쓰지 않는다. 말 끝(VAD)으로 받아쓰는 동안 얼굴을 눌러 듣기를 멈추면
        원본 listen stop 처리가 아직 비우지 않은 같은 소리를 다시 넘겨 두 번 답한다(두 번째는 본인 확인이 빠져 거절 안내)."""
        pcm = b"".join(asr_audio_task)
        key, now = hashlib.md5(pcm[:32000]).hexdigest(), time.monotonic()
        last = getattr(conn, "_sc_voice_stop", None)
        if last and last[0] == key and now - last[1] < 5:
            logger.bind(tag=TAG).info("같은 말 다시 받아쓰기 막음(말 끝과 듣기 멈춤이 겹침)")
            return
        conn._sc_voice_stop = (key, now)
        return await super().handle_voice_stop(conn, asr_audio_task)

    def _fix_language(self, language):
        """SenseVoice 를 한 언어로 고정한다. 원본은 언어 자동 감지라 짧은 말이 다른 언어(일본어 등)로 적히기도 한다."""
        if not language or getattr(self, "model_type", "sense_voice") != "sense_voice":
            return
        try:
            import sherpa_onnx
            self.model = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                model=self.model_path, tokens=self.tokens_path, num_threads=2, sample_rate=16000,
                feature_dim=80, decoding_method="greedy_search", debug=False, use_itn=True, language=language)
            logger.bind(tag=TAG).info(f"받아쓰기 언어 고정: {language}")
        except Exception as e:   # 판이 달라 language 를 못 받으면 원본(자동 감지) 그대로
            logger.bind(tag=TAG).warning(f"받아쓰기 언어 고정 못 함: {type(e).__name__}: {e}")

    def _label(self, pcm_bytes):
        start = time.time()
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768
        label, score = self.labeler.label(samples, SAMPLE_RATE)
        return label, score, len(samples) / SAMPLE_RATE, time.time() - start

    async def speech_to_text(self, opus_data, session_id, artifacts=None):
        job, heard_label = None, None
        if self.labeler.enabled and artifacts is not None and artifacts.pcm_bytes:
            job = asyncio.get_running_loop().run_in_executor(None, self._label, artifacts.pcm_bytes)
        text, file_path = await super().speech_to_text(opus_data, session_id, artifacts)
        try:
            text, note = self.prefix.fix(text)
            if note:
                logger.bind(tag=TAG).info(f"부르는 말 보정: {note}")
        except Exception as e:
            logger.bind(tag=TAG).warning(f"부르는 말 보정 건너뜀: {e}")
        if job is not None:
            try:
                label, score, seconds, took = await job
                heard_label = label
                if text:
                    speaker.note(session_id, label, inherit=score is None)
                    shown = "-" if score is None else f"{score:.2f}"
                    logger.bind(tag=TAG).info(
                        f"말한 사람: {label} (점수 {shown}, 말 {seconds:.1f}초, 판정 {took:.2f}초)"
                    )
            except Exception as e:
                logger.bind(tag=TAG).warning(f"말한 사람 판정 건너뜀: {e}")
        if text and not re.search(r"[가-힣0-9]", text) and len(re.findall(r"[A-Za-z]{2,}", text)) < 2:
            # 한글·숫자가 없고 영어 낱말도 하나뿐인 받아쓰기('嗯。'·'Yeah.')는 잡음으로 버린다. 짧은 잡음을 이어 듣기가
            # 들고 있다가 풀면 엉뚱한 답을 한 번 더 한다. 영어 문장은 ko 고정에서도 영어로 받아 적히므로 남긴다.
            # 다 버리면 영어로 말할 때 반응이 없다
            logger.bind(tag=TAG).info(f"잡음으로 버림: {text}")
            return "", file_path
        if text and body is not None and body.listen_off(session_id):
            logger.bind(tag=TAG).info(f"듣기 꺼짐(얼굴 터치)이라 버림: {text}")
            return "", file_path
        if text and self.barge_in_owner_only and body is not None and body.is_speaking(session_id):
            core_text = re.sub(r"[\W_]+", "", text)
            if len(core_text) <= 2 or heard_label not in self.labeler.names:
                logger.bind(tag=TAG).info(f"말하는 중 들린 소리 버림: [{heard_label}] {text}")
                return "", file_path
        conn = body._conns.get(session_id) if body is not None else None
        manual = getattr(conn, "client_listen_mode", "") == "manual"
        if text and self.hold and hold is not None and manual:
            # 누르고 말하기(폰 화면 '다 말했어요', 가짜 로봇)는 사람이 말 끝을 직접 알렸다: 덜 끝난 말로 기다리지 않는다.
            # 들고 있던 조각이 있으면 붙여서 바로 낸다
            prev = hold._held.pop(session_id, None)
            if prev:
                text = f"{prev[0].rstrip(' .')} {text}".strip()
                logger.bind(tag=TAG).info(f"이어 붙임(누르고 말하기): '{text}'")
        elif text and self.hold and hold is not None:
            text, note = hold.take(session_id, text)
            if note:
                logger.bind(tag=TAG).info(note)
            if not text and hold.held(session_id) and hold._cfg["release_s"] > 0:
                asyncio.get_running_loop().create_task(self._release_later(session_id, hold.held(session_id)))
        if text and _to_someone_else(text):
            logger.bind(tag=TAG).info(f"다른 사람을 부른 말이라 넘어감: {text}")
            return "", file_path
        return text, file_path
