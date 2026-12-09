---
name: commit-format
description: Prepare lexicon-data commits and pull requests using the DEV-to-main workflow, staged catalog checks, and scoped commit messages.
---

# Commit and open a pull request

1. Check `git status --short --branch`. Work on `DEV` and preserve unrelated edits. In a new clone, track `origin/DEV`. Bring in newer `main` commits with a fast-forward when possible. Keep existing `DEV` commits if the histories diverge.
2. Run `git config core.hooksPath .githooks` once per clone. Run `python scripts/catalog.py`, stage only the task's files, and review `git diff --cached --check` and `git diff --cached`. The hook validates the staged snapshot, including entries in other files.
3. Commit with an optional real issue number, `type(scope): short description`, a blank line, and bullets describing the changes. Write multiline messages to a file and pass it to `git commit --file`.
4. For work being submitted for review, push `DEV` and check for an existing PR from `DEV` to `main`. Update that PR with the new commits, or open a draft PR with `gh pr create --draft --base main --head DEV` and a summary of the changes and checks. Keep requested local-only work local.
5. Verify the `validate-catalog` check. Leave the PR open for review unless a merge was requested. A merge to `main` triggers publication. Use a regular merge to keep the long-lived `DEV` history aligned.

```text
feat(lexicon): add three idioms about uncertainty

- Add Hindi meanings and contextual examples
- Preserve the IDs of existing entries
```
