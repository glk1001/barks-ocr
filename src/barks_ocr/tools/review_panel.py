"""The kivy editor's type and speaker panel, beside the art it is about."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace
from typing import Any

from kivy.clock import Clock
from kivy.graphics import Color, Line
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.gridlayout import GridLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from barks_ocr.utils.group_review import GroupReview
from barks_ocr.utils.vision_schema import (
    CAP_COLOUR_KEY,
    CAP_COLOUR_OPTIONS,
    GROUP_TYPE_OPTIONS,
    IDENTIFIED_BY_OPTIONS,
    OTHER_PREFIX,
    SPEAKER_CONFIDENCE_KEY,
    SPEAKER_KEY,
    SPEAKER_OPTIONS,
    SPEAKER_REVIEWED_DATE_KEY,
    SPEAKER_REVIEWED_KEY,
    SPEAKER_WAS_KEY,
    TYPE_REVIEWED_DATE_KEY,
    TYPE_REVIEWED_KEY,
    TYPE_WAS_KEY,
    VISION_NOTE_KEY,
)

NO_CAP = "no cap"

# The keys that pick each choice while no text box has the focus. The nephews are by
# initial, but for Dewey, whose is Donald's. A name with no key is one to click.
SPEAKER_KEYS = {
    "d": "Donald",
    "h": "Huey",
    "w": "Dewey",
    "l": "Louie",
    "n": "nephews",
    "a": "Daisy",
    "g": "Gladstone",
    "s": "Scrooge",
    "y": "Gyro",
    "r": "narrator",
    "0": "none",
    "u": "unknown",
    "t": OTHER_PREFIX,
}
CAP_KEYS = {"z": "red", "x": "blue", "c": "green", "v": NO_CAP}
EVIDENCE_KEYS = {str(i): kind for i, kind in enumerate(IDENTIFIED_BY_OPTIONS, start=1)}

ROW_HEIGHT = 36
_SPACING = 4
_BORDER = (0.45, 0.45, 0.45, 1)
_BORDER_PADDING = 6
_PLAIN = (0.27, 0.27, 0.27, 1)
_CHOSEN = (0.13, 0.5, 0.75, 1)
_CAP_CHOSEN = {"red": (0.8, 0.15, 0.15, 1), "green": (0.1, 0.55, 0.2, 1)}
_REVIEWED = (0.5, 0.9, 0.5, 1)
_NOT_REVIEWED = (1, 0.75, 0.4, 1)
_CHANGED = (0.5, 0.8, 1, 1)
_ERROR = (1, 0.4, 0.4, 1)
_NOTE = (0.8, 0.8, 0.8, 1)


def make_label(text: str = "", **kwargs: Any) -> Label:  # noqa: ANN401  # any Label property
    """Return a one-line label, set left and cut with an ellipsis if it is too long."""
    settings = {"size_hint_y": None, "height": 24, "font_size": "13sp"} | kwargs
    label = Label(text=text, halign="left", valign="middle", shorten=True, **settings)
    label.shorten_from = "right"
    # The binding only sees a change of size, and one that is given never changes.
    label.text_size = label.size
    label.bind(size=label.setter("text_size"))
    return label


class ChoiceGrid(GridLayout):
    """A grid of buttons for a closed set of options, with the chosen ones lit."""

    def __init__(
        self,
        options: Iterable[str],
        keys: Mapping[str, str],
        on_pick: Callable[[str], None],
        cols: int,
    ) -> None:
        """Lay out the options.

        Args:
            options: What there is to choose from, in order.
            keys: The option each key picks, shown on its button.
            on_pick: Called with an option when its button is pressed.
            cols: How many buttons to a row.

        """
        super().__init__(cols=cols, spacing=_SPACING, size_hint_y=None)
        self.bind(minimum_height=self.setter("height"))
        self._on_pick = on_pick
        self._key_for = {option: key for key, option in keys.items()}
        self._buttons: dict[str, Button] = {}
        self.set_options(options)

    def set_options(self, options: Iterable[str]) -> None:
        """Lay the grid out again if these are not the options it has."""
        wanted = tuple(options)
        if wanted == tuple(self._buttons):
            return
        self.clear_widgets()
        self._buttons = {}
        for option in wanted:
            key = self._key_for.get(option)
            button = Button(
                text=f"{option}  ({key.upper()})" if key else option,
                size_hint_y=None,
                height=ROW_HEIGHT,
                font_size="14sp",
                background_normal="",
                background_color=_PLAIN,
                shorten=True,
                shorten_from="right",
            )
            button.bind(width=lambda b, width: setattr(b, "text_size", (width - 8, None)))
            button.halign = "center"
            button.bind(on_press=lambda _b, picked=option: self._on_pick(picked))
            self._buttons[option] = button
            self.add_widget(button)

    def show(self, chosen: Iterable[str]) -> None:
        """Light the buttons of the chosen options, and no others."""
        lit = set(chosen)
        for option, button in self._buttons.items():
            colour = _CAP_CHOSEN.get(option, _CHOSEN)
            button.background_color = colour if option in lit else _PLAIN


class BorderedGroup(BoxLayout):
    """A column with a border round it, as tall as what is in it."""

    def __init__(self) -> None:
        """Make the column, empty."""
        super().__init__(
            orientation="vertical", spacing=_SPACING, padding=_BORDER_PADDING, size_hint_y=None
        )
        self.bind(minimum_height=self.setter("height"))
        # Widget.canvas comes from Kivy's compiled base class, which ships no stubs;
        # both checkers read it as possibly-None. It is always set on a live widget.
        # pyrefly: ignore[missing-attribute]
        with self.canvas.after:  # ty: ignore[missing-union-attribute]
            Color(*_BORDER)
            self._border = Line(width=1)
        self.bind(pos=self._draw_border, size=self._draw_border)

    def _draw_border(self, *_args: object) -> None:
        self._border.rectangle = (*self.pos, *self.size)


class ReviewPanel(BoxLayout):
    """Shows a group's type and speaker, and holds what the reviewer picks instead.

    A pick changes only the panel. The editor reads it from `choice` and stores it when
    the reviewer saves or goes to another group.
    """

    def __init__(
        self,
        on_change: Callable[[], object],
        on_confirm_type: Callable[[], object],
        on_confirm_speaker: Callable[[], object],
    ) -> None:
        """Build the panel, empty until `load`.

        Args:
            on_change: Called after every pick.
            on_confirm_type: Called to agree with the type as it is.
            on_confirm_speaker: Called to agree with the speaker as it is.

        """
        super().__init__(orientation="vertical", spacing=6)
        self._on_change = on_change
        self._stored = GroupReview.from_group({}, ())
        self._group: Mapping[str, Any] = {}
        self.choice = self._stored

        type_group = self._add_group()
        self._type_status = self._add_heading(type_group, "Type", on_confirm_type)
        self._types = ChoiceGrid(GROUP_TYPE_OPTIONS, {}, self._pick_type, cols=3)
        type_group.add_widget(self._types)

        speaker_group = self._add_group()
        self._speaker_status = self._add_heading(speaker_group, "Speaker", on_confirm_speaker)
        self._speakers = ChoiceGrid(SPEAKER_OPTIONS, SPEAKER_KEYS, self._pick_speaker, cols=4)
        speaker_group.add_widget(self._speakers)
        self.other_input = TextInput(
            multiline=False,
            font_size="14sp",
            size_hint_y=None,
            height=ROW_HEIGHT,
            hint_text="somebody not above",
        )
        self.other_input.bind(text=self._on_other_typed)
        other_row = BoxLayout(size_hint_y=None, height=ROW_HEIGHT, spacing=_SPACING)
        other_row.add_widget(
            make_label(f"{OTHER_PREFIX}  (T)", size_hint_x=None, width=66, height=ROW_HEIGHT)
        )
        other_row.add_widget(self.other_input)
        speaker_group.add_widget(other_row)

        self._caps = ChoiceGrid((*CAP_COLOUR_OPTIONS, NO_CAP), CAP_KEYS, self._pick_cap, cols=4)
        cap_group = self._add_group()
        cap_group.add_widget(make_label("Cap", bold=True, height=20))
        cap_group.add_widget(self._caps)

        self._evidence = ChoiceGrid(
            IDENTIFIED_BY_OPTIONS, EVIDENCE_KEYS, self._pick_evidence, cols=4
        )
        evidence_group = self._add_group()
        evidence_group.add_widget(make_label("Rests on", bold=True, height=20))
        evidence_group.add_widget(self._evidence)

        self._vision_note = Label(
            font_size="13sp", halign="left", valign="top", color=_NOTE, size_hint_y=None
        )
        self._vision_note.bind(
            width=lambda label, width: setattr(label, "text_size", (width, None)),
            texture_size=lambda label, size: setattr(label, "height", size[1]),
        )
        self._note_view = ScrollView()
        self._note_view.add_widget(self._vision_note)
        self.add_widget(self._note_view)

        self.note_input = TextInput(
            hint_text="why (optional): kept beside the pass's note, never over it",
            size_hint_y=None,
            height=54,
            font_size="13sp",
        )
        self.note_input.bind(text=self._on_note_typed)
        self.add_widget(self.note_input)

        self._error = make_label(color=_ERROR, height=22)
        self.add_widget(self._error)

    def _add_group(self) -> BorderedGroup:
        group = BorderedGroup()
        self.add_widget(group)
        return group

    @staticmethod
    def _add_heading(group: BorderedGroup, title: str, on_confirm: Callable[[], object]) -> Label:
        """Add a group's title, status and Confirm button; return the status label."""
        row = BoxLayout(size_hint_y=None, height=28, spacing=6)
        row.add_widget(make_label(title, bold=True, size_hint_x=None, width=66, height=28))
        status = make_label(height=28)
        row.add_widget(status)
        confirm = Button(text="Confirm", size_hint_x=None, width=90, font_size="13sp")
        confirm.bind(on_press=lambda _b: on_confirm())
        row.add_widget(confirm)
        group.add_widget(row)
        return status

    # ── what is chosen ────────────────────────────────────────────────────────

    @property
    def is_type_changed(self) -> bool:
        """Whether a type other than the stored one is picked."""
        return self.choice.type_name != self._stored.type_name

    @property
    def is_speaker_changed(self) -> bool:
        """Whether anything about the speaker is other than as stored."""
        return self.choice.speaker != self._stored.speaker

    @property
    def is_changed(self) -> bool:
        """Whether there is anything here that is not stored."""
        return self.choice != self._stored

    @property
    def text_inputs(self) -> tuple[TextInput, TextInput]:
        """The panel's text boxes, in which a letter is a letter and not a key."""
        return self.other_input, self.note_input

    def load(self, group: Mapping[str, Any], story_cast: Iterable[str]) -> None:
        """Show what is stored on a group, dropping any picks.

        Args:
            group: The group's JSON.
            story_cast: The story's own cast names, each given a button.

        """
        cast = sorted(story_cast)
        self._group = group
        self._stored = GroupReview.from_group(group, cast)
        self.choice = self._stored
        self._speakers.set_options((*SPEAKER_OPTIONS, *cast))
        speaker = self._stored.speaker.speaker
        # The stored text is shown before the choice is set back to what is stored: the
        # boxes report a change of text whoever makes it.
        self.other_input.text = speaker.removeprefix(OTHER_PREFIX) if _is_other(speaker) else ""
        self.note_input.text = self._stored.speaker.note
        self.choice = self._stored

        note = (group.get(VISION_NOTE_KEY) or "").strip()
        is_superseded = bool(group.get(SPEAKER_WAS_KEY))
        self._vision_note.text = (
            f"[SUPERSEDED: a review replaced this call]\n{note}"
            if note and is_superseded
            else note or "(no vision note)"
        )
        self._vision_note.color = _NOT_REVIEWED if is_superseded else _NOTE
        self._note_view.scroll_y = 1
        self.show_error("")
        self._refresh()

    def show_error(self, problem: str) -> None:
        """Say why something was not stored, or clear it."""
        self._error.text = problem

    def pick_by_key(self, key: str) -> Callable[[], object] | None:
        """Return what a key picks, or None if it picks nothing."""
        if key in SPEAKER_KEYS:
            return lambda: self._pick_speaker(SPEAKER_KEYS[key])
        if key in CAP_KEYS:
            return lambda: self._pick_cap(CAP_KEYS[key])
        if key in EVIDENCE_KEYS:
            return lambda: self._pick_evidence(EVIDENCE_KEYS[key])
        return None

    # ── picking ───────────────────────────────────────────────────────────────

    def _pick_type(self, type_name: str) -> None:
        self._choose(type_name=type_name)

    def _pick_speaker(self, speaker: str) -> None:
        if speaker == OTHER_PREFIX:
            # Not at once: the key that asked for the box would be typed into it.
            Clock.schedule_once(lambda _dt: setattr(self.other_input, "focus", True), 0.05)
            self._choose_speaker(OTHER_PREFIX + self.other_input.text.strip())
        else:
            self._choose_speaker(speaker)

    def _on_other_typed(self, _input: TextInput, text: str) -> None:
        self._choose_speaker(OTHER_PREFIX + text.strip())

    def _pick_cap(self, colour: str) -> None:
        self._choose(cap_colour=None if colour == NO_CAP else colour)

    def _pick_evidence(self, kind: str) -> None:
        picked = set(self.choice.speaker.identified_by) ^ {kind}
        self._choose(identified_by=tuple(k for k in IDENTIFIED_BY_OPTIONS if k in picked))

    def _on_note_typed(self, _input: TextInput, text: str) -> None:
        self._choose(note=text.strip())

    def _choose(self, type_name: str | None = None, **speaker_changes: Any) -> None:  # noqa: ANN401
        now = self.choice
        self._show_choice(
            GroupReview(type_name or now.type_name, replace(now.speaker, **speaker_changes))
        )

    def _choose_speaker(self, speaker: str) -> None:
        # Through `with_speaker`, so a call that is not a nephew's drops the cap.
        now = self.choice
        self._show_choice(GroupReview(now.type_name, now.speaker.with_speaker(speaker)))

    def _show_choice(self, choice: GroupReview) -> None:
        self.choice = choice
        self.show_error("")
        self._refresh()
        self._on_change()

    # ── showing ───────────────────────────────────────────────────────────────

    def _refresh(self) -> None:
        speaker = self.choice.speaker
        self._types.show([self.choice.type_name])
        self._speakers.show([speaker.speaker])
        self.other_input.background_color = (
            (0.75, 0.9, 1, 1) if _is_other(speaker.speaker) else (1, 1, 1, 1)
        )
        self._caps.show([speaker.cap_colour or NO_CAP])
        self._evidence.show(speaker.identified_by)
        self._show_status(
            self._type_status,
            self._get_type_status(),
            is_changed=self.is_type_changed,
            is_reviewed=bool(self._group.get(TYPE_REVIEWED_KEY)),
        )
        self._show_status(
            self._speaker_status,
            self._get_speaker_status(),
            is_changed=self.is_speaker_changed,
            is_reviewed=bool(self._group.get(SPEAKER_REVIEWED_KEY)),
        )

    @staticmethod
    def _show_status(label: Label, text: str, *, is_changed: bool, is_reviewed: bool) -> None:
        label.text = "changed, not saved yet" if is_changed else text
        label.color = _CHANGED if is_changed else _REVIEWED if is_reviewed else _NOT_REVIEWED

    def _get_type_status(self) -> str:
        group = self._group
        status = _get_reviewed(group, TYPE_REVIEWED_KEY, TYPE_REVIEWED_DATE_KEY)
        was = group.get(TYPE_WAS_KEY)
        return f"{status}, was {was}" if was else status

    def _get_speaker_status(self) -> str:
        group = self._group
        if not group.get(SPEAKER_KEY):
            return "no call made"
        status = _get_reviewed(group, SPEAKER_REVIEWED_KEY, SPEAKER_REVIEWED_DATE_KEY)
        if not group.get(SPEAKER_REVIEWED_KEY):
            status += f", {group.get(SPEAKER_CONFIDENCE_KEY) or 'no'} confidence"
            if group.get(CAP_COLOUR_KEY):
                status += f", cap {group[CAP_COLOUR_KEY]}"
        was = group.get(SPEAKER_WAS_KEY)
        return f"{status}, was {was}" if was else status


def _is_other(speaker: str) -> bool:
    return speaker.startswith(OTHER_PREFIX)


def _get_reviewed(group: Mapping[str, Any], reviewed_key: str, date_key: str) -> str:
    if not group.get(reviewed_key):
        return "not reviewed"
    return f"reviewed {group.get(date_key) or ''}".rstrip()
