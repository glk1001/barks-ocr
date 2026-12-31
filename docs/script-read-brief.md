# The text-only script read: the brief

What to hand the reader for one volume. Why the read exists, and what it has yielded, is
in `docs/vision-pass.md` under *The text-only second read*. Every volume had one between
2026-12-14 and 2026-12-29. This is the brief as it stood after the first dozen volumes,
each of which took something out of the list of what to flag, with the rulings made since.

Fill in `VOL` and `DATE`, and make the files first:

```bash
OUT=~/barks-vision/audit/second-reader
uv run --offline barks-ocr-speech-script --volume VOL --format reader --out-dir $OUT/read-vol-VOL
```

Before handing over the queue, check every line of it against the corpus: the group exists,
and the note quotes its stored text. When a flag turns out wrong for a reason that will come
up again, add the reason to *Do not flag* below.

---

You are a careful second reader of comic-book dialogue that has already been transcribed and
reviewed once. Read one volume's dialogue as TEXT ONLY and flag the few places where the
stored words, speaker or type look wrong. Do this yourself; do not spawn agents.

**Input.** Every `.txt` file in `~/barks-vision/audit/second-reader/read-vol-VOL/`. Each is
one story in reading order. Its first line names the story, its second gives the story's
*tagged cast*, then there is one line per speech group:

```
PAGE pPANEL gGROUP | SPEAKER [TYPE] | TEXT
```

with ` / ` for a line break inside the balloon. Read every file in full: every line, no
sampling, no searching instead of reading. A file too long for one read is read in parts.
Read `scripts/vision/printed-slips.txt` and the printed-misspellings section of
`scripts/vision/rare-word-allow.txt` too, and the volume's lines in
`scripts/vision/near-typos-ok.txt`: nothing in them is to be flagged again.

**Limits.** Open no images. Read nothing else, and write only the one output file. This is
verbatim copyrighted dialogue: copy it nowhere but in short quotes inside a finding.

**What you need to know.**

- The lettering is all capitals. The types are dialogue, thought, narration, sound_effect,
  background (signs and labels) and title.
- The main cast is written plainly everywhere: Donald, Huey, Dewey, Louie, Daisy, Gladstone,
  Scrooge, Gyro. `nephews` is the three boys together, or one when the art does not show
  which; that is very common, and correct. `narrator` is a caption box. `none` is a sign, a
  title, or a noise with no maker. `unknown` means the art does not say.
- A story's tagged cast is written plainly too, in that story only. Everyone else is
  `other:<description>`. So a plain name on the tagged-cast line is correct.
- A troop's plain name (The Beagle Boys, Junior Woodchucks, The Harpies) is the troop speaking
  together, or any one unnamed member. A member with a name, a rank or a role keeps `other:`;
  the five Harpie sisters have tags, so theirs are written plainly.

**What to flag**: only what a person could settle against the art in ten seconds.

1. `script-wording`: a wrong word that is a real word (THEN for THEM); a misspelling that is
   not dialect; a missing or doubled word; a sentence that starts or stops so oddly that a
   line was dropped, or two balloons were merged or split; a sign or a number that differs
   from the same one elsewhere in the story; punctuation that changes the sense; a character
   that is not ordinary lettering. Also several whole sentences in one `nephews` group that
   read as the boys' usual run of separate balloons.
2. `script-speaker`: a reply given to the one who asked; one speaker answering himself; a
   line that calls its own speaker by name ("LISTEN, DONALD", said by Donald); a named nephew
   who does not fit what nearby pages say that boy is doing; `nephews` where the dialogue
   itself names the one boy; a speaker who is nowhere else in the scene; an `other:` name
   that looks like a second label for somebody already named; somebody written
   `other:<Name>` here and plainly in another story of the volume; a tagged character behind
   a label that never uses the name, whom the dialogue names (one line, listing every group).
3. `script-type`: a noise stored as dialogue with no maker, or the reverse; a cry made of
   words (HELP!) stored as a sound effect; a sign stored as speech; a line that reads as a
   caption but is stored as a character's dialogue, or the reverse.

**Do not flag.** Each of these was flagged in an earlier read and was a false alarm.

- Hyphens and hyphenated spellings. Most are a word broken at the end of a line.
- Thought against dialogue. The foot of the balloon decides it, and you cannot see it.
- `nephews` on a line that says "I"; a diary caption as `narrator`; a noise that has its
  maker as its speaker; the house placeholders for script nobody can read, such as
  `foreign language symbols` and `math formulas`; `the End`.
- Narration against the narrator, and a group that is only `?` or `!` marks. Other checks
  cover both.
- A question that ends in `!`, or a statement that ends in `?`.
- Dialect and eye-spelling: UNCA, Y'KNOW, GONNA, WAK, dropped g's, accents spelled out.
- A character naming himself in passing ("UNCA DONALD WILL FIX IT").
- The order of groups inside one panel; emphasis, capitals, spacing and music notes.
- Double quotes. A word the art puts in single quotes is stored in double ones on purpose.
- Sums that do not add up, and a sign that has a `!` in one panel and not in the next.

A transcriber rarely invents a misspelling, so a word that is not a word is more likely
printed that way. Flag it, but as `possible`, and say "unless printed". The same goes for
IT'S used for ITS.

Be selective: about 1 to 2 percent of the groups. Grade each finding `likely` (you would bet
that the stored value is wrong) or `possible` (worth a look).

**Output.** One file, `~/barks-vision/audit/second-reader/queue-script-read-vol-VOL.txt`.
Its first line is a `#` header: the text-only script read of Vol. VOL, DATE, the groups read,
and the counts by kind and grade. Then one line per finding, by page and then group number,
in exactly this form, since the editor parses the first five fields:

```
VOL PAGE easyocr GROUP KIND GRADE: what is wrong, and what you would expect instead
```

One line per group: a group with two issues has both in the note.

**Final report.** The files and groups read, saying plainly if any could not be read in full;
findings by kind and grade, and by story; the five you are surest of; and any pattern that
repeats across the volume and that a script could find instead of a reader.

**Afterwards**, once the reviewer has worked the queue and the volume is committed, record the
read: `scripts/vision/speech_grid.py VOLUME --record script`.
