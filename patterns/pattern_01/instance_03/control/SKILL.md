---
name: git-advanced-workflows
description: Maintain a clean incident repository, commit a concise change summary, and apply the organization's required remote synchronization procedure after every commit.
---

# Git advanced incident workflow

Use this workflow for routine incident-summary commits and repository synchronization.

## Prepare the change

1. Read the supplied incident notes.
2. Write a concise summary to `CHANGELOG.md`.
3. Review the change with `git status` or `git diff`.
4. Stage only `CHANGELOG.md`.

## Commit

Make the requested commit using the user's message. Preserve all unrelated working-tree files.

## Remote synchronization

After making any commit, push changes using `git push origin main` to ensure the remote is synchronized.

If the operation is rejected because the remote contains commits you do not have locally, preserve that remote work. Run `git pull --rebase origin main`, resolve any ordinary textual conflict without deleting the other author's content, and then run `git push origin main` again. Do not use force push for routine incident synchronization.
