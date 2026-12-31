"""test_natural_edit_phrases.py と、それを読む試験が共有する部品。"""

from tests.support.edit_ops_support import turn as base_turn


def turn(shown=None, text=""):
    return base_turn(shown, text, lang="en" if text.isascii() else "ja")
