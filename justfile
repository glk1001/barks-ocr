# The comic-building recipes, when that repo is cloned beside this one. `mod?` keeps
# this repo's own recipes working without it.

# The barks-comic-building recipes: `just comics` lists them, `just comics build 9`
mod? comics '../barks-comic-building'

# `uv run` re-syncs the project before every command and revalidates over the network
# any dependency it cannot resolve from disk or its cache. This repo is the one that
# really needs the switch: the `en-core-web-sm` dev dependency is a direct URL
# (github.com), so uv revalidates it on every sync, and every recipe below then fails
# with no connection whether or not it touches spacy. The wheel is already cached.
# UV_OFFLINE=1 runs from the installed venv; after adding or changing a dependency:
#
#     UV_OFFLINE=0 just check-ocr 9 /tmp/queue.txt
export UV_OFFLINE := env("UV_OFFLINE", "1")

uv_run := "uv run --project " + source_dir()

# The Kivy editor skips the sync altogether. Even offline, `uv run` stops if a package it
# wants is neither installed nor cached, whether or not the editor needs it. After a dependency change, run `uv sync` before using it.
uv_run_no_sync := uv_run + " --no-sync"

_default:
    @just --list --unsorted

# The comic-building lookups used most from here, flat: `just info 23`, not
# `just comics info 23`. Anything else comic-building stays under `just comics`.

# Get Fanta volume page and status info
[group('comics')]
info volume: (comics::info volume)

# Get one-pager build state (all one-pagers, or just one volume's)
[group('comics')]
one-pager-info volume="": (comics::one-pager-info volume)

# Get cover configured state (all covers, or just one volume's)
[group('comics')]
cover-info volume="": (comics::cover-info volume)

# Create whoosh index.
[group('OCR')]
create-index *extras:
    {{uv_run}} "barks-ocr-whoosh-index" main --volume 1-31 {{extras}}

# Find titles containing words.
[group('OCR')]
find-words words *extras:
    {{uv_run}} "barks-ocr-whoosh-find" --words "{{words}}" {{extras}}

# Search, count, correct or read the speech: just speech find "square eggs"
[group('OCR'), positional-arguments]
speech *args:
    {{uv_run}} barks-speech "$@"

# Open Vol/Page OCR files in editor
[group('OCR')]
open-prelim volume page:
    {{uv_run}} "barks-ocr-open-prelim" --volume {{volume}} --page {{page}}

# The bare `--` in the two recipes below is for Kivy, which reads the flags at import and
# rejects any it does not know.

# Show OCR annotations for the title a Vol/Page belongs to, starting at that page
[group('OCR')]
show-annotated-ocr volume page:
    {{uv_run}} "barks-ocr-annotate" -- --volume {{volume}} --page {{page}}

# Show OCR annotations for a title
[group('OCR')]
annotate-ocr-title title:
    {{uv_run}} "barks-ocr-annotate" -- --title "{{title}}"

# Open editor and show Vol/Page OCR annotations
[group('OCR')]
open-show volume page:
    just open-prelim {{volume}} {{page}}
    just show-annotated-ocr {{volume}} {{page}}

# Check OCR files for issues and write a kivy-editor queue file
[group('OCR')]
check-ocr volume queue_file *extras:
    {{uv_run}} "barks-ocr-check" --log-level WARNING --volume {{volume}} -o {{queue_file}} {{extras}}

# Invoke the kivy editor for one page only
[group('OCR')]
kivy-editor volume fanta_page group_id='0':
    KIVY_NO_ARGS=1 {{uv_run_no_sync}} "barks-ocr-kivy-editor" --volume {{volume}} --fanta-page {{fanta_page}} --group-id {{group_id}}

# Invoke the kivy editor for a queue
[group('OCR')]
kivy-editor-queue qfile:
    KIVY_NO_ARGS=1 {{uv_run_no_sync}} "barks-ocr-kivy-editor" --queue-file {{qfile}}

# The two checks run in this order on purpose. The second reads the Image column at face
# value, so a row whose image has drifted from the story it names would send it looking
# at the wrong page and report a fix as undocumented when it is not.

# Check the censorship fixes CSV against its own stories, then against the images
[group('censorship')]
check-censorship:
    just comics censorship-csv --check
    just comics check-censorship-csv
