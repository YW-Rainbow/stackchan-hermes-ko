"""가짜 로봇: 음성 파일을 xiaozhi 서버에 로봇처럼 보내고 단계별 시간을 잰다.
사용: python fake_robot.py <음성파일> [음성파일 ...]
- 파일을 여러 개 주면 연결 하나로 차례로 보낸다(대화가 이어지는 실제 로봇과 같음). 답이 끝나면 PAUSE초 쉬고 다음 말.
- 주소는 환경 변수 XZ_URL(기본 ws://xiaozhi-esp32-server:8000/xiaozhi/v1/).
시간 기준점 = 마지막 음성 프레임을 보낸 순간(사람이 말을 끝낸 시점에 해당).
"""
import asyncio, json, os, subprocess, sys, time, uuid
import websockets

URL = os.environ.get('XZ_URL', 'ws://xiaozhi-esp32-server:8000/xiaozhi/v1/')
FRAME_MS = 60
PAUSE = float(os.environ.get('XZ_PAUSE', '2'))  # 말 사이 쉬는 시간(초). 분이 바뀌어도 세션이 유지되는지 볼 때 늘린다


def opus_packets(path):
    """ffmpeg로 16kHz 모노 Opus(60ms)를 만들고 Ogg에서 패킷만 꺼낸다."""
    ogg = subprocess.run(['ffmpeg', '-loglevel', 'error', '-i', path, '-ac', '1', '-ar', '16000',
                          '-c:a', 'libopus', '-b:a', '24k', '-frame_duration', str(FRAME_MS),
                          '-application', 'voip', '-f', 'ogg', '-'], capture_output=True, check=True).stdout
    pkts, cur, i = [], b'', 0
    while i < len(ogg):
        assert ogg[i:i + 4] == b'OggS'
        nseg = ogg[i + 26]
        segs = ogg[i + 27:i + 27 + nseg]
        j = i + 27 + nseg
        for s in segs:
            cur += ogg[j:j + s]; j += s
            if s < 255:
                pkts.append(cur); cur = b''
        i = j
    return pkts[2:]  # OpusHead, OpusTags 제외


async def turn(ws, path):
    pkts = opus_packets(path)
    await ws.send(json.dumps({'type': 'listen', 'state': 'start', 'mode': 'manual'}))
    for p in pkts:  # 실제 로봇처럼 60ms 간격으로 보낸다
        await ws.send(p); await asyncio.sleep(FRAME_MS / 1000)
    await ws.send(json.dumps({'type': 'listen', 'state': 'stop'}))
    t0 = time.time()
    first_audio, n_audio, marks = None, 0, []
    while True:
        try:
            m = await asyncio.wait_for(ws.recv(), 90)
        except (asyncio.TimeoutError, websockets.ConnectionClosed):
            marks.append((time.time() - t0, '연결 끊김/시간 초과'))
            break
        dt = time.time() - t0
        if isinstance(m, bytes):
            n_audio += 1
            if first_audio is None:
                first_audio = dt; marks.append((dt, '첫 소리(오디오 프레임)'))
            continue
        d = json.loads(m)
        label = d.get('type')
        if d.get('state'): label += '/' + d['state']
        if d.get('text'): label += ' ' + d['text'][:80]
        marks.append((dt, label))
        if d.get('type') == 'tts' and d.get('state') == 'stop':
            break
    for dt, l in marks:
        print(f'{dt:6.2f}s  {l}')
    print(f'오디오 프레임 {n_audio}개 ≈ {n_audio * FRAME_MS / 1000:.1f}초 분량, 보낸 음성 {len(pkts) * FRAME_MS / 1000:.1f}초', flush=True)


async def main(paths):
    hdr = {'device-id': 'aa:bb:cc:00:00:01', 'client-id': str(uuid.uuid4()), 'protocol-version': '1'}
    async with websockets.connect(URL, additional_headers=hdr, max_size=None) as ws:
        await ws.send(json.dumps({'type': 'hello', 'version': 1, 'transport': 'websocket',
                                  'audio_params': {'format': 'opus', 'sample_rate': 16000, 'channels': 1,
                                                   'frame_duration': FRAME_MS}}))
        print('hello <-', (await asyncio.wait_for(ws.recv(), 10))[:200])
        for n, path in enumerate(paths, 1):
            print(f'== {n}번째 말: {os.path.basename(path)}  ({time.strftime("%H:%M:%S")})', flush=True)
            await turn(ws, path)
            await asyncio.sleep(PAUSE)


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1:]))
