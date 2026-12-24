"""스택찬 듣기 연결: 받아쓰기는 xiaozhi 기본 sherpa 연결 그대로 쓰고, 말한 사람 판정만 더한다.

- 판정은 받아쓰기와 동시에 돌려 늘어나는 시간을 줄인다.
- 판정 결과는 core/stackchan/speaker.py에 적어 두고, 두뇌 연결(llm/hermes)이 사용자 말 앞에 이름표로 붙인다.
- 모델·등록 파일·기준값은 설정(data/.config.yaml)의 ASR 항목 speaker 칸에서만 정한다.
- 판정이 실패해도 받아쓰기 결과는 그대로 돌려준다.
- 받아 적은 글 맨 앞의 부르는 말 오인식은 설정 fix_prefix 칸대로 고친다(core/stackchan/prefix_fix.py).
- 로봇이 말하는 중에 들어온 말은 등록한 사람 목소리이고 세 글자 이상일 때만 넘긴다. 로봇이 말하면서 듣는(끼어들기) 펌웨어에서
  에코가 덜 지워진 자기 목소리·잡음·다른 사람 말이 로봇 말을 끊지 않게 하려는 것이다. 설정 barge_in_owner_only 로 끈다.
- 말 겹침(설정 barge.enabled, 기본 꺼짐, realtime 듣기만): 말소리가 이어지면 받아쓰기 전에 로봇 말을 먼저 멈춘다(custom/stackchan/barge.py).
  그 말은 위 거르기 대신 이름표·문지기를 거치고, 짧은 말이어도 직전 말의 이름표를 이어받지 않는다. '그만'류는 멈추기만 한다.
- 받아쓰기: 0.9.9 부터는 원본의 받아쓰기(_decode)를 원본처럼 asyncio.to_thread 로 부른다(decode_in_thread 값과 상관없음).
  0.9.8 원본은 async 안에서 동기로 돌려 그동안 로봇에 보낼 소리가 멈추므로, decode_in_thread 가 true 면 전용 스레드 하나에서 돌린다.
- 이 파일의 기록에는 받아쓴 글과 예외 내용을 남기지 않는다. 이유·글자 수·시간만 적는다.
- 대화 박자(설정 barge.rhythm_enabled, 기본 꺼짐, realtime 듣기만, custom/stackchan/rhythm.py): 문장 끝맺음으로 끝난 짧은 말은
  들고 기다리지 않고, 들고 있는 조각은 다음 말을 받아쓰는 동안 풀지 않는다. 이어 붙인 말의 이름표는 조각들의 판정을 합친다.
  멈춤('그만'류) 뒤에는 들고 있던 조각을 버린다. 턴마다 말끝→인식→첫 소리 시간을 숫자 한 줄로 남긴다.
- 여러 사람(설정 barge.multi.enabled, 기본 꺼짐): 로봇 말과 겹치지 않은 [다른 사람] 판정을 barge 에 알린다. 여러 사람 상태면
  소리로는 멈추지 않고(multi.sound_stop 기본 false) 소유자 말 빠른 판정과 받아쓰기 뒤의 말로만 멈춘다. '그만'류는 누가 말했든 멈추기만,
  로봇이 말하는 중 부르는 말(설정 assistant.call_words)로 시작하거나 끝나는 말은 누가 말했든 멈추고 문지기로 넘긴다(이름표는 그대로).
  그 밖의 겹친 비소유자 말은 기존처럼 버린다(barge_in_owner_only).
"""
import asyncio
import concurrent.futures
import hashlib
import os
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
try:  # 말 겹침 때 먼저 멈추기(custom/stackchan/barge.py). 없으면 꺼진 것과 같다.
    from core.stackchan import barge
except ImportError:
    barge = None
try:  # 대화 박자(custom/stackchan/rhythm.py). 없으면 꺼진 것과 같다.
    from core.stackchan import rhythm
except ImportError:
    rhythm = None
from core.providers.asr.sherpa_onnx_local import ASRProvider as SherpaProvider

TAG = __name__
logger = setup_logging()
SAMPLE_RATE = 16000   # xiaozhi가 로봇 소리를 풀어 놓는 형식(16kHz, 16비트, 한 채널)
OFFICIAL_DECODE = hasattr(SherpaProvider, "_decode")   # 0.9.9: 원본이 받아쓰기를 루프 밖에서 돌린다
_decoder = []   # 0.9.8 받아쓰기 전용 스레드 하나(모델을 연결끼리 나눠 쓰므로 한 번에 하나씩, 원본과 같은 순서)


def _decode_pool():
    if not _decoder:
        _decoder.append(concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="sherpa_ko_decode"))
    return _decoder[0]


def _size(text):
    """기록용: 받아쓴 글 대신 글자 수."""
    return f"{len(text or '')}자"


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
        self.decode_in_thread = bool(config.get("decode_in_thread", False))   # 0.9.8 에서만 쓴다
        self.barge_on = bool(barge is not None and barge.configure(config.get("barge"), log=lambda m: logger.bind(tag=TAG).info(m)))
        logger.bind(tag=TAG).info(f"말 겹침 먼저 멈추기: {'켜짐' if self.barge_on else '꺼짐'}, "
                                  f"받아쓰기: {'원본 스레드' if OFFICIAL_DECODE else '전용 스레드' if self.decode_in_thread else '원본(루프 안)'}")
        self.multi = bool(self.barge_on and barge.multi_enabled())
        if self.multi and self.labeler.enabled:   # 소유자 말 빠른 멈춤: 판정기가 판정하는 최소 길이(min_seconds)만큼 모이면 한 번
            barge.set_judge(self._owner_voice, self.labeler.min_seconds * 1000)
        if self.barge_on:
            sound = ("(소리 멈춤 " + ("켜짐" if barge._cfg["multi"]["sound_stop"] else "꺼짐") + ")") if self.multi else ""
            fast = (f"(소유자 말 빠른 판정 {self.labeler.min_seconds:g}초부터)" if self.multi and self.labeler.enabled else "")
            logger.bind(tag=TAG).info(f"여러 사람 멈춤 기준: {'켜짐' if self.multi else '꺼짐'}{sound}{fast}")
        barge_cfg = config.get("barge") if isinstance(config.get("barge"), dict) else {}
        self.rhythm = bool(rhythm is not None and rhythm.configure(barge_cfg.get("rhythm_enabled", False),
                                                                   log=lambda m: logger.bind(tag=TAG).info(m)))
        logger.bind(tag=TAG).info(f"대화 박자(realtime): {'켜짐' if self.rhythm else '꺼짐'}")

    def _rhythm(self, conn):
        return bool(self.rhythm and rhythm.active(conn))

    async def receive_audio(self, conn, pcm_frame, audio_have_voice):
        if self.rhythm:
            rhythm.heard(conn, audio_have_voice)
        if self.barge_on:
            try:
                await barge.feed(conn, pcm_frame, audio_have_voice)
            except Exception as e:   # 멈추기가 실패해도 듣기는 이어간다
                logger.bind(tag=TAG).warning(f"끼어들기 건너뜀: {type(e).__name__}")
        return await super().receive_audio(conn, pcm_frame, audio_have_voice)

    async def _release_later(self, session_id, item):
        """들고 있던 조각을 release_s 초 동안 이어지는 말이 없으면 그대로 답한다. 그렇지 않으면 사용자가
        기다리는 동안 아무 일도 일어나지 않아 로봇이 멈춘 것처럼 보인다.
        대화 박자에서 취소되면 만들 때 단 _release_cancelled 가 치운다(처음 돌기 전에 취소되면 이 함수 안 except 는 돌지 않는다)."""
        waited, step = hold._cfg["release_s"], 0.5
        await asyncio.sleep(waited)
        conn = body._conns.get(session_id) if body is not None else None
        if conn is None:
            if self.rhythm:
                hold.release(session_id, item)   # 대화 박자: 끊긴 연결의 조각은 치운다
            logger.bind(tag=TAG).warning("이어 듣기 풀기 못 함: 연결을 찾지 못함")
            return
        rh = self._rhythm(conn)
        if rh:
            # 대화 박자: 다음 말이 시작됐거나(VAD 말소리) 그 말을 받아쓰는 중이면 기다린다. 최근 1초 VAD 만 보면
            # 받아쓰는 동안 조각이 먼저 풀려 같은 말에 두 번 답할 수 있다. 말소리만 이어지면 max_wait_s 에 푼다
            step = 0.1
            while rhythm.speaking_again(conn) and waited < hold._cfg["max_wait_s"] - step:
                await asyncio.sleep(step)
                waited += step
            # max_wait_s 가 됐는데 다음 말을 받아쓰는 중이면 그 받아쓰기가 이어 붙이도록 hold_limit 까지만 더 기다린다.
            # 먼저 따로 답하면 같은 말에 두 번 답한다. 나이는 벽시계로 재서 hold.take(max_age)와 맞춘다
            limit = rhythm.hold_limit(hold._cfg["max_wait_s"]) - step
            while rhythm.state(conn)["busy"] and hold.held(session_id) is item and time.time() - item[1] < limit:
                await asyncio.sleep(step)
                waited += step
        else:
            # 말소리가 이어지는 중이면 그 말의 받아쓰기가 이어 붙이기를 기다린다. 그래도 max_wait_s 안에는 반드시 푼다.
            # 다른 소리로 기다리다 문장을 통째로 놓치지 않게 하려는 것이다
            while time.time() - getattr(conn, "sc_voice_at", 0) < 1.0 and waited < hold._cfg["max_wait_s"] - step:
                await asyncio.sleep(step)
                waited += step
        text = hold.release(session_id, item)
        if not text:
            return   # 그사이 다음 말에 이어 붙었다
        if rh:   # 그사이 버려진 소리(잡음 등)의 이름표가 아니라 이 조각의 판정으로 답한다
            st = rhythm.state(conn)
            lab, st["held"] = st["held"], None
            if lab and lab[0]:
                speaker.note(session_id, lab[0], inherit=not lab[1] and not lab[2], barge=lab[2])
        if body.listen_off(session_id):
            logger.bind(tag=TAG).info(f"듣기 꺼짐(얼굴 터치)이라 들고 있던 말 버림: {_size(text)}")
            return
        if _to_someone_else(text):
            logger.bind(tag=TAG).info(f"다른 사람을 부른 말이라 넘어감: {_size(text)}")
            return
        logger.bind(tag=TAG).info(f"이어 듣기 풀림: {waited:g}초 기다려 {_size(text)}로 답함")
        if rh:
            rhythm.mark(conn, "chat")
        try:
            from core.handle.receiveAudioHandle import startToChat
            await startToChat(conn, text)
        except Exception as e:
            logger.bind(tag=TAG).warning(f"이어 듣기 풀기 실패: {type(e).__name__}")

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
        # 이 말의 정보는 차례를 기다리기 전에 잡고, 연결의 표시(speech_to_text 가 읽음)에는 제 차례에 적는다
        barged = bool(self.barge_on and barge.take(conn))   # 이 말이 로봇 말을 멈추게 했나
        overlap = barge.overlapped(conn) if self.multi else True   # 로봇 말과 겹쳤나(겹친 말의 [다른 사람] 판정은 여러 사람 상태에 세지 않는다)
        speaking = getattr(conn, "client_is_speaking", False)
        rh = self._rhythm(conn)
        if rh:
            rhythm.busy(conn, 1)   # 기다리거나 받아쓰는 중: 들고 있던 조각을 풀지 않는다(_release_later)
        # 원본 flush_pending_voice_stop(0.9.9)·listen stop 은 앞말을 기다리지 않는다. 연결마다 받아쓰기부터 두뇌로 넘기기까지 차례를 지킨다
        lock = conn._sc_voice_lock = getattr(conn, "_sc_voice_lock", None) or asyncio.Lock()
        try:
            async with lock:
                conn._sc_barge_utt = barged
                if self.multi:
                    conn._sc_utt_overlap = overlap
                # 기다리는 사이 앞말의 답이 시작됐을 뿐이면 로봇이 말하는 중에 들린 소리로 버리지 않는다
                conn._sc_utt_before_reply = not speaking and getattr(conn, "client_is_speaking", False)
                if rh:
                    rhythm.turn_start(conn)
                return await super().handle_voice_stop(conn, asr_audio_task)
        finally:
            if rh:
                rhythm.busy(conn, -1)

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
            logger.bind(tag=TAG).warning(f"받아쓰기 언어 고정 못 함: {type(e).__name__}")

    def _owner_voice(self, pcm_bytes):
        """여러 사람 상태의 빠른 멈춤용(루프 밖 스레드에서 돈다): 등록한 목소리로 판정되면 True. 기준값은 말 끝 판정과 같다."""
        return self._label(pcm_bytes)[0] in self.labeler.names

    def _label(self, pcm_bytes):
        start = time.time()
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768
        label, score = self.labeler.label(samples, SAMPLE_RATE)
        return label, score, len(samples) / SAMPLE_RATE, time.time() - start

    def _decode_pcm(self, pcm_bytes):
        """0.9.8 전용: 원본 speech_to_text 의 받아쓰기와 같다. 파일 대신 같은 PCM 을 바로 쓴다."""
        pcm_bytes = pcm_bytes[: len(pcm_bytes) // 2 * 2]
        samples = np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768
        s = self.model.create_stream()
        s.accept_waveform(SAMPLE_RATE, samples)
        self.model.decode_stream(s)
        return s.result.text

    def _decode_unsaved(self, pcm_bytes, session_id):
        """파일 없이 소리만 온 호출: 원본 _decode 가 읽을 임시 파일을 만들고 읽은 뒤 지운다(취소돼도 이 스레드는 끝까지 돌아 지운다)."""
        path = self.save_audio_to_file([pcm_bytes], session_id)
        try:
            return self._decode(path)
        finally:
            os.remove(path)

    async def _transcribe_official(self, session_id, artifacts):
        """0.9.9: 원본 speech_to_text 와 같은 처리. 원본은 받아쓴 글과 예외 내용을 기록하므로 _decode 를 바로 부른다."""
        if artifacts is None or not (artifacts.file_path or artifacts.pcm_bytes):
            return "", None
        start = time.monotonic()
        try:
            if artifacts.file_path:
                text = await asyncio.to_thread(self._decode, artifacts.file_path)
            else:
                text = await asyncio.to_thread(self._decode_unsaved, artifacts.pcm_bytes, session_id)
        except Exception as e:
            logger.bind(tag=TAG).error(f"받아쓰기 실패: {type(e).__name__}")
            return "", artifacts.file_path
        logger.bind(tag=TAG).debug(f"받아쓰기 {time.monotonic() - start:.3f}초, 말 {len(artifacts.pcm_bytes or b'') / 2 / SAMPLE_RATE:.1f}초")
        return text, artifacts.file_path

    async def _transcribe(self, opus_data, session_id, artifacts):
        if OFFICIAL_DECODE:
            return await self._transcribe_official(session_id, artifacts)
        if not self.decode_in_thread or artifacts is None or not artifacts.pcm_bytes:
            return await super().speech_to_text(opus_data, session_id, artifacts)
        start = time.monotonic()
        try:
            text = await asyncio.get_running_loop().run_in_executor(_decode_pool(), self._decode_pcm, artifacts.pcm_bytes)
        except Exception as e:
            logger.bind(tag=TAG).error(f"받아쓰기 실패(루프 밖): {type(e).__name__}")
            return "", artifacts.file_path
        logger.bind(tag=TAG).debug(f"받아쓰기 {time.monotonic() - start:.3f}초(루프 밖), 말 {len(artifacts.pcm_bytes) / 2 / SAMPLE_RATE:.1f}초")
        return text, artifacts.file_path

    async def speech_to_text(self, opus_data, session_id, artifacts=None):
        job, heard_label, heard = None, None, None
        conn = body._conns.get(session_id) if body is not None else None
        rh = self._rhythm(conn)
        barged = bool(conn is not None and getattr(conn, "_sc_barge_utt", False))
        if barged:
            conn._sc_barge_utt = False
        overlap = getattr(conn, "_sc_utt_overlap", True) if self.multi and conn is not None else True
        if self.multi and conn is not None:
            conn._sc_utt_overlap = True   # 한 번 읽으면 지운다(모르는 말은 겹친 것으로 보고 세지 않는다)
        if self.labeler.enabled and artifacts is not None and artifacts.pcm_bytes:
            job = asyncio.get_running_loop().run_in_executor(None, self._label, artifacts.pcm_bytes)
        text, file_path = await self._transcribe(opus_data, session_id, artifacts)
        if rh:
            rhythm.mark(conn, "asr")
        try:
            text, note = self.prefix.fix(text)
            if note:
                logger.bind(tag=TAG).info("부르는 말 보정: 맨 앞 오인식을 고침")
        except Exception as e:
            logger.bind(tag=TAG).warning(f"부르는 말 보정 건너뜀: {type(e).__name__}")
        if (text and self.multi and not barged and body is not None and body.is_speaking(session_id) and barge.watching(conn)
                and barge.calls_robot(text) and not barge.stop_only(text) and not barge.echo_of_robot(conn, text)):
            # 여러 사람 칸: 로봇을 부른 말은 누가 말했든 멈추고 끼어든 말처럼 문지기로 넘긴다(이름표는 그대로, 이어받기 없음)
            await barge.stop(conn, "부르는 말이라 받아쓰기 뒤에 멈춤, 문지기로 넘김")
            barged = True
        if job is not None:
            try:
                label, score, seconds, took = await job
                heard_label = label
                heard = (label, score is not None, barged)   # 대화 박자: 이어 붙일 때 이름표 합치기(rhythm.join_label)
                if self.multi:   # 로봇 말과 겹치지 않은 한국어 말의 [다른 사람] 판정만 여러 사람 상태에 센다
                    barge.heard(conn, label == self.labeler.other_label and bool(re.search(r"[가-힣]", text or "")), overlap)
                if text:
                    # 끼어든 말은 짧아도 직전 말의 이름표를 이어받지 않는다(멈춤은 본인 확인이 아니다)
                    speaker.note(session_id, label, inherit=score is None and not barged, barge=barged)
                    shown = "-" if score is None else f"{score:.2f}"
                    logger.bind(tag=TAG).info(
                        f"말한 사람: {label} (점수 {shown}, 말 {seconds:.1f}초, 판정 {took:.2f}초)"
                    )
            except Exception as e:
                logger.bind(tag=TAG).warning(f"말한 사람 판정 건너뜀: {type(e).__name__}")
        if text and not re.search(r"[가-힣0-9]", text) and len(re.findall(r"[A-Za-z]{2,}", text)) < 2:
            # 한글·숫자가 없고 영어 낱말도 하나뿐인 받아쓰기('嗯。'·'Yeah.')는 잡음으로 버린다. 짧은 잡음을 이어 듣기가
            # 들고 있다가 풀면 엉뚱한 답을 한 번 더 한다. 영어 문장은 ko 고정에서도 영어로 받아 적히므로 남긴다.
            # 다 버리면 영어로 말할 때 반응이 없다
            logger.bind(tag=TAG).info(f"잡음으로 버림: {_size(text)}")
            return "", file_path
        if text and body is not None and body.listen_off(session_id):
            logger.bind(tag=TAG).info(f"듣기 꺼짐(얼굴 터치)이라 버림: {_size(text)}")
            return "", file_path
        if text and barged:
            echo = barge.echo_of_robot(conn, text)
            if echo or barge.stop_only(text):
                why = "로봇 말과 같아 남은 소리로 봄" if echo else "멈추라는 말이라 멈추기만 함"
                logger.bind(tag=TAG).info(f"끼어든 말 {why}: [{heard_label}]")   # 받아 적은 글은 남기지 않는다
                speaker.forget(session_id)
                if rh and not echo:
                    self._drop_held(conn, session_id)
                return "", file_path
        elif (text and self.barge_on and body is not None and body.is_speaking(session_id) and barge.watching(conn)
              and barge.stop_only(text) and not barge.echo_of_robot(conn, text)):
            await barge.stop(conn, f"소리가 짧아 받아쓰기 뒤에 멈춤, 답하지 않음: [{heard_label}]")
            speaker.forget(session_id)
            if rh:
                self._drop_held(conn, session_id)
            return "", file_path
        if (text and self.barge_in_owner_only and not barged and body is not None and body.is_speaking(session_id)
                and not getattr(conn, "_sc_utt_before_reply", False)):
            core_text = re.sub(r"[\W_]+", "", text)
            if len(core_text) <= 2 or heard_label not in self.labeler.names:
                logger.bind(tag=TAG).info(f"말하는 중 들린 소리 버림: [{heard_label}] {_size(text)}")
                return "", file_path
        manual = getattr(conn, "client_listen_mode", "") == "manual"
        if text and self.hold and hold is not None and manual:
            # 누르고 말하기(폰 화면 '다 말했어요', 가짜 로봇)는 사람이 말 끝을 직접 알렸다: 덜 끝난 말로 기다리지 않는다.
            # 들고 있던 조각이 있으면 붙여서 바로 낸다
            prev = hold._held.pop(session_id, None)
            if prev:
                text = f"{prev[0].rstrip(' .')} {text}".strip()
                logger.bind(tag=TAG).info(f"이어 붙임(누르고 말하기): {_size(text)}")
        elif text and self.hold and hold is not None:
            prev = hold.held(session_id) if rh else None
            age = rhythm.hold_limit(hold._cfg["max_wait_s"]) if rh else None   # 받아쓰는 동안 늘린 만큼(_release_later)
            joined = prev is not None and time.time() - prev[1] <= age
            text, note = hold.take(session_id, text, done_check=rh, max_age=age)
            if note:
                logger.bind(tag=TAG).info(re.sub(r"'.*'", lambda m: _size(m[0][1:-1]), note, flags=re.S))   # 따옴표 안이 받아쓴 글
            if rh:
                self._join_label(conn, session_id, joined, heard, text)
            if not text and hold.held(session_id) and hold._cfg["release_s"] > 0:
                item = hold.held(session_id)
                task = asyncio.get_running_loop().create_task(self._release_later(session_id, item))
                if rh:
                    task.add_done_callback(lambda t: self._release_cancelled(t, conn, session_id, item))
        if text and _to_someone_else(text):
            logger.bind(tag=TAG).info(f"다른 사람을 부른 말이라 넘어감: {_size(text)}")
            return "", file_path
        if text and rh:
            rhythm.mark(conn, "chat")
        return text, file_path

    def _join_label(self, conn, session_id, joined, heard, text):
        """대화 박자: 이어 붙인 말의 이름표를 조각들의 판정으로 정한다(서로 다른 사람 조각을 합쳐 권한이 오르지 않게)."""
        st = rhythm.state(conn)
        lab = rhythm.join_label(st["held"], heard, self.labeler.unsure_label, self.labeler.names) if joined else heard
        if text:
            st["held"] = None
            if joined and lab and lab[0] and lab != heard:
                speaker.note(session_id, lab[0], inherit=not lab[1] and not lab[2], barge=lab[2])
                logger.bind(tag=TAG).info(f"이어 붙인 말 이름표: {lab[0]}")
        elif hold.held(session_id) is not None:
            st["held"] = lab

    @staticmethod
    def _release_cancelled(task, conn, session_id, item):
        """대화 박자: 풀기 타이머가 취소되면(연결 종료·서버 끄기) 그 타이머가 맡은 조각만 치운다.
        만들 때 잡아 둔 item 그대로일 때만 지워, 그사이 새로 들고 있는 조각은 건드리지 않는다."""
        if task.cancelled() and hold.release(session_id, item) is not None:
            rhythm.state(conn)["held"] = None

    def _drop_held(self, conn, session_id):
        """대화 박자: 멈춤 뒤에는 그 전에 들고 있던 조각을 답하지 않는다(묵은 조각 재생 막기)."""
        if hold is not None and hold._held.pop(session_id, None):
            rhythm.state(conn)["held"] = None
            logger.bind(tag=TAG).info("멈춤 뒤라 들고 있던 조각 버림")
