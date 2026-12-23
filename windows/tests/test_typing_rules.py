import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
from typing_rules import is_shortcut, is_terminal, shown_after_prompt  # noqa: E402


@pytest.mark.parametrize("mods,char,shortcut", [
    ({"ctrl", "alt", "altgr"}, "@", False),   # AltGr+Q on a German keyboard
    ({"ctrl", "alt", "altgr"}, "€", False),
    ({"ctrl", "alt", "altgr"}, "ą", False),   # Polish
    ({"ctrl", "alt"}, "@", True),             # Ctrl+Alt held on the left
    ({"ctrl", "alt", "altgr"}, "s", True),
    ({"ctrl", "alt", "altgr"}, None, True),
    ({"alt", "altgr"}, "x", True),            # right Alt on a US keyboard
    ({"ctrl"}, "\x13", True),
    (set(), "a", False),
])
def test_altgr_characters_are_typing(mods, char, shortcut):
    assert is_shortcut(frozenset(mods), char) is shortcut


def test_terminals():
    assert is_terminal("ConsoleWindowClass", "", "") and is_terminal("", "xterm-helper-textarea", "Code")
    assert is_terminal("", "", "PuTTY") and not is_terminal("Chrome_WidgetWin_1", "", "Code")


def test_only_text_shown_after_a_prompt_counts():
    assert shown_after_prompt("ipconfig /all", "C:\\Users\\sam>ipconfig /all\n\nWindows IP Configuration\n")
    assert not shown_after_prompt("hunter2secret", "$ sudo apt update\n[sudo] password for sam: \nHit:1 http")
    assert not shown_after_prompt("root", "login as: \nroot\n")                       # a word on its own line
    assert not shown_after_prompt("root", "root@web1:~# passwd\nNew password: ")
    assert not shown_after_prompt("x", "") and not shown_after_prompt("", "$ ")


def test_a_long_command_that_wraps():
    assert shown_after_prompt("docker run --rm -it ubuntu bash", "$ docker run --rm\n -it ubuntu bash\n")
    assert not shown_after_prompt("sam", "whoami\nsam\n")
