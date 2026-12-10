"""Test helpers: round trips run on the user's own game files (never stored in the repo).

PSU_TEST_SAMPLE = how many files per format (default 40, picked with a fixed seed); "all" = every file.
Tests skip when the game is not installed.
"""
import os
import random
import unittest

from psu import config
from psu.containers import cpk


def archive():
    try:
        config.game_dir()
    except FileNotFoundError as e:
        raise unittest.SkipTest(str(e))
    return cpk.game()


def sample(names, default=40, seed=1):
    want = os.environ.get("PSU_TEST_SAMPLE", str(default))
    names = sorted(names)
    if want == "all" or int(want) >= len(names):
        return names
    return sorted(random.Random(seed).sample(names, int(want)))
