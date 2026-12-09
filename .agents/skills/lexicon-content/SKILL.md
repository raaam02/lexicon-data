---
name: lexicon-content
description: Add or revise words, phrases, and idioms in lexicon-data. Use for choosing a source file, preserving entry IDs, writing bilingual cards, and validating content before a DEV-to-main pull request.
---

# Edit the shared lexicon

Work on `DEV`. Edit source JSON under `content/lexicon/`. The validator and publisher live in [scripts/catalog.py](../../../scripts/catalog.py).

- Put words in `content/lexicon/words/<first-letter>.json`. Put phrases and idioms in `content/lexicon/phrases.json` and `content/lexicon/idioms.json`, respectively. Start each new source file as a JSON array and use a unique filename stem, which becomes its published chunk ID.
- Search the entire lexicon by word and ID before adding an entry. Update the existing record when it already covers the intended word. Keep its ID and file location on ordinary edits. New IDs use `cet-word-<lowercase-hyphenated-term>`, such as `cet-word-on-the-fence`.
- Follow a nearby record's field names. Use `type: "vocabulary"`. Choose `noun`, `verb`, `adjective`, `adverb`, `phrase`, or `idiom` for `partOfSpeech`. Supply a definition in English, a Hindi meaning in Devanagari, and at least two distinct natural examples of the same sense. Include `synonyms` and `antonyms` arrays and leave them empty when no reliable relation fits. Keep `difficulty`, `tags`, and `estimatedDuration` consistent with the surrounding entries.
- Use original or redistributable text. If asked to add reading, quizzes, or games, establish the feed schema and consuming app support before publishing that content.

Run `python scripts/catalog.py`. Fix duplicates at the reported file and record position. For a large change, run `python scripts/catalog.py --publish <temporary-directory>` to inspect the output. Keep chunks under 512 KiB and aim for 256 KiB or less. If one grows too large, split that file and preserve the other chunk names.

Use the [commit-format skill](../commit-format/SKILL.md) to commit validated changes and open the `DEV` to `main` PR.
