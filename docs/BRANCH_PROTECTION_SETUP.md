# Branch rules

```
feat/*, fix/*, chore/*, docs/*  ->  develop (alpha releases)  ->  main (releases)
```

GitHub enforces this with two rulesets, under **Settings > Rules > Rulesets**.

| Rule | `develop` | `main` |
|---|---|---|
| Changes need a pull request | Yes | Yes |
| Merge method | Squash | Merge commit |
| Approvals | 0, while there is one maintainer | 0 |
| Resolved conversations | Yes | Yes |
| Branch is up to date and checks pass | Yes | Yes |
| No deletion or force-push | Yes | Yes |
| Linear history | Yes | No |
| Administrators | May bypass on a pull request, never by pushing | Same |

When a second person joins, require one approval again.

## Required checks

| Check | Workflow | Branch |
|---|---|---|
| Code Quality Checks, Test Suite | Baseline CI | Both |
| API Image, Chat UI Image | Docker Check | Both |
| Dependency Review, Secret Scanning, CodeQL | Security Gate | Both |
| Validate PR Title | Lint PR Title | Both |
| Validate Branch Promotion Path | Branch Protection Validator | Both |
| Performance Benchmarks | Benchmarks | `main` |

A ruleset names jobs, not workflows. Rename a job and its rule in the same change, or every pull request waits for a check that never comes.

## Common problems

- **Title rejected:** use `type(scope): description`, with a lowercase description. Example: `feat(api): add user authentication`.
- **Branch rejected:** the name needs one of the prefixes above, and only `develop` can go to `main`.
