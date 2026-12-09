# Lexicon data

Public vocabulary, phrases, and idioms for reuse by multiple apps.

## Edit

- Edit the JSON arrays under `content/lexicon/words/` on `DEV`, then open a pull request from `DEV` into `main`.
- Use the first letter to find a word. Keep its ID when editing it. Give new entries a unique `cet-word-<term>` ID, using hyphens in place of spaces.
- Put phrases and idioms in their corresponding files with `partOfSpeech` set to `phrase` or `idiom`. The download format uses the same fields for all three.
- Supply a Hindi meaning, an English meaning, two different usage examples, and any applicable synonyms and antonyms. Empty synonym or antonym arrays are valid.
- Keep learner data, private drafts, and content without redistribution rights outside this repository.

Run `python scripts/catalog.py` to validate the whole catalog. To check the staged version automatically before committing, run `git config core.hooksPath .githooks` once per clone. GitHub runs `validate-catalog` on `DEV` pushes and on pull requests to `main`. The protected `main` branch requires this check to pass. The PR check requires the source branch to be `DEV` in this repository.

## Publish

A validated change on `main` generates minified UTF-8 files on the `published` branch. The stable source filename identifies its download chunk. A changed chunk gets a new SHA-256 path, and unchanged chunks retain their paths. Each chunk targets 256 KiB and may not exceed 512 KiB. If a chunk exceeds the limit, move some entries into a new file with a distinct name.

The manifest is at `https://raw.githubusercontent.com/raaam02/lexicon-data/published/manifest.json`. Bundle seed data remains usable on first launch offline.

Use `python scripts/catalog.py --publish /path/to/output` for a local preview. The published format is a manifest with per-feed revisions and `{ "schemaVersion": 1, "records": [...] }` chunk files. The lexicon currently uses one definition per stable entry. Study and game feeds can add their own schemas when introduced.
