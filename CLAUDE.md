# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

`barks-ocr` is a collection of scripts for the text of Fantagraphics Carl Barks comic pages: correcting and reviewing it, naming speakers, and building searchable Whoosh indexes. No OCR engine runs here any more; every page already has its raw EasyOCR file and its prelim file.

## Commands

**Run all lint/static checks (ruff check + format, ty, pyrefly, cspell; plus a non-gating `uv audit`):**
```bash
bash scripts/full-lint.sh
```
It does not run the tests — use `uv run pytest` for those.

**Tests.** `tests/` covers what is easy to break without noticing and cheap to pin on
made-up pages: which panel a piece of text is in, panel outlines and crops, renumbering,
bubble trails, emphasis edits, and the helpers behind the editor and the annotate tool.
Most of this repo is pipelines against paid
services and a library on disk, and is still checked by running it. Geometry shared with the
other repos is tested where it lives, in `../barks-compleat-reader/src/comic-utils`.

**Search and correct the speech** (`barks-speech`, or `just speech`; `--help` on each):
```bash
uv run barks-speech find "square eggs" --speaker Donald       # words, speaker, type, title, volume, year
uv run barks-speech find --speaker other: --per-name 3 --queue ~/others.txt    # for the kivy editor
uv run barks-speech find --title "Lost in the Andes!" --unreviewed --confidence low,medium
uv run barks-speech stats --by speaker --year 1950-1955       # balloons, words, pages
uv run barks-speech replace "TEH" "THE" --volume 7            # a dry run; --write changes the JSON
uv run barks-speech script --title "Lost in the Andes!"       # --format reader for a second read
```
It works on one table of all the speech, which is made again by itself in a few seconds when a
prelim file has changed (`src/barks_ocr/utils/speech_table.py`). The table is
`~/.cache/barks-ocr/speech.sqlite`: verbatim dialogue, so it never leaves the machine. It has
every page once, under the title that owns it, one-pagers too. It took the place of
`barks-ocr-whoosh-find`, `-speaker-queue`, `-string-replacer` and `-speech-script`.

**Type-check.** `ty` is the primary; **pyrefly** is gated alongside it at **0 errors** with **no baseline file**. Keep it that way: fix a new finding, or suppress it at the line with a `# pyrefly: ignore[<rule>]` comment saying why. Rationale: `pyrefly.toml`.

**Toolchain bump.** `ruff` and `ty` are `==`-pinned; bump them deliberately on a branch with `bash scripts/bump-toolchain.sh`. Runbook: `../barks-compleat-reader/docs/toolchain-bump.md`.

## Vision-Pass Pipeline

The procedure is the `/vision-pass` skill (`.claude/skills/vision-pass/SKILL.md`);
the *reading* rules are in the generated `<out-dir>/roster.txt` and nowhere else.
The image budget, the cap-scan rules and the scripted close-out are in that skill.

A volume's last reading, every balloon read blind from the art and then compared, is
`scripts/vision/art_read.py`; its help has the steps.

**The prelim JSON is its own git repo** at `Fantagraphics-restored-ocr/Prelim`,
not the parent. Stage explicit file paths — never a directory, never a glob: a
pathspec of `"Carl Barks Vol. 2*"` matches Vol. 20 through Vol. 29.
The format is `json.dumps(d, indent=4)`, ASCII-escaped, with
**no trailing newline** -- but ONLY for `*-gemini-prelim-groups.json`.
`*-page-capture.json` and `*-panel-descriptions.json`, which an apply also
writes, are `indent=2`, **`ensure_ascii=False`**, **with** a trailing newline --
so a round-trip check must use the right escaping for the kind of file, or a
capture holding a non-ASCII glyph reads as mis-formatted when it is not. Prove the round trip before
any scripted edit, or a one-string change reformats the whole file. The prelim
repo's pre-commit hook now refuses a mis-formatted groups file, and (since
2026-09-16) also refuses a staged set spanning more than one volume -- a
deliberate corpus sweep needs `git commit --no-verify`, which skips both checks.

To work in a second checkout of that repo (a `git worktree`, so that hand edits
stay out of the tree another session is using), set `BARKS_OCR_PRELIM_DIR` to
its path: every `barks-ocr-*` command then reads and writes the prelim JSON
there, and `ocr_check` runs its git check there. Only the prelim root moves;
images, annotations and `Prelim-backups` stay put. A path that is not a
directory fails at import.

## Architecture

### Runtime API Keys

`barks-ocr` uses Google Gemini AI. The `.env.runtime` file contains `GEMINI_API_KEY` — do not modify or commit this file.
