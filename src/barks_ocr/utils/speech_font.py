"""The speech text's font, and the stored markup split into what each run is drawn in.

The tools show a group's text in the Reader's speech font, DejaVu Sans Condensed, with
its emphasis markup rendered rather than printed: Kivy renders ``[b]``/``[i]`` itself
once the font's four faces are registered, and a PIL drawing is given the runs and the
face for each by :func:`markup_lines`.
"""

from pathlib import Path

from barks_fantagraphics.comics_consts import FONT_DIR, SPEECH_FONT
from barks_fantagraphics.speech_markup import EMPHASIS_TAGS, unescape_markup

# The four faces, keyed by (bold, italic).
SPEECH_FONT_FILES: dict[tuple[bool, bool], Path] = {
    (False, False): FONT_DIR / "DejaVuSansCondensed.ttf",
    (True, False): FONT_DIR / "DejaVuSansCondensed-Bold.ttf",
    (False, True): FONT_DIR / "DejaVuSansCondensed-Oblique.ttf",
    (True, True): FONT_DIR / "DejaVuSansCondensed-BoldOblique.ttf",
}

# One piece of a line drawn in one face: (text, bold, italic).
type Run = tuple[str, bool, bool]


def register_speech_font() -> str:
    """Register the speech font's four faces with Kivy, so a markup Label renders emphasis.

    Returns:
        The name to pass a Label as ``font_name``.

    """
    from kivy.core.text import LabelBase  # noqa: PLC0415 - only the Kivy tools need it

    LabelBase.register(
        name=SPEECH_FONT,
        fn_regular=str(SPEECH_FONT_FILES[False, False]),
        fn_bold=str(SPEECH_FONT_FILES[True, False]),
        fn_italic=str(SPEECH_FONT_FILES[False, True]),
        fn_bolditalic=str(SPEECH_FONT_FILES[True, True]),
    )
    return SPEECH_FONT


def markup_lines(text: str) -> list[list[Run]]:
    """Split stored speech text into lines of runs, each with the face it is drawn in.

    The emphasis tags are consumed and the escapes resolved, so every run holds the
    lettering itself. Emphasis carries across a line break, as it does in Kivy. A
    bracketed run that is not an emphasis tag is lettering, and is kept as it is.

    Args:
        text: A group's ``ai_text`` as stored: Kivy markup.

    Returns:
        One list of runs per line; a line with no lettering is an empty list.

    """
    tags = {f"[{tag}]": (tag, True) for tag in EMPHASIS_TAGS}
    tags |= {f"[/{tag}]": (tag, False) for tag in EMPHASIS_TAGS}
    on = dict.fromkeys(EMPHASIS_TAGS, False)

    lines: list[list[Run]] = []
    for line in text.split("\n"):
        runs: list[Run] = []
        pos = 0
        while pos < len(line):
            tag = next((t for t in tags if line.startswith(t, pos)), None)
            if tag is not None:
                name, state = tags[tag]
                on[name] = state
                pos += len(tag)
                continue
            end = min(
                (i for t in tags if (i := line.find(t, pos)) != -1),
                default=len(line),
            )
            runs.append((unescape_markup(line[pos:end]), on["b"], on["i"]))
            pos = end
        lines.append(runs)
    return lines
