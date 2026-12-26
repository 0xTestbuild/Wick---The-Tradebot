"""Nightveil as a desk figure: the same body, closed, without electronics."""
from .nightveil import build as _build


def build():
    return _build(figure=True)
