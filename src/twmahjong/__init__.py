"""Public package interface for :mod:`twmahjong`."""

from twmahjong._version import __version__
from twmahjong.core.game import Game
from twmahjong.rulesets import TW16MM2025, Taiwanese16

__all__ = ["Game", "TW16MM2025", "Taiwanese16", "__version__"]
