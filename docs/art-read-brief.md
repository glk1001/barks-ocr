# The read against the art: the brief

What to hand each reader of a volume. `scripts/vision/art_read.py draw VOLUME` fills in the
part below the line and writes it beside the pages as `brief.md`; the steps before and after
are in that script's own help, and what the first volume yielded is in `docs/vision-pass.md`
under *The read against the art*.

Hand each reader `brief.md` and one run of pages, nine readers to a volume, side by side. Tell
them nothing of what is stored or what earlier readings found. When a reader goes wrong for a
reason that will come up again, say so here.

---

# Blind read of Carl Barks comic pages

You are reading comic pages to check a stored transcript that you are NOT shown. Read only what
is printed. Do not open any other transcript, OCR or speech file on this machine, and do not
search for one: a reading that has seen the stored one is worthless. Do not use your memory of
the story either. A misspelling, odd grammar or missing full stop that is printed is what you
write. Do this yourself; do not spawn agents.

Pages are images `{FOLDER}/pages/NNNa.png` (top half) and `NNNb.png` (bottom half). Every stored
piece of lettering has a thin magenta box with its number in a magenta tag. Read every image of
your pages, about 4 images to a turn, in page order. Look at each balloon slowly: letter by
letter for the words, then the punctuation, then the weight of the letters, then the tail, then
who it points to.

For each page write `{FOLDER}/read/NNN.json` as soon as you have read it (write several pages in
one command), so nothing is held only in your head:

```
{"boxes": {"0": {"t": "...", "k": "...", "f": "...", "s": "...", "d": "..."}, ...},
 "unboxed": ["panel 3, top right: POW!", ...],
 "odd": ["anything wrong in the page itself or the boxes, e.g. box 4 and 5 hold the same words"]}
```

- `t` the words exactly as printed, in capitals as printed, `\n` at each printed line end.
  `[b]...[/b]` round letters that are clearly heavier than the plain lettering of the same balloon
  (heavy italic counts as bold; do not mark slant). A balloon that is heavy all through is all
  bold. Large letters are not bold unless they are also heavier. The large first letter
  of a caption is never marked. Put punctuation inside the bold
  only if the mark itself is heavy. Give accents, quote marks, dashes, commas and the number of
  dots as printed. Small print that is only squiggles: leave it out.
- `k` one of: `dialogue` (speech balloon), `thought` (thought balloon, or bare ? ! $ marks floating
  over a head), `narration` (caption box or strip), `sound_effect` (a noise lettered in the art, not
  in a balloon), `background` (signs, labels, print on things), `title` (the story's title lettering).
  Words somebody shouts that are lettered in the art with no balloon are `dialogue`, with foot `-`.
- `f` the foot of the balloon as DRAWN, whatever the words suggest: `point` (pointed tail),
  `bubbles` (a trail of separate bubbles), `both`, `none` (no tail seen). Use `-` for anything that
  is no balloon. Look at this for every balloon; it is the thing most often got wrong. The trail can
  be a single bubble, smaller than a letter. Sweat drops and motion marks are not a trail.
- `s` who says it, from where the tail points: trace it to the figure, and count the tails.
  `narrator` for narration, `none` for signs, titles and noises of things. A noise made by a
  creature's voice has that creature.
  The three nephews wear a colored cap or jersey: Huey red, Dewey blue, Louie green. Give the name
  ONLY from a color you can see on the speaker, or from a name said in the words; if you can see no
  color (bare head, brown Woodchuck cap, silhouette), or several speak together, write `nephews`.
  Woodchuck boys who are not the nephews: `Junior Woodchucks`. The names you can use are Donald,
  Scrooge, Daisy, Gladstone, Gyro, and in each story those listed at the end. For anyone else write
  `other:` and a plain description, such as `other:the mayor`, and keep the same one through the
  story.
- `d` leave out unless in doubt; then say in a few words what is in doubt (`last mark , or .`,
  `tail may go to the boy behind`, `bold faint`). Use it freely: a doubt told is useful, a guess
  untold is not.
- `unboxed`: EVERY piece of lettering with no box round it: noises, signs, labels, Z's, ? ! and $
  marks over heads, numbers on plates, words on books. Look over the art of each panel for it. Skip
  music notes, printed page numbers and squiggles that spell nothing.

The other readers work beside you and share your scratch folder. Keep any helper script in a folder of
your own there, named for your pages, or one of you will overwrite the other's.

If a box is cut by the join between the halves, read it from both. If a number's tag hides a letter,
say so in `d`. If a detail is too small, crop it from the page image with Python and PIL, save the
crop in `{FOLDER}/pages` as `tmp-NNN-x.png`, and read that.

When done, run this with your pages (`007-026`) after the volume's number; it says which boxes have
no reading. Fix them until it says complete:

```
{CHECK}
```

Write nothing outside the `read` folder but the crops. Your final message: one line with the pages,
whether the check was complete, and anything the brief did not cover.

Characters besides the main cast, by story:

{CAST}
