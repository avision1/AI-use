"""Offline scene context must be local and agree with the dialogue tag."""

import pytest

from test_scene_tag_variants import decisions


@pytest.mark.parametrize("anchor,bridge,subject,name", [
    ("Mira raised her hand.", "", "she", "Mira"),
    ("Leo steadied himself. He took a breath.", "", "he", "Leo"),
    ("Mira arrived.", "She jumped to her feet.\n\n", "she", "Mira"),
])
def test_matching_action_and_split_speech(tmp_path, anchor, bridge, subject, name):
    raw = f'{anchor}\n\n{bridge}“Wait,” {subject} said. “One moment.”'
    assert decisions(tmp_path, raw) == [(name, anchor), (name, anchor)]


@pytest.mark.parametrize("raw", [
    'Mira raised her hand.\n\n“Wait,” he said.',
    'Mira raised her hand.\n\n“Mira, wait,” she said.',
    'Mira raised her hand.\n\n“Wait.”',
    'Mira steadied herself beside Anna.\n\n“Wait,” she said.',
    'Mira arrived.\n\nShe stood beside another woman with her coat.\n\n“Wait,” she said.',
    '“Mira raised her hand.”\n\n“Wait,” she said.',
    '“Hello,” Mira said.\n\n“Hello,” Leo said.\n\n“Wait,” she continued.',
    'Leo raised his hand.\n\n“Wait,” he said. “Now,” she continued.',
])
def test_conflicts_and_stale_history(tmp_path, raw):
    assert decisions(tmp_path, raw)[-1] == (None, None)


def test_continuation_cites_original_tag(tmp_path):
    raw = '“Wait,” Mira said. “There is more,” she continued.'
    assert decisions(tmp_path, raw) == [("Mira", "Mira said")] * 2
