r"""The kivy editor's "Show Codes" text: what is invisible or not ASCII, written as an escape.

A soft hyphen in the lettering cannot be seen and an em dash is hard to tell from a
hyphen, so the editor shows both as Python would write them, ``\xad`` and ``\u2014``.
"""

import re

# What `show_codes` can write, plus a typed `\n`. The eight-digit form stops at the last
# code point there is.
_CODE = re.compile(
    r"\\(?:[\\nrt]|x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|U00(?:0[0-9a-fA-F]|10)[0-9a-fA-F]{4})"
)
_NAMED = {"\\": "\\", "n": "\n", "r": "\r", "t": "\t"}


def show_codes(text: str) -> str:
    """Return *text* with everything but printable ASCII and line breaks as escapes.

    Args:
        text: Speech text as stored.

    Returns:
        The text to edit. ``read_codes`` turns it back into *text* exactly.

    """
    return "\n".join(line.encode("unicode_escape").decode("ascii") for line in text.split("\n"))


def read_codes(shown: str) -> str:
    """Return the text that *shown* stands for, whatever has been typed into it.

    Only a whole escape is read as one. Any other character is itself, so a typed or
    pasted ``É`` stays an ``É``, and a backslash that starts no escape stays a
    backslash: this runs on every keystroke, so it is given half-typed escapes.

    Args:
        shown: Text from ``show_codes``, as edited.

    Returns:
        The text to store.

    """
    return _CODE.sub(_read_code, shown)


def _read_code(match: re.Match[str]) -> str:
    code = match.group()[1:]
    return _NAMED[code] if code in _NAMED else chr(int(code[1:], 16))
