"""Decisions about typed keys and text. No Windows libraries, so it runs and is tested on any system."""

CONTROL_KEYS = {"ctrl", "alt", "cmd"}

# Windows that hold a command line. They never tell Windows when a password is being typed.
TERMINAL_WINDOWS = {"ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow", "PuTTY", "KiTTY",
                    "mintty", "VirtualConsoleClass", "TMobaXtermForm", "SecureCRT", "org.wezfurlong.wezterm"}
TERMINAL_APPS = {"windowsterminal", "openconsole", "conhost", "cmd", "powershell", "pwsh", "putty", "kitty", "mintty",
                 "conemu", "conemu64", "mobaxterm", "securecrt", "alacritty", "wezterm-gui", "tabby", "termius", "wsl"}


def is_shortcut(mods, char: str | None) -> bool:
    """Whether a key pressed with `mods` held is a shortcut rather than typing.

    AltGr, used for @, € or \\ on many keyboards, reaches programs as Ctrl+Alt. It is typing when it makes a character
    that isn't a plain letter or digit."""
    if not mods & CONTROL_KEYS:
        return False
    makes_symbol = bool(char) and char.isprintable() and not (char.isascii() and char.isalnum())
    return not ("altgr" in mods and "ctrl" in mods and "cmd" not in mods and makes_symbol)


def is_terminal(window_class: str, control_class: str, app: str) -> bool:
    return (window_class in TERMINAL_WINDOWS or "xterm" in (control_class or "").lower()  # xterm: inside VS Code
            or (app or "").lower() in TERMINAL_APPS)


def shown_after_prompt(value: str, screen: str) -> bool:
    """Whether typed text can be read on a terminal's screen, at the end of a line that starts with a prompt.
    Passwords aren't shown while they are typed. Commands can wrap onto the next line."""
    value = "".join((value or "").split())
    if not value:
        return False
    before = ""
    for line in (screen or "").splitlines():
        line = "".join(line.split())
        # On one line, something (the prompt) comes first. A command that wraps fills this line and part of the last.
        if line.endswith(value) and len(line) > len(value):
            return True
        if line and len(value) > len(line) and (before + line).endswith(value) and len(before + line) > len(value):
            return True
        before = (before + line)[-4000:]
    return False
