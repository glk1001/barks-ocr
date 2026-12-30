"""When `audit_groups --fail-on-findings` fails."""

from collections import Counter
from unittest.mock import MagicMock, patch

import audit_groups
import pytest
from audit_groups import find_drift

TITLE = "The Victory Garden"


def _run(groups: dict[str, dict]) -> None:
    page = MagicMock(speech_page_json={"groups": groups}, fanta_page="012")
    speech = MagicMock()
    speech.get_speech_page_groups.return_value = [page] if groups else []
    with (
        patch.object(audit_groups.sys, "argv", ["audit_groups", "--fail-on-findings"]),
        patch.object(audit_groups, "ComicsDatabase"),
        patch.object(audit_groups, "SpeechGroups", return_value=speech),
        patch.object(audit_groups, "resolve_titles", return_value=[TITLE]),
    ):
        audit_groups.main()


def _said_by(*speakers: str) -> dict[str, dict]:
    return {
        str(i): {"speaker": speaker, "identified_by": ["balloon-tail"], "ai_text": f"LINE {i}"}
        for i, speaker in enumerate(speakers)
    }


def test_drift_is_a_difference_of_article_or_case_only() -> None:
    others = Counter({"other:crowd": 1, "other:The crowd": 2, "other:a crowded bus": 1})

    assert find_drift(others) == {"crowd": ["other:The crowd", "other:crowd"]}


def test_an_unnamed_speaker_is_not_a_finding() -> None:
    _run(_said_by("Donald", "other:the shopkeeper", "other:a bear"))


def test_drift_fails() -> None:
    with pytest.raises(SystemExit):
        _run(_said_by("other:the shopkeeper", "other:shopkeeper"))


def test_looking_at_no_page_fails() -> None:
    with pytest.raises(SystemExit):
        _run({})
