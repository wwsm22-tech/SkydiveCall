"""Fetch unmodified upstream model files only when building from source."""
from pathlib import Path
import hashlib
import urllib.request

FILES = {'3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx': ('https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx', '53cab20ba8f2eb2f6e2d89ecc18e88ef3222169b61b4419cbc13666744a4574b', 28281165),
    'decoder.int8.onnx': ('https://huggingface.co/kairess/ko-kws-zipformer-tiny/resolve/main/decoder.int8.onnx', '2869dbec007411fbc19f0106e2995033d7de068fffdee8880ba479a12130c4ed', 431885),
    'encoder.int8.onnx': ('https://huggingface.co/kairess/ko-kws-zipformer-tiny/resolve/main/encoder.int8.onnx', 'af27dc0c6513d84a310b300cd8757d95b24911e2374f8dc83af5162b4f28b331', 8481159),
    'gtcrn_simple.onnx': ('https://github.com/k2-fsa/sherpa-onnx/releases/download/speech-enhancement-models/gtcrn_simple.onnx', 'e77603ac0c23dac3227dd2d7135b3a585cbee2679048aecfa886657d3ae1b534', 535638),
    'joiner.int8.onnx': ('https://huggingface.co/kairess/ko-kws-zipformer-tiny/resolve/main/joiner.int8.onnx', '3c8d9607af03973f0ecf78ab7f152d8a8b6e9764cd2014f4273e8f14fa53e196', 393417),
    'tokens.txt': ('https://huggingface.co/kairess/ko-kws-zipformer-tiny/resolve/main/tokens.txt', '5ba64ac2c01404eb94393c844f8b009dff396dc286c79390cd9557b927f4e2ba', 20034)}
root = Path(__file__).resolve().parent / 'models'
for name, (url, expected, size) in FILES.items():
    path = root / name
    if path.is_file():
        data = path.read_bytes()
    else:
        print('Downloading', name, flush=True)
        with urllib.request.urlopen(url, timeout=90) as r:
            if not r.geturl().startswith('https://'):
                raise ValueError('HTTPS required')
            data = r.read(size+1)
    if len(data) != size or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError('Unexpected file: ' + name)
    if not path.exists():
        with path.open('xb') as f:
            f.write(data)
print('Verified all model files.')
