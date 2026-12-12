import json
from pathlib import Path
import shutil
import wave

from fastapi import HTTPException
import pytest

from amazing_tts import audio, web
from amazing_tts.preview import build
from amazing_tts.voices import initial_cast, merge_cast


class Tone:
    version = 'tone'

    def __init__(self):
        self.calls = 0

    def synthesize(self, text, voice, path):
        self.calls += 1
        with wave.open(str(path), 'wb') as f:
            f.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            f.writeframes((b'\x00\x20' * 20 + b'\x00\xe0' * 20) * 180)


@pytest.fixture
def edition(library, book, source, script):
    book.write('book.json', {'url': book.url, 'title': 'Synthetic'})
    book.write('chapters/000001/source.json', source)
    engine = Tone()
    cast = merge_cast(script, initial_cast())
    renderer = audio.Renderer(library, engine)
    return renderer, lambda: renderer.render(book, 1, script, cast)


def test_truncated_chunks_and_master_are_rebuilt(edition, library):
    renderer, render = edition
    master = render()
    original = master.read_bytes()
    chunk = next((library.root / 'audio-cache').glob('*.wav'))
    chunk.write_bytes(chunk.read_bytes()[:-2])
    master.write_bytes(original[:-2])
    assert not audio.valid_wav(master) and not audio.valid_wav(chunk)
    assert render().read_bytes() == original
    assert renderer.engine.calls == 3


def test_same_length_damage_and_invalid_metadata_recover(edition, library):
    renderer, render = edition
    master = render()
    original = master.read_bytes()
    chunk = next((library.root / 'audio-cache').glob('*.wav'))
    chunk.write_bytes(chunk.read_bytes()[:-2] + b'xx')
    master.write_bytes(original[:-2] + b'xx')
    assert render().read_bytes() == original
    assert renderer.engine.calls == 3
    master.with_suffix('.json').write_text('{')
    assert render().read_bytes() == original
    assert renderer.engine.calls == 3


def test_failed_download_never_becomes_local_cache_hit(edition, library):
    renderer, render = edition

    class Partial:
        def get_audio(self, key, path):
            Tone().synthesize('partial', {}, path)
            raise RuntimeError('interrupted download')

    renderer.remote = Partial()
    with pytest.raises(RuntimeError, match='interrupted download'):
        render()
    assert not list((library.root / 'audio-cache').glob('*.wav'))
    renderer.remote = None
    render()
    assert renderer.engine.calls == 2


def test_blank_pronunciation_cannot_drop_speech(edition, book):
    _, render = edition
    book.write('pronunciation.json', {'Mira stepped forward.': ''})
    with pytest.raises(ValueError, match='Segment 1'):
        render()


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='requires FFmpeg')
def test_mp3_validation_and_legacy_compatibility(edition, monkeypatch):
    _, render = edition
    master = render()
    target = audio.export_mp3(master)
    assert audio.valid_mp3(master)
    saved = target.read_bytes()
    target.with_suffix('.mp3.sha256').unlink()
    assert audio.valid_mp3(master)
    target.write_bytes(saved[:len(saved)//2])
    assert not audio.valid_mp3(master)
    assert audio.export_mp3(master).read_bytes() == saved
    target.write_bytes(b'x' * len(saved))
    assert not audio.valid_mp3(master)
    assert audio.export_mp3(master).read_bytes() == saved
    monkeypatch.setattr(audio.subprocess, 'run', lambda *a, **kw: pytest.fail('re-encoded verified MP3'))
    assert audio.export_mp3(master) == target


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='requires FFmpeg')
def test_playback_and_snapshot_fallback(edition, library, book, monkeypatch, tmp_path):
    monkeypatch.setattr(web, 'ROOT', library.root)
    monkeypatch.setattr(web, 'CLOUD', False)
    _, render = edition
    master = render()
    target = audio.export_mp3(master)
    bid = book.path.name
    assert Path(web.playback(bid, 1).path) == target
    target.write_bytes(b'incomplete')
    assert Path(web.playback(bid, 1).path) == master
    root = tmp_path / 'preview'
    assert build(root, library.root)['audio'] == 1
    chapter = json.loads((root / 'data' / bid / 'book.json').read_text())['chapters'][0]
    copy = root / chapter['audio'].lstrip('/')
    copy.write_bytes(bytes(master.stat().st_size))
    build(root, library.root)
    assert copy.read_bytes() == master.read_bytes()
    master.write_bytes(master.read_bytes()[:-1])
    with pytest.raises(HTTPException) as response:
        web.playback(bid, 1)
    assert response.value.status_code == 404
    assert web.details(bid)['chapters'] == []
    assert build(root, library.root)['audio'] == 0


def test_silent_chunk_cannot_become_a_checkpoint(edition, library):
    renderer, render = edition

    def silent(text, voice, path):
        with wave.open(str(path), 'wb') as f:
            f.setparams((1, 2, 24000, 0, 'NONE', 'not compressed'))
            f.writeframes(bytes(48000))

    renderer.engine.synthesize = silent
    with pytest.raises(RuntimeError, match='PCM validation'):
        render()
    assert not list((library.root / 'audio-cache').glob('*.wav'))


@pytest.mark.skipif(not shutil.which('ffmpeg'), reason='requires FFmpeg')
def test_archived_master_keeps_verified_mp3_playable(edition):
    _, render = edition
    master = render()
    target = audio.export_mp3(master)
    master.unlink()
    assert audio.playback_file(master.parent)[1] == target
    active = master.parent / 'audio.json'
    legacy = json.loads(active.read_text())
    legacy.pop('sha256')
    active.write_text(json.dumps(legacy))
    assert audio.playback_file(master.parent)[1] == target
