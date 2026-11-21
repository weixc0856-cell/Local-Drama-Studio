"""Prompts must survive substitution into the JSON workflow templates.

The atlas convention puts on-screen text in double quotes, so a raw string
substitution breaks json.loads on the documented happy path. Regression for the
swiss_style 9:16 arm that failed with JSONDecodeError in the 2K sweep.
"""

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

import produce  # noqa: E402

NASTY_PROMPTS = [
    'A Swiss poster with the headline "LESS IS MORE" in black grotesque type.',
    'A neon sign reading "OPEN \\ 24H" above a rain-slick alley.',
    'A two-line poster:\n"HELLO"\n"WORLD"',
    '一张海报，标题写着“慢一点也没关系”，暖色调。',
    'A tab\there and a quote " and a backslash \\ together.',
]


class _Captured(Exception):
    def __init__(self, workflow):
        self.workflow = workflow


def _strings(node):
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for v in node.values():
            yield from _strings(v)
    elif isinstance(node, list):
        for v in node:
            yield from _strings(v)


@pytest.mark.parametrize("engine", ["z_image", "flux"])
@pytest.mark.parametrize("prompt", NASTY_PROMPTS)
def test_prompt_round_trips_into_workflow(monkeypatch, engine, prompt):
    def capture(wf):
        raise _Captured(wf)

    monkeypatch.setattr(produce, "submit_workflow", capture)
    fn = produce.produce_z_image_turbo if engine == "z_image" else produce.produce_flux3_klein

    with pytest.raises(_Captured) as exc:
        fn(prompt, 720, 1280, 42, "escaping_test")

    assert prompt in set(_strings(exc.value.workflow))