"""What a volume's verdict rests on, and what the report says was not looked at."""

import sys
from contextlib import nullcontext
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import volume_audit
from volume_audit import Finding, NotJudged, VolumeAudit, audit_volume, print_report


def _audit(*findings: Finding, groups: int = 40, not_judged: tuple = ()) -> VolumeAudit:
    return VolumeAudit(12, 5, groups, list(findings), list(not_judged))


def _finding(check: str) -> Finding:
    return Finding(check, 12, "034", "easyocr", "3", "REWARD")


class TestVerdict:
    def test_a_volume_with_nothing_in_it_fails(self) -> None:
        assert _audit(groups=0).failing() == ["nothing to audit"]

    def test_only_a_gating_check_fails_a_volume(self) -> None:
        assert _audit(_finding("raw_text")).failing() == []
        assert _audit(_finding("raw_text"), _finding("missed")).failing() == ["missed text"]

    def test_an_empty_corpus_is_an_audit_of_nothing(self, tmp_path: Path) -> None:
        (tmp_path / "Carl Barks Vol. 12 - Empty").mkdir()
        with patch.object(volume_audit, "OCR_PRELIM_DIR", tmp_path):
            audit = audit_volume(MagicMock(), MagicMock(), MagicMock(), MagicMock(), 12)

        assert (audit.pages, audit.groups) == (0, 0)
        assert audit.failing()


class TestExitStatus:
    @pytest.mark.parametrize(
        ("audit", "fails"),
        [(_audit(), False), (_audit(_finding("missed")), True), (_audit(groups=0), True)],
    )
    def test_it_is_1_when_a_volume_fails(
        self, monkeypatch: pytest.MonkeyPatch, audit: VolumeAudit, *, fails: bool
    ) -> None:
        monkeypatch.setattr(sys, "argv", ["volume_audit", "12"])
        monkeypatch.setattr(volume_audit, "audit_volume", lambda *_: audit)
        for name in ("ComicsDatabase", "SpeechGroups", "OcrChecks", "RareWords"):
            monkeypatch.setattr(volume_audit, name, MagicMock())

        with pytest.raises(SystemExit) if fails else nullcontext() as stopped:
            volume_audit.main()

        assert stopped is None or stopped.value.code == 1


class TestReport:
    def test_pages_not_judged_are_counted_and_named(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        skipped = tuple(NotJudged("missed", 12, page, "no page capture") for page in ("019", "007"))
        print_report([_audit(not_judged=skipped)], 10, padding=False)

        out = capsys.readouterr().out
        assert "missed text not judged -- no page capture (2):\n  12/007 12/019" in out
        assert "Vol. 12: PASS" in out

    def test_a_volume_judged_in_full_says_nothing_of_it(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        print_report([_audit()], 10, padding=False)

        assert "not judged" not in capsys.readouterr().out


class TestNearTyposOk:
    PLACE = (1, "049", "CUT [IM] TO")

    @staticmethod
    def _check(text: str, ok: set, page: str = "049") -> list[str]:
        with (
            patch.object(volume_audit, "OCR_PRELIM_DIR", Path("no-such-folder")),
            patch.object(volume_audit, "load_near_typos_ok", return_value=ok),
        ):
            rare = volume_audit.RareWords()
        a_page = MagicMock(volume=1, page=page, engines=["easyocr"])
        a_page.groups.return_value = {"1": {"type": "dialogue", "ai_text": text}}
        with (
            patch.object(rare, "rare_unknown", lambda word: word in ("IM", "TOF")),
            patch.object(rare, "known", return_value=False),
            patch.object(rare, "typo_for", return_value="X"),
        ):
            return [finding.detail for finding in rare.check(a_page)]

    def test_the_finding_shows_the_line_to_add(self) -> None:
        assert self._check("CUT 'IM TO PIECES!", set()) == ["IM -> X? in CUT [IM] TO"]
        assert self._check("'IM!", set()) == ["IM -> X? in [IM]"]

    def test_a_word_is_accepted_only_between_its_neighbours(self) -> None:
        ok = {self.PLACE}
        assert self._check("[b]CUT[/b] 'IM\nTO PIECES!", ok) == []
        assert self._check("IM HERE!", ok)
        assert self._check("CUT 'IM TO TOF", ok) == ["TOF -> X? in TO [TOF]"]
        assert self._check("CUT 'IM TO PIECES!", ok, page="050")

    def test_the_list_is_read(self, tmp_path: Path) -> None:
        path = tmp_path / "ok.txt"
        path.write_text("# header\n\n1 049 CUT [IM] TO  # note\n7 030 [FFT]\n")
        assert volume_audit.load_near_typos_ok(path) == {self.PLACE, (7, "030", "[FFT]")}

    @pytest.mark.parametrize("line", ["1 049 CUT IM TO", "1 CUT", "IM 049 CUT [IM]", "1"])
    def test_a_line_it_cannot_read_stops_it(self, tmp_path: Path, line: str) -> None:
        path = tmp_path / "ok.txt"
        path.write_text(line)
        with pytest.raises(ValueError, match="ok"):
            volume_audit.load_near_typos_ok(path)
