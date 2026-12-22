"""Checks on the robot program that need no board."""
import re
import sys

import pytest
from conftest import WICK

sys.path.insert(1, str(WICK / "firmware"))
import wick_lights  # noqa: E402
import wick_models  # noqa: E402
from wick_companion.bridge import MODELS  # noqa: E402


def test_both_ends_use_the_same_protocol_file():
    assert (WICK / "firmware" / "wick_proto.py").read_bytes() == (WICK / "companion" / "wick_companion" / "wick_proto.py").read_bytes()


def test_the_same_six_models_everywhere():
    assert tuple(wick_models.MODELS) == MODELS
    lines = [x for m in wick_models.MODELS.values() for x in (*m["idle"], m["name"])]
    assert all(len(x) <= 26 for x in lines) and len({tuple(m["idle"]) for m in wick_models.MODELS.values()}) == 6


@pytest.mark.parametrize("model", MODELS)
def test_lights_never_pass_the_current_limit(model):
    m = wick_models.get(model)
    worst = 0.0
    for state in (*wick_lights.STATES, "", "NOLINK"):
        for level in (1, 4, 10):
            for quiet in (False, True):
                for i in range(120):
                    f = wick_lights.frame(m, state, i / 12, level, quiet, (i % 11) / 10)
                    worst = max(worst, sum(sum(c) for c in f) / 255 * 18.5)
    assert worst <= 120.5, worst


def test_no_key_or_order_word_in_the_robot_program():
    text = "".join(p.read_text() for p in (WICK / "firmware").glob("*.py"))
    assert not re.search(r"api[_ ]?key|token|secret|password|https?://(?!docs|github)", text, re.I)
