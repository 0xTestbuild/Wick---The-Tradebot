"""Kinds of trouble that the program knows by name. Nothing in this edition talks to an exchange."""
from __future__ import annotations


class Refusal(RuntimeError):
    pass


class BadKey(Refusal):
    pass


class NoAnswer(RuntimeError):
    pass
