# locale-diff-check

**Offline localization QA for JSON catalogs — key parity, placeholders, ICU
MessageFormat, HTML markup and CI-ready reports with zero runtime dependencies.**

[![CI](https://github.com/ZC-6/locale-diff-check/actions/workflows/ci.yml/badge.svg)](https://github.com/ZC-6/locale-diff-check/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Tests: 234 passed](https://img.shields.io/badge/tests-234%20passed-brightgreen.svg)](#quality)
[![Coverage: 98%](https://img.shields.io/badge/coverage-98%25-brightgreen.svg)](#quality)

`locale-diff-check` compares every target localization catalog with a source
catalog and reports the mistakes that are easy to miss in review: a dropped
`{name}`, a broken ICU plural, an untranslated string, mismatched HTML tags,
an empty translation or a key that only exists in one language.

It runs entirely on your machine as a single Python package, never uploads
your strings and has **no runtime dependencies** beyond Python 3.11 or newer.

> English | [简体中文](README.zh-CN.md)

## Why this project exists

The original `locale-diff-check` was a small script that checked missing keys
and placeholders. Version 1.0 keeps that simple command-line experience and
turns it into a practical localization quality gate:

- **Catches release blockers early** — missing/extra keys, empty values,
  invalid JSON, duplicate keys, non-string leaves and bad catalog roots.
- **Understands the content** — single, double-brace and printf placeholders;
  typed ICU arguments and plural/select branches; HTML tags and attribute names;
  significant leading/trailing whitespace; untranslated copy.
- **Fits an existing codebase** — strict TOML config with upward discovery,
  globs, exclusions, per-rule severities and scoped ignores with reasons.
- **Supports incremental adoption** — fingerprint baselines let a codebase fail
  on *new* issues while existing debt is recorded and tracked.
- **Works where you already build** — GitHub Actions annotations, SARIF 2.1.0,
  Markdown job summaries, JSON for custom dashboards and clear exit codes.
- **Is safe to run anywhere** — pure Python standard library, deterministic
  output, no network calls and no telemetry.

## Installation

Requirements: Python **3.11 or newer**. There are no platform-specific or
third-party runtime dependencies.

```console
# Install from the cloned repository
git clone https://github.com/ZC-6/locale-diff-check.git
cd locale-diff-check
python -m pip install .
locale-diff-check --version

# Or install directly from GitHub
python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"
```

For an editable development install with test and lint tools:

```console
python -m pip install -e ".[dev]"
```

After installation both `locale-diff-check` and `python -m locale_diff_check`
invoke the same CLI. The package is not yet published on PyPI.

## 60-second tour

The repository ships with *Harbor Notes*, a small application localized into
four languages. Run the demo from the repository root:

```console
$ locale-diff-check --config examples/demo/locale-diff-check.toml
locale-diff-check 1.0.0 - localization QA for JSON catalogs

SOURCE  locales/en.json (en): 12 keys
TARGET  locales/de.json (de)
TARGET  locales/fr.json (fr)
TARGET  locales/ja.json (ja)
TARGET  locales/pt-BR.json (pt-BR)

locales/de.json (de)
  WARNING untranslated    /status/offline  Translation is identical to the source value.

Summary: 0 errors, 1 warning, 5 ignored, 0 baselined.
PASS: active issues do not reach the 'error' failure threshold.
```

The demo's `de` catalog still has an English sentence at `status.offline`, so
the opt-in `untranslated` rule reports it as a warning. The product name
`app.name` is deliberately identical in four locales and the missing
Portuguese `nav.help` translation is tracked in an issue; those five findings
are suppressed by scoped, documented `[[ignore]]` entries. Because
`fail_on = "error"`, warnings do not fail the run. Try `--fail-on warning` to
make this demo exit with status 1.

## Common workflows

```console
# Ad-hoc comparison; later arguments may be globs
locale-diff-check locales/en.json locales/fr.json locales/de.json
locale-diff-check locales/en.json "locales/*.json"

# Explicit source and repeatable target options
locale-diff-check --source locales/en.json --target locales/fr.json --target locales/de.json

# Use a config file from anywhere; --config is resolved from the current directory
locale-diff-check --config examples/demo/locale-diff-check.toml

# Change rule severity or the point at which the process fails
locale-diff-check --rule icu=warning --rule untranslated=warning --fail-on warning

# Choose a report format and write it to a file for CI reuse
locale-diff-check --format markdown --output reports/l10n.md
locale-diff-check --format sarif --output l10n.sarif
locale-diff-check --format github --config examples/demo/locale-diff-check.toml

# Accept existing findings, then fail only on new ones
locale-diff-check --baseline locale-baseline.json --update-baseline
locale-diff-check --baseline locale-baseline.json

# Print every rule and its default severity
locale-diff-check --list-rules
```

Run `locale-diff-check --help` for all options and examples.

### How catalogs are selected

1. With `--config PATH`, that TOML file is loaded. Otherwise the nearest
   `locale-diff-check.toml` or `.locale-diff-check.toml` at or above the
   current directory is used. If none exists, an ad-hoc configuration is
   created.
2. With `--source`, positionals and `--target` values are targets. Otherwise
   the first positional is the source and remaining positionals are targets
   or glob patterns. Explicit CLI catalogs replace the configured catalog
   selection; `--source` alone reuses configured targets and excludes the
   source itself from them.
3. `--rule`, `--fail-on`, `--key-pattern` and `--baseline` override the
   corresponding configuration values. `--output`, `--format` and
   `--update-baseline` are CLI-only.
4. A locale code is a file stem: `locales/pt-BR.json` is locale `pt-BR`, and
   `en.json` is locale `en`. Use one file per locale. Paths in reports are
   relative to the config directory (or current directory in ad-hoc mode),
   normalized to forward slashes.

### Exit codes

| Code | Meaning |
| ---: | --- |
| `0` | No active finding reached `fail_on`, or `--update-baseline` recorded findings successfully. `--list-rules` and `--version` also exit 0. |
| `1` | Active findings reached the failure threshold, or the source could not be read or parsed. |
| `2` | Invalid CLI usage, invalid configuration/baseline, missing matched catalogs or an output write failure. |

`--fail-on` accepts `error` (default), `warning` or `never`. It thresholds
*active* findings only: `warning` fails on errors or warnings, and `never`
keeps findings visible while always passing. Fatal source/IO errors and usage
errors still return non-zero. Baseline-recorded findings are not active.

## Rules

All rules are enabled by default unless their default is `off`. Set any rule
to `error`, `warning` or `off` in `[rules]` or with `--rule ID=SEVERITY`.

| Rule | Default | What it catches |
| --- | --- | --- |
| `missing` | `error` | A source key is absent from a target catalog. |
| `extra` | `warning` | A target key is not present in the source catalog. |
| `empty` | `error` | A target value is empty or whitespace-only. |
| `placeholder` | `error` | Single-brace, double-brace or printf placeholders differ from the source. |
| `icu` | `error` | Typed ICU MessageFormat is invalid or its argument names/types differ. |
| `html` | `warning` | HTML tags or attribute names differ from the source string. |
| `whitespace` | `warning` | Leading or trailing whitespace differs from the source string. |
| `untranslated` | `off` | A target value is byte-for-byte identical to the source value. |
| `key-convention` | `off` | A flattened source key does not match `key_pattern`. |
| `parse-error` | `error` | A catalog cannot be read/decoded or is not valid strict JSON. |
| `duplicate-key` | `error` | The same key appears more than once in one JSON object. |
| `invalid-value` | `error` | A catalog root is not an object, or a leaf is not a translation string (including empty containers and `null`/numbers/booleans). |

Severity controls reporting and failure, not whether a check runs internally.
`off` suppresses that diagnostic. See **[docs/rules.md](docs/rules.md)** for
exact triggers, examples, edge cases and intentional limits.

## Configuration

Create `locale-diff-check.toml` at the root of your localization files. Unknown
keys are rejected to catch typos early; `schema = 1` is the only supported
schema.

```toml
schema = 1

# Paths and globs are relative to this config file.
source = "locales/en.json"
targets = ["locales/*.json"]
exclude = ["locales/_*.json"]
baseline = "l10n-baseline.json"

# "error" (default), "warning" or "never"
fail_on = "error"

# Used when key-convention is enabled. Single-quoted TOML strings are literal.
key_pattern = '^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$'

[rules]
untranslated = "warning"
key-convention = "warning"
html = "error"
whitespace = "off"

[[ignore]]
rule = "untranslated"
key = "app.name"
reason = "Product name stays unchanged in every locale."

[[ignore]]
rule = "missing"
locale = "pt-BR"
key = "nav.help"
reason = "Help center is not localized yet (tracked in I18N-142)."
```

`targets` and `exclude` are recursive glob patterns expanded on the host
filesystem; the source is removed from targets automatically. Run from a
subdirectory and the nearest config is still found. All configured paths are
anchored at the config's directory, while `--config` itself, CLI catalogs and
`--output` are resolved from the current working directory.

For each `[[ignore]]` entry at least one of `rule`, `locale`, `key` or `file`
is required. `rule` is an exact rule ID, while `locale`, `key` and `file` are
case-sensitive `fnmatch` patterns (`*`, `?`, `[seq]`). Specified fields must
all match. `reason` is optional free text, and ignored findings are counted in
reports so suppressions stay visible.

The complete reference — validation rules, precedence, baseline format and
examples — is in **[docs/configuration.md](docs/configuration.md)**.

## Baselines

Brownfield projects can adopt the checker without fixing every historical
finding first:

```console
locale-diff-check --config locale-diff-check.toml \
  --baseline l10n-baseline.json --update-baseline
git add l10n-baseline.json
locale-diff-check --config locale-diff-check.toml
```

With `baseline = "l10n-baseline.json"` in the config, the normal run suppresses
matching fingerprints and reports how many findings are baselined and how many
entries are stale. Update mode records the remaining non-ignored findings,
writes the file deterministically and passes the run; commit the baseline so
CI catches regressions. Fingerprints include rule, locale, report path,
pointer, message and parse position, but **not** severity, so reclassifying a
rule does not invalidate the baseline. A changed message is a new fingerprint.
See [docs/configuration.md#baselines](docs/configuration.md#baselines).

## Reports and CI

All reporters consume the same `AnalysisResult`; only active (non-ignored,
non-baselined) findings appear in issues/results. Totals for ignored and
baselined findings remain in the summary.

| `--format` | Output |
| --- | --- |
| `text` (default) | Human-readable header, grouped findings and PASS/FAIL line. |
| `json` | Schema-versioned machine-readable report with summary, targets, issues and fingerprints. |
| `markdown` | Job-summary tables with catalog counts and escaped cell content. |
| `sarif` | SARIF 2.1.0 with rule metadata, levels, rule indexes and physical locations. |
| `github` | Native `::error` / `::warning` workflow annotations with file, line, column and title. |

`--output PATH` writes with UTF-8 and LF newlines (creating parent
directories); `--output -` means stdout. Failures to write the report exit 2.

A minimal GitHub Actions job:

```yaml
- uses: actions/checkout@v7
- uses: actions/setup-python@v7
  with:
    python-version: "3.13"
- run: python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"
- run: locale-diff-check --format sarif --output l10n.sarif
- uses: github/codeql-action/upload-sarif@v4
  if: always()
  with:
    sarif_file: l10n.sarif
```

Alternatively use `--format github` for inline pull-request annotations without
code-scanning permissions, or append `--format markdown --output -` to
`$GITHUB_STEP_SUMMARY`. A fuller example with both is in
**[docs/ci.md](docs/ci.md)**.

## Project architecture

```text
                 JSON catalogs                  locale-diff-check.toml / CLI
                      │                                      │
                      ▼                                      ▼
              catalog.py (parse, flatten)            config.py (discover, validate)
                      │                                      │
                      └──────────────┬───────────────────────┘
                                     ▼
                               analyzer.py
          ┌──────────────┬───────────┼────────────┬────────────┐
          ▼              ▼           ▼            ▼            ▼
    placeholders.py     icu.py    markup.py   rules/models   [[ignore]]
          └──────────────┴───────────┴────────────┴────────────┘
                                     ▼
                       baseline.py (filter / update)
                                     ▼
                         AnalysisResult → reporters
                       text · json · markdown · sarif · github
```

```text
src/locale_diff_check/
├── __init__.py            version and project URL
├── __main__.py            python -m locale_diff_check
├── analyzer.py            orchestration, parity checks and outcome aggregation
├── baseline.py            deterministic baseline read/write and stale detection
├── catalog.py             strict JSON loading, RFC 6901 flattening, structural findings
├── cli.py                 argument parsing, settings precedence, exit codes, output
├── config.py              TOML discovery/validation, globs, ignores
├── icu.py                 ICU MessageFormat subset parser and argument comparison
├── markup.py              HTML token extraction and multiset comparison
├── models.py              immutable issues/settings/results and fingerprints
├── placeholders.py        single/double-brace and printf placeholder extraction
├── rules.py               rule registry, defaults and summaries
├── py.typed               inline typing marker (PEP 561)
└── reporters/             text, json_report, markdown, sarif, github
```

Design decisions, processing order and extension points are described in
**[docs/architecture.md](docs/architecture.md)**. The implementation is split
into small standard-library-only modules so rule logic, configuration and
presentation can be tested independently.

## Quality

- **234 tests** cover parsers, all rules, configuration validation and
  precedence, CLI behavior and exit codes, baselines, ignore matching, all five
  reporters and the demo. The suite runs with `pytest` and needs no network or
  external services.
- **98% branch-aware coverage** measured locally on Python 3.13 with
  `coverage.py` over `src/locale_diff_check`.
- **Ruff clean:** `ruff check .` and `ruff format --check .` pass.
- **CI matrix:** `.github/workflows/ci.yml` tests Python 3.11–3.14 on Linux,
  plus Windows and macOS; it also builds and validates the distribution.
  CodeQL, dependency review/updates and contribution templates live under
  `.github/`.
- The demo configures real-world situations — a product name that stays
  untranslated, an accepted missing translation, an active warning, printf
  arguments, ICU plural syntax and inline HTML.

```console
# From an editable install
pytest -q
coverage run --source=src/locale_diff_check -m pytest -q
coverage report -m
ruff check .
ruff format --check .
```

## Design limits and non-goals

`locale-diff-check` is a fast, deterministic static checker, not a translation
management system or a full ICU runtime:

- Catalogs must be JSON objects with string leaves; nested objects and arrays
  are flattened using RFC 6901 JSON Pointer for identity and dotted keys for
  display. YAML, PO, ARB, Fluent and other translation formats are not parsed
  in 1.0. Empty objects/arrays, numbers, booleans and `null` are reported as
  `invalid-value`, not treated as text.
- Placeholder comparison is token/type aware and set-based for named tokens;
  it checks presence and argument types, not arbitrary template evaluation.
  See [docs/rules.md#placeholder](docs/rules.md#placeholder) for the accepted
  syntax.
- The ICU parser covers common localization constructs and reports the first
  syntax problem. It deliberately does not restrict plural categories to CLDR
  keywords, type-check number/date skeletons or compare the exact style of a
  typed argument. See [docs/rules.md#icu](docs/rules.md#icu) and
  [docs/rules.md#limits](docs/rules.md#limits).
- HTML markup parity compares tag and attribute *names* as a multiset; it does
  not validate nesting, build a DOM, compare attribute values or check text
  content. Entities and tags such as `<br>`/`<br/>` are normalized for parity.
- `untranslated` is exact equality only. It is a heuristic that is off by
  default and works best with scoped ignores for brand names.

## Contributing

Contributions, bug reports, rule proposals and documentation improvements are
welcome. Read **[CONTRIBUTING.md](CONTRIBUTING.md)** for development setup,
coding standards and the pull-request checklist, and
**[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)** for community expectations.

For security issues, use private reporting as described in
**[SECURITY.md](SECURITY.md)**. Usage questions and reproducible bugs can be
filed with the GitHub issue templates; please include the tool version, a
minimal synthetic catalog and the command you ran.

## License

Released under the **[MIT License](LICENSE)**.
