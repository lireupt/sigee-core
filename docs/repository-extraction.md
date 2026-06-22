# Repository Extraction

This document describes how to create a new generic SIGEE repository with a clean history.

## Goal

The generic repository should contain the reusable product code and generic technical documentation only. It should not contain institution-specific history, academic dissertation material, private deployment notes, generated archives, or local secrets.

## Exclude From The Generic Repository

- `docs/thesis-support/`
- `docs/thesis-support.zip`
- private thesis or academic documents
- institution-specific deployment runbooks
- local `.env` files
- media uploads
- database dumps
- generated frontend/backend build outputs

## Checklist Before Export

Run:

```bash
git status
find docs -maxdepth 3 -type f | sort
git grep -n -i "aesilves\\|aesestagios\\|agrupamento de escolas de silves\\|escola.example\\|sigee.example\\|silves\\|algarve\\|faro\\|portim\\|helder" -- .
```

Expected remaining matches should be limited to:

- TLS cipher names such as `AES128`/`AES256`;
- false positives inside generic words such as `infraestrutura`;
- `escola.example` / `sigee.example` in tests and default config (these are the generic demo values, not institution-specific).

## Clean-History Export

From the source repository:

```bash
git switch product/generic-sigee-base
git status
git archive --format=tar HEAD | mkdir -p /tmp/sigee-generic && tar -x -C /tmp/sigee-generic
```

Create the new repository:

```bash
cd /tmp/sigee-generic
git init
git add .
git commit -m "Initial generic SIGEE codebase"
git branch -M main
git remote add origin <NEW_REPO_URL>
git push -u origin main
```

## Why Clean History

A clean initial commit avoids carrying institution-specific commit history into the generic product repository. It also makes future public maintenance simpler: the first commit is the generic baseline rather than an academic or institutional development timeline.

Use `git filter-repo` only if preserving selected history is a hard requirement. For a generic public baseline, `git archive` plus a fresh initial commit is simpler and safer.
