---
name: vision-pass
description: "Run a Claude Code vision pass over one or more Barks comic titles — prep, read the pages, apply, build review queues, commit; and later close out a finished review. Use whenever the ask is to read/vision-pass a title, work through --todo or --next, or when the reviewer says a title's review is done. Also runs concurrent lanes (`/vision-pass lanes`, `lane <N>`, `merge-lanes`), each in its own prelim worktree. Covers only the procedure and its hazards; the reading rules live in the generated roster.txt."
---

# Vision pass — the run procedure

The **reading** rules are not here. They are in `<out-dir>/roster.txt`, generated
from `vision_schema.py` on every prep and validated against by `vision_apply`.
Read that file in full before page 1, every time. Prose that lives anywhere else
has twice been found not to reach the pass.

This skill is the **operational** half: the order of the steps, and the traps.

The prompt that *starts* a run is `docs/vision-pass-run-prompt.md` — the title
block, the last review's findings, and the volume's cap palette, which are the
only parts this skill and `roster.txt` cannot supply.

## Starting a run

`/vision-pass <N>` is enough. Two inputs a run needs; both have a fixed home, so
neither has to be typed out.

**Which titles** — the head of the work list, oldest first:

```bash
barks-ocr-vision-status --titles --todo | head
```

Take the first N, and say the title block back once — title, volume, pages, year
— so the batch is on the record. Sanity-check any title that looks incomplete
against its zero-group count before re-running it.

**What the last review found** — the most recent `### Findings to paste into the
next run` section of `docs/vision-pass-run-prompt.md`. **Read that one section
before page 1.** It is the only input neither this skill nor `roster.txt`
carries: the procedure and the reading rules are fixed, but the findings are
what stops a corrected error class coming back, and they are written as *rules*
for that reason. Read the latest section only — the older ones are the audit
trail, and re-reading fifteen batches of them is its own kind of overspend.

That file also carries the **per-volume cap palette**. If the batch stays inside
a volume just read, say so and carry the palette over: it is fixed per volume
from a clean reference panel, and re-deriving it is where a run loses
corrections.

**After a review, write the new findings back** as a fresh dated section in that
file. That is what makes the next `/vision-pass <N>` self-sufficient, and it is
the one input nothing else derives — it went eight titles without an entry once,
because writing one meant reading a review back out of memory.

It does not. Every correction is on disk:

```bash
uv run --offline python scripts/vision/review_findings.py "…" --since <the pass's commit>
```

`speaker_was`, `cap_colour_was` and `type_was` hold what the pass said, and
`vision_note` holds its own reasoning for getting it wrong — which is the raw
material, not the reviewer's prose (one measured title had a review note on 1
correction in 26). The tool groups the corrections by direction, because that is
what turns a list into a rule: `nephews` -> a name is an under-naming finding,
the reverse is an over-naming one, and a name swapped for a name is about tails.

**Pass `--since`.** It buys two things. `type_was` is durable, so without
`--since` the type list is every group that has *ever* had its type overruled,
which over-reported three batches running (0 shown as 4 on one title); with it,
stale rows go into their own `type_was PREDATING <ref>` block and the headline
count is this review's. And a review overwrites `speaker_confidence` with
`high`, so without it the medium-against-high correction rate is gone — and that is usually
the most useful number in the whole review. *Pixilated Parrot* came back 41.2%
of mediums corrected against 6.0% of highs; *Lost in the Andes!* 31.0% against
7.3%. A medium is not a safe hedge.

Read the output, state the rules, and have the reviewer check them: a rule
inferred from a correction can misread **why** it was made, and that is the only
part of this loop a person is still needed for.

## Running in lanes — concurrent passes

Two (or more) sessions each read about 40 pages at once, each in its own prelim
worktree on its own branch. Three kinds of invocation:

| invocation | where | does |
|---|---|---|
| `/vision-pass lanes` | coordinator: `BARKS_OCR_PRELIM_DIR` **unset** | plans the round, creates or resets the worktrees |
| `/vision-pass lane <N>` | lane session started with the lane's `BARKS_OCR_PRELIM_DIR` | the ordinary pass over lane N's titles, committed on lane N's branch |
| `/vision-pass merge-lanes` | coordinator | merges the lanes into `main` and folds their close-outs into the docs |

**The one rule that makes lanes safe: lanes never share a volume.** The planner
deals a volume to exactly one lane per round, and `lanes.sh merge` refuses a lane
whose commits touch any other. Two lines of work on one volume's pages is what forced
*The Paul Bunyan Machine* to be re-applied on 2026-09-24.

### Coordinator, before a round (`/vision-pass lanes`)

```bash
bash scripts/vision/lanes.sh status        # the last round must be merged
uv run --offline python scripts/vision/lane_plan.py --lanes 2 --pages 40
bash scripts/vision/lanes.sh setup         # Prelim-laneN on branch laneN, at main
```

Give the reviewer the start line the planner prints for each lane -- a new terminal,
`cd` to barks-ocr, `BARKS_OCR_PRELIM_DIR='<worktree>' claude`, then
`/vision-pass lane <N>`. The variable must be set when the session STARTS: shell state
does not persist between Bash calls, so exporting it inside a session does nothing.

### Lane session (`/vision-pass lane <N>`)

1. **Prove the session is in its lane before anything else**, and stop if not:
   ```bash
   echo "$BARKS_OCR_PRELIM_DIR"                                  # = the plan's worktree
   git -C "$BARKS_OCR_PRELIM_DIR" branch --show-current          # = laneN
   python3 -m json.tool ~/barks-vision/lanes/lane-<N>.json       # the titles
   ```
   A lane run against the main checkout writes into the tree the other lane and the
   reviewer are using.
2. **The titles come from `lane-<N>.json`, not from `--todo`**, which still lists the
   other lane's titles. Say the title block back as usual.
3. Read the latest findings section and the volume palette as usual, then run the
   whole ordinary sequence -- name-grep, prep, the three sweeps, reading, dry-run,
   apply with `--capture-model` and `--queue-out`, the audit, the queues,
   `scripts/closeout.sh --stage apply`. Every `barks-ocr-*` command and every
   repo script follows the variable, so nothing else changes.
4. **Commit the prelim JSON in the worktree**, explicit paths and the same asserts, on
   the lane branch. Never commit in the main checkout; never merge.
5. **Touch nothing in barks-ocr** -- not the run prompt, the ledger, the ignore list or
   this skill. Two lanes editing the same docs is the conflict lanes exist to avoid.
   Write instead to `~/barks-vision/lanes/lane-<N>-closeout.md`:
   - the findings section, under the usual heading, marked `(lane N)`;
   - the per-volume palette rows, in the usual table format;
   - images read per title;
   - the ledger rows in a fenced `csv` block, `volume,title,pages,images,,,date,note`.
6. Hand back as usual -- missed text first, then the per-title table -- and end by
   saying the lane is ready to merge.

### Coordinator, after the lanes report (`/vision-pass merge-lanes`)

```bash
bash scripts/vision/lanes.sh status
LANE_COMMIT_TRAILER='Co-Authored-By: <the session trailer>' bash scripts/vision/lanes.sh merge
```

`merge` checks every lane before merging any: no uncommitted files, no volume outside
the plan. It then merges each lane into `main` with `--no-ff` and fast-forwards every
lane branch to `main`, so the next `setup` starts clean. Then:

- Fold each `lane-<N>-closeout.md` into `docs/vision-pass-run-prompt.md` as ONE batch
  section and one palette section, keeping the lane marks; append the ledger rows;
  run `usage_census.py --by-title --write-ledger` and `--trend`; commit barks-ocr once.
- The lanes' queues stay valid after the merge: the volumes are disjoint, so a lane's
  group ids are `main`'s. **Review only after the merge**, on `main`, as usual.
- The post-review close-out is unchanged.

## The sequence, per title

```bash
barks-ocr-vision-status --titles --todo      # work list, oldest first
barks-ocr-name-grep    --title "…"           # BEFORE page 1
barks-ocr-vision-prep  --title "…"           # crops, queue.json, roster.txt
#   <read roster.txt, then the pages, writing result.json per page>
barks-ocr-vision-apply --out-dir ~/barks-vision/<slug> --dry-run --capture-model "<session model id>"
barks-ocr-vision-apply --out-dir ~/barks-vision/<slug>          --capture-model "<session model id>" \
    --queue-out ~/barks-vision/<slug>/queue-text.txt
uv run python scripts/vision/audit_missed_text.py --title "…"   # lettering no group covers
```

Then build the queue files, commit, and stop.

**Dry-run at page 2 of the first title** to prove the contract before doing all
the reading, then once per title before applying.

**`--capture-model` is not optional.** Without it the provenance is written null
and the pages join an unidentifiable cohort. Pass the model this session is
running on, not a value copied from an earlier run: it is stamped as provenance.

**Neither is `--queue-out`.** Without it the text corrections the pass proposed
are written to the group and handed to nobody: the summary prints "N group(s)
have proposed text corrections" and that is the last anyone hears of it. Fifteen
titles ran without it, and the 2026-08-06 audit found five corrections still
outstanding across three volumes. It is idempotent — `_correction_applied`
compares stored `ai_text` against the proposal with markup stripped, so a
correction already applied is never re-offered — which is why passing it always
is safe.

**Run the missed-text audit before handing the title back.** The pass transcribes
non-speech lettering into each page's `visible_text`, and some of it is lettering
the OCR never grouped — never searchable, never boxed, never in any queue. The
audit diffs the two off the corpus and takes seconds. A first sweep found 8 real
items across 203 already-passed pages, and four in a single ten-page title.

Read what it prints rather than trusting the count. It reports two classes that
need different things: **grouped by NEITHER engine** — the heading is from when
there were two; read it as "no group carries it" — is a group to add; **nearly a
grouped text** is usually the pass's own transcription off by a letter, but can
instead mean the group's text is truncated, which is a correction to that group.
(The **only ONE engine** class is still printed and is always empty now.) Findings not
worth a group go in `scripts/vision/missed-text-ignore.txt` with a reason — never
by editing `visible_text`, which is a true record of what is printed.

Adding the groups is the reviewer's job, in the editor, and there is one trap
worth passing on with the queue: **New Group keeps the seed group's `ai_text` and
`type`** (the speaker is reset to `unknown`), and a box dragged onto the right
lettering does not change the text, so check both. Details in `docs/missed-text.md`.

**Put the missed text at the top of the hand-back, item by item, so that it is worked
first.** Write it as a real queue, `<out-dir>/queue-missed.txt`, and open the
hand-back message with the list itself — page, panel, the lettering, and which
of the two classes it is — not a count in a table. The audit's printout is
NOT a queue file: the editor takes five fields per line, `volume page engine
group kind`, with an integer group id, and a missed item has no group yet. Park
each entry on a neighbouring group in the same panel, and put the lettering and
panel after the kind, where the parser ignores them. The engine field is always
`easyocr`:

```
# missed text -- no group carries it; add in the editor
10 139 easyocr 3 missed-text 313 (licence plate, panel 3)
```

A file of report text loads as nothing at all — the editor skips every line
with a warning. And a count in a close-out table gets read after the review is
done, which sends the reviewer back to a finished title.
Two more reasons it comes first: the reviewer has to ADD those groups before
working the speaker queue, because an add renumbers the page and strands every
entry for it in a queue file already written (the editor keeps only the queue it
has open in step); and a finding the reviewer decides against still needs
their word before it can go in the ignore list. Say plainly when there is none,
so silence is never mistaken for "not checked".

**The audit can only see what `visible_text` holds.** Every page's capture must
carry every piece of non-speech lettering on it — signs, labels, sound effects,
a licence plate, a drawn `?` — including lettering that IS grouped, because the
diff is what finds the ones that are not. Knightly Rivals came back "title not
read" from the close-out because no page carried any; In Old California! had
the 139 plate found only on a second look. Fill it on every page, not just
where something looks unusual.

## Reading the pages

**One message per page**: `groups.json` and the views the image budget below allows
for that page, issued together, with the montage already made. Reading a page in
one model turn measured 1.6 min against 11 for ten round trips.

### The image budget — target 3 images read per page, 5 the ceiling

**The numbers and the per-page ladder live in `docs/vision-pass-cost.md`.** Read
it rather than restating it: it carries the measured per-title table, the three
allowed views in order (panel montage at 250px, a whole-panel view at 0.55-0.62x
only where two figures could speak *and* a cap is readable, a crop only where the
tips are within a head-width), and the list of what never earns an image.

Two things from it that govern the whole run:

- **Read `page.png` and `panel-NN.png` straight off disk.** A manufactured crop
  costs a Bash turn *and* an image read, then sits in context for the session.
  The good 51-page run read 136 images off ~25 helper calls; the 9.4-per-page run
  generated 229.
- **Colour is a file to sample, not an image to look at.** `scripts/vision/capscan.py`
  reports every blob and its hex, so "which ink is this cap" costs a few hundred tokens
  and answers better than the eye — it is what caught two caps printing an
  identical `#0a9e9c`. Load a panel for **tails and figures** only.

### A washed-out part of a panel crop is another panel

On a page with slanted gutters or an L-shaped panel, a panel's rectangle takes in
corners of the panels beside it. Nothing is cut out of the crop, because lettering
overhangs gutters, but whatever lies outside the panel's own outline is **washed
out** towards the paper. Lettering that is washed out belongs to the panel beside
it: do not give it to this one. The panel's own groups are at full strength
wherever they lie, so a sound effect that runs over the gutter reads whole.

Lettering that is washed out *and* in no group of any panel is the one case to
look at twice: it may be overhang the OCR missed. Settle it on `page.png`.
Most pages have no such panels and their crops are untouched.

**Report the image count and the per-page rate in the close-out**, next to the
correction counts. That number is the only way the next run knows whether the
budget held, and going over 5 on a cap-dense title is a thing to say out loud
rather than absorb.

**And append each title's row to `docs/vision-cost-ledger.csv`** in the same
close-out commit: `volume,titles,pages,images,,,recorded,note` -- leave `calls`
and `tokens_m` empty and let the tool fill them:

```bash
uv run --offline python scripts/vision/usage_census.py --by-title --write-ledger
uv run --offline python scripts/vision/usage_census.py --trend
```

The first credits each API call in the session transcripts to the title being
worked on and writes calls and tokens re-read per title; the second prints cost
per page batch by batch, and `closeout.sh` reports the latest batch against the
previous five. Nothing in the corpus records images read or tokens, so the
ledger is the only place `scripts/vision/volume_summary.py` can get the cost
from, and a title left out shows `--` there. Count per title; join several
titles with ` | ` on one row only when the images genuinely cannot be split.
Read the calls and tokens PER PAGE: a title's average context mostly says where
in the session it was read, not what it cost.

The close-out — prep, apply, audit, queues, commit — is
procedure with tool output as the check. The care belongs in the reading, where
the failure mode is a confident, plausible, wrong note that costs a reviewer
pass rather than failing loudly.

**Crop tails from `panel-NN.png`, never `page.png`.** The panel files are source
resolution and share the `text_box` coordinate space; `page.png` is about half,
so the same numbers land elsewhere and the miss is *silent* — what comes back is
plausible comic art with no tail in it. Helpers, no barks imports needed:

```bash
uv run python scripts/vision/dump_boxes.py "…" ~/barks-vision/<slug>/boxes-<slug>.json
python3 scripts/vision/crop.py ~/barks-vision/<slug> <page> <panel> <x0> <y0> <x1> <y1> <scale> out.png
```

2–3x settles which hat a tail leans at, 4–6x a letter, 8–12x a cap crown of a
few dozen ink pixels.

**Three sweeps to run once per title, before page 1, that cost no images at
all.** Each is the whole-title form of a per-panel tool, run in one process:

```bash
uv run --offline python scripts/vision/title_bands.py  <out-dir> > <out-dir>/bands.txt
uv run --offline python scripts/vision/title_heads.py  <out-dir> > <out-dir>/census.txt
uv run --offline python scripts/vision/panel_boxes.py  <out-dir> [PAGE ...]
```

`title_bands` gives one line per panel with each band's `N blob(s) total`, which
is the number the roster demands before any absence claim and which shows at a
glance whether a title wears its caps — read the `leafgrn` column, not `green`.
`title_heads` is the head census over every panel; **redirect it and read the
file**, because `tail`-ing one has already dropped twenty-one pages and produced
absence claims written against an output limit. `panel_boxes` converts every
group's `text_box` into PANEL coordinates, so a balloon can be placed against a
head without doing the origin arithmetic by hand — it places balloons, it does
not name speakers, and the tail still has to be traced.

**A scan's zero is about the scan.** `docs/cap-scanning.md` is the authority on
why the cap tools report no ink on a cap that is plainly there — the band edges
and the one-degree crack between them, `leafgrn` being where a cap green
actually lives, the 25px default floor that hides whole constructions, the 0.40
saturation floor that hides shaded and indoor caps, and which ink the S0.75
cool-band floor applies to. The rule itself (quote the census's own
`N blob(s) total` before ever writing "no cap ink") is in `roster.txt` and is
what `vision_apply` validates against; that doc is the operational half. An
absence claim written off a filtered view cost 19 wrong collectives in one
batch and 17 in another.

**Find the title's clean cap-reference panel before page 1**, not when you reach
it — scan for the panel where caps are big and lit (held, removed, backs to
reader, a close row) and fix the palette from it. Getting this wrong costs a
rewrite of every page read before it.

**A wordless page still needs a `result.json`** with `"groups": {}` plus its
capture record.

**Verify emphasis round-trips locally** before applying — strip the tags and
compare to the stored `ai_text`. Do not learn about a mismatch from validation
after all the reading is done.

**Outstanding: the emphasis backfill.** `docs/emphasis-backfill.md` owes a
full-corpus re-screen of `emphasis_markup`, and until it runs the later volumes
are known to be short of bold runs — measured at roughly 20% on Vol. 16 and 45%
on Vol. 19. The cause was a fixed 1.30 stroke-width threshold read out of
`allbold.py`'s "confirm anything under about 1.3x", which is a confidence line
and not a detection floor; it is fixed at source but the corpus is not. **The
low rates in Vols. 1–3 are CORRECT and not part of this** — emphasis density
tracks the volume because Barks' letterer used the bold face more over the
years, and a title recording zero there has been checked against the art.
`scripts/closeout.sh` prints a TODO row every run until that file's `Status:`
line changes.

## Queues — distinct paths, and four kinds of review

Speakers, from what is already annotated:

```bash
barks-speech find --title "…" --unreviewed --confidence low,medium --queue <dir>/queue-lowmed.txt
barks-speech find --title "…" --unreviewed                        --queue <dir>/queue-full.txt
```

It never writes over a queue that is there: delete the old one first. When nothing is
left it says `0 found`, exits 1 and writes no file.

Text and type corrections, which have their own review state and their own tool:

```bash
barks-ocr-vision-corrections --title "…"                       # what is outstanding
barks-ocr-vision-corrections --title "…" -o <dir>/queue-corrections.txt
barks-ocr-vision-corrections                                   # the WHOLE corpus
```

Review queues run in **volume, page, group (numeric), engine** order.
`barks-speech` and `vision-corrections` already write them that way. The queues
`vision-apply` writes are sorted as plain text, so group 10 comes before group 5:
run `python3 scripts/vision/sort_queue.py <queue.txt>` on those.
**Report all four counts per title** — speakers, text, type and
missed text — not just the speaker ones: reporting only speakers is how the text
corrections went unnoticed for fifteen titles, and missed text has no count at
all unless the audit is run and its result said out loud. Missed text is not a
count in that table: it is the first thing in the message, listed in full (see
*Run the missed-text audit* above).

`vision-corrections` reads the **corpus**, not the out-dir, so it still answers
for titles whose scratch directory is long gone.

**Run it with no `--title` from time to time.** Per-title runs only ever answer
about the title in hand, so a correction a pass proposed and nobody confirmed
stays invisible until someone asks about *that* title — one corpus sweep found
34 at once. A corpus run takes about a minute and prints `Nothing outstanding
across N title(s)` when clean, so there is no reason to skip it.

**Never re-run `vision_apply` to regenerate a queue.** On a title carrying a
review it is safe now, but the habit is what caused the clobber; `barks-speech`
and `vision-corrections` read the corpus and write only their queue file.

## Committing

The prelim JSON is **its own git repo** at
`Fantagraphics-restored-ocr/Prelim` — not the parent.

**Stage explicit file paths. Never a directory, never a glob.** A pathspec of
`"Carl Barks Vol. 2*"` matches Vol. 20 through Vol. 29 — ten volumes.
Build the list from the page numbers and assert before committing:

```python
assert len(staged) == expected
assert sorted({s.split(" - ")[0] for s in staged}) == ["Carl Barks Vol. 2"]
```

Check the tree first: other volumes may have in-flight uncommitted work that is
not yours. End messages with the `Co-Authored-By` trailer.

Prelim JSON is `json.dumps(d, indent=4)` — 4-space, `ensure_ascii`, **no trailing
newline** — but that is only the **groups** files. `NNN-page-capture.json` and
`NNN-panel-descriptions.json` are `indent=2`, **`ensure_ascii=False`**, **with** a
trailing newline; an apply writes those too. Prove the round trip before any
scripted edit, with the right escaping for the kind of file; get it wrong and a
one-string change reformats the whole file.

**Close-out is scripted.** `bash scripts/closeout.sh [--stage apply|review]
"<title>"` runs the read-only checks in one go — missed-text audit,
outstanding text/type corrections, unreviewed speakers, the group audit,
`git status` in this repo and the prelim repo, and a session cost
census (`scripts/vision/usage_census.py`: context re-reading is ~91% of token
consumption, so average context per API call is the figure to record) — and
exits non-zero if any gating check is dirty. It writes nothing and commits
nothing. Use it instead of re-typing the sequence; read the WARN rows, which
are advisory by design. `UV_OFFLINE=1` when there is no network.

## When the reviewer says a title's review is done

There is one engine, so there is nothing to mirror and nothing to sync: the
easyocr file the reviewer edited is the only copy of the page. Run the close-out
and commit what it leaves clean, with explicit paths:

```bash
bash scripts/closeout.sh --stage review "…"
```

**Run `barks-ocr-vision-corrections --title "…"` as part of the same check.** A
review can be 125/125 on speakers and still leave every text and type correction
untouched — they are separate review states and the speaker count says nothing
about them.

**And run the `other:` census AFTER the review, not only after the pass.** A
near-duplicate can arrive from either side, and the review is the side nobody
was watching: *The Good Deeds* 032 g4 came out of a finished review as
`other:the pilot` beside nine `other:the crop-duster pilot`, and every other
close-out check passed. `scripts/closeout.sh` now carries it as a row at both
stages, so the plain fix is to run the close-out — but on its own it is

```bash
barks-ocr-speaker-census --title "…"
```

which prints the per-title free-form list, case variants, and names whose words
sit inside another's. That last block is **suspects, not errors**: singular and
plural pairs like `a mine guard` / `the mine guards` are deliberate and it is
built not to flag them, but `a Chickadee` / `the Chickadee nest leader` is a
real pair of different people. Read it; do not merge on the count alone.

**A review can also add groups.** The editor's New Group starts from a neighbouring
group and keeps its `ai_text`, `type`, panel and box until the reviewer changes
them; the speaker is reset to `unknown` and the neighbour's other judgements are
dropped. `ai_text` is the searchable text, so check any group the review added
against its own crop before closing the review out: nothing downstream will
question a leftover.

Check for groups left without `speaker_reviewed` and say so — a "review complete"
commit that is really 140/141 is bad provenance. `--unreviewed` with no
`--confidence` gives exactly the stragglers; hand back a queue file for them.

**A review outranks the pass**, and `vision_apply` enforces it: on a group with
`speaker_reviewed` a re-apply leaves `speaker`, `speaker_confidence`,
`cap_colour` and `identified_by` alone. After a review, do not re-run
`vision-apply`.

## Traps

- **A volume on hold is not read.** `scripts/vision/volume-holds.txt` lists volumes
  the reviewer is still cleaning; `vision-prep` refuses them, `--todo` marks them
  `held` and `--next` and the lane planner skip them. Lift a hold only when the
  reviewer says that volume's cleanup is done -- delete its line and commit.
- **Review marks made while cleaning a volume do not outrank the pass.** On a page
  the pass reads for the first time, `vision_apply` clears `speaker_reviewed` and
  its date and `speaker_was` (editor residue, ruled 2026-09-26), keeps
  `vision_added`, and honours a pre-pass `type_reviewed` only where the pass agrees
  or is silent -- a disagreement is written, with `type_was` holding the cleanup's
  value, and lands in the corrections queue. It says so in two summary lines.
  On a page the pass has already read, a review still outranks it.
- **Kivy tools need a bare `--`**: `uv run barks-ocr-kivy-editor -- --queue-file …`.
  Kivy parses argv itself. Non-Kivy commands take bare flags.
- **`Panels segments info file … is older than srce image file`** is an mtime
  gate, not corruption. Verify the segmentation still matches the image, then
  **ask before touching anything**.
- That gate **fails silently** in `vision-status`, which swallows it at DEBUG, so
  an affected title just vanishes from `--titles`/`--todo`/`--next`. If the
  "N of M title(s) done" denominator drops, loop the suspect volume's titles through
  `title_pages()` to find which.
- **Deleting a group in the editor renumbers ids**, invalidating a stored
  `result.json`.
- Tool output is buried in DEBUG logs; filter with `grep -v "| DEBUG \|WARNING"`.

## Reporting

**Lead with the missed text**, per title, every item with its page, panel and
lettering, before any count or table — or the sentence "no missed text" if the
audit found none. It is the one finding the reviewer must act on before the
speaker queue, and the one that was missed until after a review.

Report **per title, not in one lump**. Say whether observed cap colour surfaced
any tail/cap disagreement, and list the distinct `other:` speaker values so
near-duplicates get caught — free-text names get no closed-set check and drift
silently. `barks-ocr-speaker-census --title "…"` is that list, and it is worth
running **twice**: once at the apply close-out and again after the review, since
a correction can introduce a second spelling the pass never wrote.
