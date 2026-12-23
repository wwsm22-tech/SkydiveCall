"""Korean local keyword detector, owner verification and reference-audio veto."""
from collections import deque
from pathlib import Path
from queue import Empty, Full, Queue
import time

import numpy as np
import pyaudiowpatch as pa
import sherpa_onnx as sh
import webrtcvad

MODELS = Path(__file__).resolve().parent / "models"
SR = 16000
FRAME = 320
SPEAKER = "3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx"


def norm(a):
    return a / max(float(np.linalg.norm(a)), 1e-7)


def amplify(a):
    """Use one gain per clip so envelope, speaker and echo timing are preserved."""
    if len(a)==0:
        return a
    peak=float(np.max(abs(a)))
    return a * min(24., .58/max(.00001,peak)) if .00018 < peak < .58 else a


class AutoGain:
    def __init__(self):
        self.peak=0.

    def apply(self, frame):
        self.peak=max(float(np.max(abs(frame))), self.peak*.961)
        if self.peak < .00018:
            return frame
        return frame * max(1.,min(24.,.45/self.peak))


def trim(a):
    if not len(a):
        return a
    idx = np.nonzero(abs(a) > max(.002, float(np.max(abs(a))) * .05))[0]
    if len(idx) < 60:
        return a[:0]
    return a[max(0, idx[0]-640):idx[-1]+640]


def echo_score(a, ref):
    """Peak normalized cross-correlation, searching the sound card delay."""
    if not len(ref) or not len(a) or np.max(abs(ref)) < .0001:
        return 0.
    # Playback can start halfway through the mic window. Do not silently
    # discard a short but active loopback segment.
    if len(ref)<len(a):
        if len(ref)<1600:
            return 1.
        a,ref=ref,a
    # Low-pass and decimate to 8 kHz. Score only complete alignments.
    def reduce(x):
        y = x[:len(x)//2*2].reshape(-1, 2).mean(axis=1)
        return (y - y.mean()).astype('float64')
    x, y = reduce(a), reduce(ref)
    n = len(x)
    size = 1 << (len(y) + n - 1).bit_length()
    corr = np.fft.irfft(np.fft.rfft(y, size) * np.conj(np.fft.rfft(x, size)), size)
    energy = np.r_[0., np.cumsum(y*y)]
    denom = np.sqrt(np.maximum(energy[n:] - energy[:-n], 1.e-10) * (x @ x) + 1.e-15)
    return float(np.max(abs(corr[:len(denom)]) / denom))


def speech_window(x):
    """Clip steady noise around a word without cutting its leading consonant."""
    if len(x)<3200:
        return x
    rms=np.sqrt(np.mean(x[:len(x)//160*160].reshape(-1,160)**2,axis=1))
    floor=np.quantile(rms,.18)
    where=np.flatnonzero(rms>max(floor*2.3,rms.max()*.065))
    if len(where)<6:
        return x
    return x[max(0,where[0]-10)*160:(where[-1]+8)*160]


class Models:
    def __init__(self):
        self.kws = sh.KeywordSpotter(
            tokens=str(MODELS/'tokens.txt'), keywords_file=str(MODELS/'wake.txt'),
            num_threads=2, num_trailing_blanks=1,
            **{k:str(MODELS/(k+'.int8.onnx')) for k in ('encoder','decoder','joiner')})
        self.sv = sh.SpeakerEmbeddingExtractor(
            sh.SpeakerEmbeddingExtractorConfig(model=str(MODELS/SPEAKER), num_threads=2))
        config = sh.OfflineSpeechDenoiserConfig()
        config.model.gtcrn.model = str(MODELS/'gtcrn_simple.onnx')
        self.denoiser = sh.OfflineSpeechDenoiser(config)
        self.short = sh.OnlineRecognizer.from_transducer(
            tokens=str(MODELS/'tokens.txt'),num_threads=2,decoding_method='modified_beam_search',
            hotwords_file=str(MODELS/'shortwords.txt'),hotwords_score=4.5,max_active_paths=6,
            **{k:str(MODELS/(k+'.int8.onnx')) for k in ('encoder','decoder','joiner')})
        self.reset()

    def reset(self):
        self.stream = self.kws.create_stream()
        self.boost = AutoGain()

    def keyword(self, a):
        self.stream.accept_waveform(SR, self.boost.apply(a))
        while self.kws.is_ready(self.stream):
            self.kws.decode_stream(self.stream)
            if self.kws.get_result(self.stream):
                self.reset()
                return True
        return False

    def retry(self,clip):
        # A quiet word after a loud sound can be missed by the streaming gain.
        # Re-evaluate *only* a finished speech segment at a constant level.
        # The original audio is still used for speaker and playback verification.
        if len(clip)<6900 or np.max(abs(clip)) < .00018:
            return False
        clean=trim(np.asarray(self.denoiser.run(amplify(clip),SR).samples,dtype=np.float32))
        if len(clean)<5200:
            return False
        s=self.kws.create_stream()
        s.accept_waveform(SR,np.pad(amplify(clean),(1600,9600)))
        while self.kws.is_ready(s):
            self.kws.decode_stream(s)
            if self.kws.get_result(s):
                self.reset()
                return True
        return False

    def clean(self,clip):
        # Keep the original for the echo test. Never store either waveform.
        return np.asarray(self.denoiser.run(amplify(clip),SR).samples,dtype=np.float32)

    def isolated(self,clip):
        match=self._word(clip)
        if match or len(clip)<4160 or float(np.max(abs(clip)))<.00018:
            return match
        # Quiet phrases and steady ambient noise can spoil the end boundaries.
        if float(np.max(abs(clip))) < .15 or len(trim(amplify(clip)))>SR:
            return self._word(clip,0) or self._word(self.clean(clip),480)
        return None

    def _word(self,clip,pad=1600):
        # A complete short utterance only, never a substring such as "스카이프".
        # The recognizer's text stays in memory and is neither sent nor logged.
        voice=trim(amplify(clip))
        if not 4160<=len(voice)<=23040:
            return None
        s=self.short.create_stream()
        s.accept_waveform(SR,np.pad(amplify(clip),(pad,9600)))
        while self.short.is_ready(s):
            self.short.decode_stream(s)
        word=''.join(self.short.get_result(s).split())
        if word in ('스카이다이브','스스카이다이브'):
            return 'long'
        if len(voice)>SR*1.18:
            return None
        # Handle final nasal and devoiced initial consonants in the Korean model.
        if word in ('스카이','스카인','스스카이','승카인','층카이'):
            return 'sky'
        if word in ('다이브','타이브'):
            return 'dive'
        return None

    def embedding(self, a):
        a = trim(a)
        if len(a) < 4160:
            return None
        s = self.sv.create_stream()
        s.accept_waveform(SR, a)
        s.input_finished()
        if not self.sv.is_ready(s):
            return None
        vec = norm(np.asarray(self.sv.compute(s), dtype=np.float32))
        return vec if np.all(np.isfinite(vec)) else None


def verify(model, samples, reference, owner, wake=False, short=False):
    x = trim(amplify(samples))
    if len(x) < (4160 if short else 6900 if wake else 4800):
        return 'short', None
    if echo_score(x, reference) >= .19:
        return 'speaker', None
    v = model.embedding(x)
    if v is None:
        return 'short', None
    if owner is not None:
        score = float(owner @ v)
        # Retry an uncertain match using speech separated from ambient noise.
        # Do not lower the owner threshold or retry a playback veto.
        if wake and .24 <= score < .44 and hasattr(model,'clean'):
            clean=trim(amplify(speech_window(samples)))
            if len(clean)>=(4160 if short else 6900):
                clearer=model.embedding(amplify(clean))
                if clearer is not None and float(owner @ clearer)>=.44:
                    return 'mine',clearer
        if score < (.44 if wake else .39):
            return 'other', None
    return 'mine', v


class AudioInterrupted(RuntimeError):
    pass


class Audio:
    """WASAPI shared streams. Nothing is written to disk."""
    def __init__(self):
        self.buf = deque(maxlen=115)
        self.ref = deque(maxlen=155)
        self.q = Queue(maxsize=55)
        self.vad = webrtcvad.Vad(2)
        self.boost = AutoGain()
        self.voices = deque(maxlen=60)
        self.level = 0
        self.streams = []
        self.pa = None

    def __enter__(self):
        try:
            self.pa = pa.PyAudio()
            mic = self.pa.get_default_wasapi_device(d_in=True)
            loop = self.pa.get_default_wasapi_loopback()
            if mic.get('isLoopbackDevice') or mic['index'] == loop['index']:
                raise RuntimeError("윈도우 기본 입력을 실제 마이크로 바꿔 주세요.")
            self.devices = mic['name']+'  /  '+loop['name'].split(' [Loopback]')[0]
            for device, is_ref in [(loop, True), (mic, False)]:
                rate = int(device['defaultSampleRate'])
                ch = int(device['maxInputChannels'])
                self.streams.append(self.pa.open(
                    format=pa.paInt16, channels=ch, rate=rate, input=True,
                    input_device_index=device['index'], frames_per_buffer=rate//50,
                    stream_callback=self.callback(ch, is_ref)))
            return self
        except BaseException:
            self.__exit__()
            raise

    def __exit__(self, *args):
        for st in self.streams:
            try:
                st.close()
            except OSError:
                pass
        if self.pa:
            self.pa.terminate()

    def reopen(self):
        """Open the current default devices again after one of them disappeared."""
        self.__exit__()
        self.streams=[]
        self.pa=None
        self.flush()
        self.ref.clear()
        try:
            self.__enter__()
        except BaseException:
            self.streams=[]
            self.pa=None
            raise

    def callback(self, ch, is_ref):
        def on_pcm(data, frames, timestamp, flags):
            if not data or not frames:
                return None, pa.paContinue
            raw = np.frombuffer(data, dtype='<i2').reshape(-1,ch)
            if ch>1 and not is_ref:
                # Some USB devices only carry the mic on one of the two channels.
                a=raw[:,np.argmax(np.sum(raw.astype('float32')**2,axis=0))].astype('float32')
            else:
                a=raw.mean(axis=1)
            if frames % FRAME == 0:
                a = a.reshape(FRAME,-1).mean(axis=1)
            else:
                a = np.interp(np.arange(FRAME)*frames/FRAME, np.arange(frames), a)
            a = (a/32768.).astype(np.float32)
            when = time.monotonic()
            if is_ref:
                self.ref.append((when, a))
            else:
                try:
                    self.q.put_nowait((when, a))
                except Full:
                    pass
            return None, pa.paContinue
        return on_pcm

    def frame(self):
        if not all(s.is_active() for s in self.streams):
            raise AudioInterrupted("소리 장치가 바뀌었습니다. 기본 장치를 확인하고 다시 시작하세요.")
        try:
            when, a = self.q.get(timeout=1.2)
        except Empty:
            raise AudioInterrupted("마이크 입력이 없습니다. 장치와 마이크 권한을 확인하세요.")
        if time.monotonic() - when > .35:
            self.flush()
            return None
        self.buf.append(a)
        boosted=self.boost.apply(a)
        power = float(np.sqrt(boosted @ boosted / FRAME))
        self.level = max(self.level-5,min(100, round(power*800)))
        voiced = self.vad.is_speech((boosted*32767).astype('<i2').tobytes(), SR)
        self.voices.append(bool(voiced and power > .0014))
        return a

    def flush(self):
        self.buf.clear()
        self.voices.clear()
        self.boost=AutoGain()
        self.vad=webrtcvad.Vad(2)
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except Empty:
                break

    def samples(self, seconds):
        frames = list(self.buf)[-round(seconds*50):]
        return np.concatenate(frames) if frames else np.empty(0,dtype=np.float32)

    def reference(self):
        t = time.monotonic()
        refs = tuple(self.ref)
        if not refs or t-refs[-1][0] > 3.1:
            return np.zeros(SR*3,dtype=np.float32)
        return np.concatenate([a for _,a in refs])


class Presence:
    """Someone is speaking a command. Used only to postpone closing an unused session."""
    def __init__(self):
        self.check=0.

    def update(self, now, audio, models, owner, strict=False):
        if now<self.check or sum(list(audio.voices)[-25:])<8:
            return False
        self.check=now+.3
        x=audio.samples(.9)
        clean=trim(amplify(x))
        if len(clean)<3200:
            return False
        if echo_score(clean,audio.reference())<.19 and not strict:
            return True
        # Speech over a video still counts when it matches the registered voice.
        v=models.embedding(clean)
        return v is not None and owner is not None and float(owner@v)>=.39


class Followup:
    """Verify speech onset near task completion. Silence or a VAD alone never cancels."""
    def __init__(self):
        self.start = None
        self.check = 0.
        self.matched = False
        self.last_voice = 0.

    def update(self, now, audio, models, owner):
        recent = list(audio.voices)[-5:]
        if recent and recent[-1]:
            self.last_voice = now
            if self.start is None:
                self.start = now - .04
        if self.start is None:
            return False, False
        age = now-self.start
        if now-self.last_voice > .18 and age < .25:
            self.start = None
            return False, False
        if age >= .34 and now >= self.check:
            self.check = now+.13
            x = audio.samples(min(.90, age+.06))
            verdict, _ = verify(models, x, audio.reference(), owner)
            if verdict == 'mine':
                self.matched = True
        mine = self.matched and now-self.last_voice < .20
        candidate = not self.matched and age < .58 and now-self.last_voice < .16
        if now-self.last_voice > .2:
            self.start, self.matched = None, False
        return mine, candidate
