"""What a blind reading of the art is held against the stored speech for, and what is let by."""

import pytest

from barks_ocr.utils.art_read import (
    Kind,
    compare_box,
    find_alike_signs,
    find_same_strangers,
    get_reading_faults,
    match_boxes,
    split_pages,
)


def _group(text: str, kind: str = "dialogue", speaker: str = "Donald") -> dict:
    return {"ai_text": text, "type": kind, "speaker": speaker}


def _box(text: str, kind: str = "dialogue", foot: str = "point", speaker: str = "Donald") -> dict:
    return {"t": text, "k": kind, "f": foot, "s": speaker}


def _kinds(group: dict, box: dict, strangers: dict[str, str] | None = None) -> list[Kind]:
    return [found.kind for found in compare_box("007", "0", group, box, strangers or {})]


@pytest.mark.parametrize(
    ("stored", "read"),
    [
        ('THE "GRUNT" &amp; CO.', "THE 'GRUNT' & CO."),
        ("&bl;SIGH&br;", "[SIGH]"),
        ("WELL .... NOW", "WELL... NOW"),
        ("WELL \u2026 NOW", "WELL ... NOW"),
        ("THE SCHOOL\u00ad\nROOM", "THE SCHOOL-\nROOM"),
        ("A GUN\u2014\nAND", "A GUN--\nAND"),
        ("I'LL GO!", "I\u2019LL\nGO!"),
    ],
)
def test_the_house_rules_are_not_differences(stored: str, read: str) -> None:
    assert _kinds(_group(stored), _box(read)) == []


@pytest.mark.parametrize(
    ("stored", "read", "kind"),
    [
        ("GOB RIGHT BETWEEN", "BETWEEN", Kind.WORDS),
        ("A CAFE!", "A CAFÉ!", Kind.WORDS),
        ("UH-OH!", "UH, OH!", Kind.MARKS),
        ('SMOKE "SULPHUR" BOMBS', "SMOKE SULPHUR BOMBS", Kind.MARKS),
        ("IT [b]WORKED[/b]!", "[b]IT WORKED[/b]!", Kind.BOLD),
    ],
)
def test_what_is_printed_otherwise_is(stored: str, read: str, kind: Kind) -> None:
    assert _kinds(_group(stored), _box(read)) == [kind]


def test_a_difference_in_marks_shows_both_sides_and_the_doubt() -> None:
    box = _box("UH, OH!") | {"d": "comma or hyphen"}
    (found,) = compare_box("071", "3", _group("UH-OH!"), box, {})
    assert (found.detail, found.doubt) == ("UH<->OH! read <,>", "comma or hyphen")


def test_a_bold_mark_is_no_difference_and_a_captions_large_first_letter_is_none() -> None:
    assert _kinds(_group("[b]STOP[/b]!"), _box("[b]STOP![/b]")) == []
    caption = _group("ONE DAY LATER", "narration", "narrator")
    large_letter = _box("[b]O[/b]NE DAY LATER", "narration", "-", "narrator")
    assert _kinds(caption, large_letter) == []
    heavy_word = _box("[b]ONE[/b] DAY LATER", "narration", "-", "narrator")
    assert _kinds(caption, heavy_word) == [Kind.BOLD]


def test_a_noise_all_of_one_weight_has_no_bold_to_compare() -> None:
    noise = _group("CRASH", "sound_effect", "none")
    assert _kinds(noise, _box("[b]CRASH[/b]", "sound_effect", "-", "none")) == []


@pytest.mark.parametrize(
    ("stored", "read", "foot", "differs"),
    [
        ("dialogue", "dialogue", "point", False),
        ("dialogue", "dialogue", "none", False),
        ("dialogue", "dialogue", "bubbles", True),
        ("thought", "thought", "bubbles", False),
        ("thought", "thought", "point", True),
        ("dialogue", "thought", "bubbles", True),
        ("background", "narration", "-", True),
        ("dialogue", "sound_effect", "-", False),
    ],
)
def test_the_foot_of_a_balloon_settles_its_type(
    stored: str, read: str, foot: str, *, differs: bool
) -> None:
    found = _kinds(_group("WAK!", stored), _box("WAK!", read, foot))
    assert found == ([Kind.TYPE] if differs else [])


def test_a_bare_mark_over_a_head_has_no_foot() -> None:
    assert _kinds(_group("? !", "thought"), _box("? !", "thought", "none")) == []


def test_a_noise_is_its_makers_whether_or_not_the_reader_says_so() -> None:
    noise = _group("CRASH", "sound_effect", "Donald")
    assert _kinds(noise, _box("CRASH", "sound_effect", "-", "none")) == []
    assert _kinds(noise, _box("CRASH", "sound_effect", "-", "Louie")) == [Kind.SPEAKER]


def test_two_names_for_one_stranger_are_the_same() -> None:
    pairs = [("other:a fat man", "other:the mayor")] * 3 + [("other:a fat man", "Scrooge")]
    strangers = find_same_strangers([*pairs, ("Donald", "Donald"), ("other:a cop", "Huey")])
    assert strangers == {"other:a fat man": "other:the mayor"}
    group = _group("HELLO", speaker="other:the mayor")
    assert _kinds(group, _box("HELLO", speaker="other:a fat man"), strangers) == []
    assert _kinds(group, _box("HELLO", speaker="other:a cop"), strangers) == [Kind.SPEAKER]


def test_a_sign_cut_off_in_one_panel_is_found_whole_in_another() -> None:
    others = {"133 g18 p8": "FEATHERS", "133 g6 p2": "GOOSE\nFEATHERS", "134 g1 p1": "BANK"}
    assert set(find_alike_signs("FEATHER", others)) == {"133 g18 p8", "133 g6 p2"}
    assert find_alike_signs("A", {"1": "A", "2": "BANK"}) == {}


def test_bold_shows_where_the_words_differ_too() -> None:
    (found,) = compare_box(
        "062", "7", _group("FLY TO THE [b]MOON[/b]"), _box("SAIL TO THE MOON"), {}
    )
    assert found.kind is Kind.WORDS
    assert "*MOON*" in str(found)


def test_the_dollar_sign_in_the_logo_is_an_s() -> None:
    assert not _kinds(
        _group("UNCLE SCROOGE", "title", "none"), _box("UNCLE $CROOGE", "title", "-", "none")
    )


def test_boxes_are_followed_when_a_group_is_added_or_deleted() -> None:
    first, second, new = (0, 0, 9, 9), (0, 20, 9, 29), (0, 10, 9, 19)
    drawn = {"0": first, "1": second}
    assert match_boxes(drawn, {"0": first, "1": new, "2": second}) == {"0": "0", "1": "2"}
    assert match_boxes(drawn, {"0": second}) == {"1": "0"}


def test_a_reading_is_complete_only_with_every_box_well_formed() -> None:
    good = {"boxes": {"0": _box("HI"), "1": _box("HO")}, "unboxed": []}
    assert get_reading_faults(good, ["0", "1"]) == []
    assert get_reading_faults({"boxes": []}, ["0"]) == ["no boxes"]
    torn = {"boxes": {"0": _box("[b]HI[\nb]")}, "unboxed": []}
    assert get_reading_faults(torn, ["0"]) == [
        "box 0 has a [b] without its [/b], or the other way round"
    ]
    bad = {"boxes": {"0": {"t": "HI"}, "7": _box("HO", "speech")}}
    faults = " ".join(get_reading_faults(bad, ["0", "1", "2"]))
    for fault in ("not read: 1 2", "no such box: 7", "box 0 has no f k s", "'speech'", "unboxed"):
        assert fault in faults


def test_pages_are_shared_out_in_runs_of_about_as_many_boxes() -> None:
    counts = {"007": 10, "008": 10, "009": 1, "010": 1, "011": 18}
    assert split_pages(counts, 2) == [("007", "008"), ("009", "011")]
    assert split_pages({"007": 3}, 9) == [("007", "007")]
