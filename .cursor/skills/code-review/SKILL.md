---
name: Code Review
description: Create a thorough code review before merging to plus.
---

## Instructions

### 1. Gather the diff

The development branch is `plus`. Always fetch and diff against it. Use the remote called `origin`. If there is no remote called `origin`, use the remote which references `gitlab.com:big-dig-data/celus.git`.

```bash
git fetch origin plus
git diff origin/plus...HEAD
```

If you cannot find a suitable remote, use the local copy of the `plus` branch and mention it in the review.

Ignore untracked files in the repository.

Read the full context of every changed file - not just the diff lines - so you understand how the new code interacts with the rest of the codebase.

### 2. Reference materials

Read `CODING_STANDARDS.md` at the repository root before starting the review. Apply its rules when evaluating both backend and frontend changes.
You can assume that all the tests are passing when you are doing the review.

### 3. Review scope

- Backend (Python/Django): models, views, serializers, logic, tasks, tests, migrations.
- Frontend (Vue/JS): components, store modules, API calls, styles, tests.
- Migrations: review new migration files for correctness and safety (e.g. missing `RunPython` reverse, data-loss risks, index impact on large tables).
- Localization: only check for typos in localization strings. Do not suggest alternative wording or phrasing.

### 4. What to check

- Bugs: logic errors, off-by-one, race conditions, missing null/edge-case handling, security issues, incorrect query filters, wrong HTTP methods, broken permissions.
- Code quality: DRY violations, inconsistent patterns compared to the existing codebase, missing type hints, unclear naming, overly complex functions, dead code.
- Codebase cohesion: new code must follow patterns already used in the codebase. If a similar pattern exists elsewhere, the new code should reuse or mirror it.
- Error handling consistency: if error handling is added to one endpoint, verify similar endpoints handle errors the same way.
- Test coverage: ensure there are tests for logical functions where mistakes are easy to make. Flag untested new logic. Check that the test are actually testing what they propose to test.
- Naming consistency: Look for inconsistencies between function/method names, their docstring and what they actually do.

### 5. Output format

Produce two reports:

#### Bug Report

- Try to distinguish 3 severity leves: high, medium low.
- Explain what the bug is and why it matters.
- Proposed fix(es): list every reasonable fix you would consider. If there are multiple options, list them all so we can discuss.

If there are no bugs, state that explicitly.

#### Code Quality Report

- Issue: describe what is wrong and reference the existing pattern it should follow, if applicable.
- Suggestion: propose how to fix it. List multiple options if relevant.

#### Summary

After both reports, include a short summary of the changes (what was added/changed/removed and why).
Try to write the summary so that the reviewer which did not write the code would understand the changes.
