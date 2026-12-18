# CI integration

`locale-diff-check` is designed to be a normal build step: install it, run it
against your catalogs and let the exit status decide the job outcome. It needs
no credentials, network calls or services at check time. Python 3.11+ is the
only runtime requirement.

## Exit status as the gate

By default any active `error` exits **1**; warnings alone exit **0**. Use
`fail_on = "warning"` in TOML or `--fail-on warning` to make warnings blocking.
Findings at or below the threshold still produce a full report before the
non-zero exit. Configuration, baseline and usage problems exit **2**; an
unusable source catalog also exits non-zero (1).

Baselines let a pipeline block new regressions immediately while an existing
repository pays down old findings. Commit the baseline file, run normally in
CI, and update it deliberately when findings are resolved or reviewed.

## GitHub Actions

### SARIF with code scanning

This is a complete workflow for a repository that keeps its config at
`config/locale-diff-check.toml`. Adapt the config path and install method to
your layout.

```yaml
name: Localization QA

on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read
  actions: read
  security-events: write

jobs:
  localization:
    name: Check translation catalogs
    runs-on: ubuntu-latest
    steps:
      - name: Check out repository
        uses: actions/checkout@v7

      - name: Set up Python
        uses: actions/setup-python@v7
        with:
          python-version: "3.13"

      - name: Install locale-diff-check
        run: python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"

      - name: Run localization checks
        run: >-
          locale-diff-check
          --config config/locale-diff-check.toml
          --format sarif
          --output l10n-results.sarif

      - name: Upload SARIF
        if: always() && hashFiles('l10n-results.sarif') != ''
        uses: github/codeql-action/upload-sarif@v4
        with:
          sarif_file: l10n-results.sarif
          category: locale-diff-check

      - name: Upload report artifact
        if: always() && hashFiles('l10n-results.sarif') != ''
        uses: actions/upload-artifact@v7
        with:
          name: localization-report
          path: l10n-results.sarif
          if-no-files-found: error
```

The check step exits non-zero when findings reach the threshold, so GitHub
marks the job failed. The `if: always()` upload steps still run and make the
results visible when they matter most — on a failing run. If configuration
fails before a report exists, `hashFiles(...)` is empty and upload is skipped.

Notes:

- `security-events: write` lets the CodeQL SARIF action create code-scanning
  alerts. `actions: read` is used by code scanning on private repositories and
  is harmless on public ones. Do not grant extra permissions such as write
  access to contents.
- Code scanning availability depends on the repository/plan (public
  repositories support it; private repositories generally require GitHub Code
  Security). When unavailable, use annotations, Markdown or JSON artifacts
  instead.
- SARIF results refer to report-relative paths such as `locales/fr.json`,
  which correspond to repository paths when the config directory is the
  repository root. If your config sits below the root, upload paths are
  relative to that config directory; keep that layout in mind when viewing
  alerts.
- Only active findings enter `runs[0].results`; ignored and baselined findings
  remain summary counts. SARIF rules carry the complete registry and link to
  `docs/rules.md#<rule-id>` for remediation help.
- Third-party actions are referenced by major version above. For stricter
  supply-chain hardening, pin full commit SHAs with Dependabot updates.

### Inline annotations without code scanning

`--format github` prints native workflow commands. GitHub renders one
annotation per active finding on the changed lines in pull requests; no
special permissions are required.

```yaml
      - name: Annotate localization findings
        run: >-
          locale-diff-check
          --config config/locale-diff-check.toml
          --format github
```

Each line looks like:

```text
::warning file=locales/de.json,title=locale-diff-check: untranslated (de)::[de] /status/offline: Translation is identical to the source value.
```

Per-character state and URL escaping follows the workflow-command protocol.
The exit code still gates the step. Parsing only happens inside GitHub
Actions; run locally it is just readable text.

### Markdown job summary

The `markdown` reporter produces tables intended for
`$GITHUB_STEP_SUMMARY`. You can run the check twice (for example SARIF plus
Markdown) or pick just one format. To add a summary even when the gate fails:

```yaml
      - name: Add localization report to summary
        if: always()
        run: |
          locale-diff-check --config config/locale-diff-check.toml \
            --format markdown --output l10n-summary.md || true
          if [ -f l10n-summary.md ]; then
            cat l10n-summary.md >> "$GITHUB_STEP_SUMMARY"
          fi
```

Using `|| true` here is safe only because this step is for display and a
separate gating step already sets the job result. Do not mask the gate step
itself.

### JSON artifact for custom tools

```yaml
      - name: Produce machine-readable report
        if: always()
        run: |
          locale-diff-check --config config/locale-diff-check.toml \
            --format json --output l10n-report.json || true

      - name: Upload JSON report
        if: always() && hashFiles('l10n-report.json') != ''
        uses: actions/upload-artifact@v7
        with:
          name: localization-json
          path: l10n-report.json
```

The JSON contract (`schemaVersion: 1`) is:

```json
{
  "schemaVersion": 1,
  "tool": {
    "name": "locale-diff-check",
    "version": "1.0.0",
    "informationUri": "https://github.com/ZC-6/locale-diff-check"
  },
  "summary": {
    "errors": 1,
    "warnings": 1,
    "ignored": 0,
    "baselined": 0,
    "baselineStale": 0,
    "failOn": "error",
    "passed": false,
    "sourceLocale": "en",
    "sourceFile": "locales/en.json",
    "sourceKeys": 3,
    "targets": 1
  },
  "targets": [
    {"locale": "fr", "file": "locales/fr.json", "keys": 3}
  ],
  "issues": [
    {
      "rule": "placeholder",
      "severity": "error",
      "locale": "fr",
      "file": "locales/fr.json",
      "key": "account.greeting",
      "pointer": "/account/greeting",
      "message": "Placeholder mismatch: missing {name}.",
      "line": null,
      "column": null,
      "fingerprint": "0123456789abcdef0123456789abcdef"
    }
  ]
}
```

(Fingerprint and counts are illustrative.) `issues` contains only active
findings. Consumers should rely on rule IDs, stable field names and fingerprint
semantics, and should tolerate additional fields in later compatible releases.
Key-based lookup examples with `jq`:

```console
# Fail a script when the report says the run failed
jq -e '.summary.passed == true' l10n-report.json

# List files/locales with error-severity findings
jq -r '.issues[] | select(.severity == "error") | "\(.file): \(.rule) \(.pointer)"' \
  l10n-report.json

# Show accepted-debt counters
jq '.summary | {ignored, baselined, baselineStale}' l10n-report.json
```

## Other CI systems

Any runner with Python 3.11+ works. Install the package from a pinned Git tag
or build a wheel once and install that wheel:

```console
python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"
locale-diff-check --config ci/locale-diff-check.toml --format json --output l10n-report.json
```

For GitLab CI, Jenkins, Azure Pipelines, Buildkite and similar systems use the
exit code as the gate and archive `l10n-report.json` or the text/Markdown
report as an artifact. A generic GitLab job:

```yaml
localization:
  image: python:3.13-slim
  script:
    - python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"
    - locale-diff-check --config ci/locale-diff-check.toml --format json --output l10n-report.json
  artifacts:
    when: always
    paths:
      - l10n-report.json
```

SARIF is also consumable by GitHub code scanning, Azure DevOps and other SARIF
viewers; consult the target system for its upload mechanism. The GitHub
`::error` format is specific to GitHub Actions runners.

## Local hooks

To catch mistakes before pushing, run the tool from a pre-commit hook. With
the `pre-commit` framework installed:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: locale-diff-check
        name: localization QA
        entry: locale-diff-check --config config/locale-diff-check.toml
        language: system
        pass_filenames: false
        files: '^(locales/|config/locale-diff-check\.toml$)'
        args: ["--fail-on", "warning"]
```

Adjust `files` if catalogs live under another directory. A hook is optional;
CI remains the authoritative gate because authors can skip local hooks.

## This repository's automation

The project's own `.github/workflows/ci.yml` runs on pushes to `main`, version
tags, pull requests and manual dispatch:

- **lint** on Ubuntu with Python 3.13: `ruff check .` and
  `ruff format --check .`;
- **test** on Python 3.11, 3.12, 3.13 and 3.14 on Ubuntu, plus Python 3.13 on
  Windows and macOS; each job runs the full `pytest` suite with branch
  coverage, reports coverage and uploads a coverage XML artifact;
- **package** builds the source distribution and wheel with `python -m build`,
  checks metadata with `twine check`, installs the wheel in a clean environment
  and runs `locale-diff-check --version` plus a JSON demo smoke check, then
  uploads the distribution artifacts.

`.github/workflows/codeql.yml` adds CodeQL static analysis for Python on
pushes, pull requests and a weekly schedule.
`.github/workflows/dependency-review.yml` reviews pull requests that change
dependencies and fails on moderate-or-higher known vulnerabilities.
`.github/dependabot.yml` keeps GitHub Actions and development Python
dependencies current. Issue forms, a pull request template and a security
advisory contact live under `.github/`.

## Release checklist for maintainers

1. Update `CHANGELOG.md` and version metadata in `pyproject.toml` and
   `src/locale_diff_check/__init__.py` together.
2. Run the complete local quality commands from README.
3. Commit, tag `vX.Y.Z`, push the tag, and create a GitHub Release from the
   changelog entry.
4. Verify the tag's CI run and the release assets. PyPI publishing, if enabled
   later, should use a trusted-publishing workflow with a protected `pypi`
   environment rather than a long-lived token in the repository.
