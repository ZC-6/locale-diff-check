# Architecture and design

`locale-diff-check` is a small, layered command-line program. Catalog loading
turns JSON into addressable string leaves, independent content checks inspect
those leaves, the analyzer applies policy (severity, ignores, baselines) and
reporters serialize one immutable-in-practice result. The runtime uses only
the Python standard library.

## Goals

- **Correct parity first.** Missing translations and broken interpolation
  should fail loudly, deterministically and with a precise location.
- **Useful beyond key counting.** Placeholder types, ICU arguments, HTML tags,
  edge whitespace and possible untranslated copy catch common localization
  regressions.
- **Adoptable in existing repositories.** Strict configuration, scoped
  ignores and baselines make incremental adoption practical.
- **CI-native, local and private.** Exit codes, deterministic reports, SARIF,
  GitHub annotations, Markdown and JSON; no network or telemetry.
- **Small dependency surface.** Python 3.11+ and its standard library only at
  runtime. This reduces installation friction and supply-chain exposure.

Non-goals and parser limits are listed in [rules.md](rules.md#limits).

## Processing pipeline

```mermaid
flowchart TD
    A[CLI arguments] --> B[config.py: discover / load TOML / defaults]
    B --> C[CLI catalog + option overrides → Settings]
    C --> D{catalog.py: load source}
    D -- CatalogLoadError --> X[AnalysisError → exit 1]
    D --> E[source entries and structural findings]
    E --> F[optional key-convention and source ICU checks]
    F --> G[for each target: load, flatten, report structural findings]
    G --> H[per-key parity and content checks]
    H --> I[ignore matching]
    I --> J{update_baseline?}
    J -- yes --> K[write_baseline → no active findings]
    J -- no --> L[apply_baseline: active / baselined / stale]
    K --> M[AnalysisResult]
    L --> M
    M --> N[reporters: text / json / markdown / sarif / github]
    M --> O[exit status from passed + fail_on]
```

### 1. Configuration and CLI

`cli.py` builds an `argparse` parser, loads an explicit `--config` or asks
`config.py` to find the nearest standard-named file, then applies CLI catalog
and option overrides to produce a frozen `Settings` value. Paths in the config
are anchored at the config file; CLI paths at the working directory. See
[configuration.md](configuration.md) for the complete precedence rules.

Validation errors (`ConfigError`) are usage errors and exit **2**. Baseline
read errors are converted to the same path. If `--update-baseline` cannot
write its file, `BaselineError` is raised by analysis and converted in the CLI
to the same usage-error path. Unexpected programming errors are not swallowed.

### 2. Catalog loading and flattening

`catalog.py` reads bytes and decodes UTF-8 (accepting an optional BOM), then
parses strict JSON. Two custom hooks matter:

- `object_pairs_hook` preserves ordered key/value pairs so duplicate members
  can be detected before the usual dict collapse; the last value wins for
  further checks.
- `parse_constant` rejects non-standard `NaN`/`Infinity` values.

Nested objects and non-empty arrays are flattened into leaves. Leaf identity
is a **JSON Pointer** (RFC 6901 escaping of `~` and `/`) and display identity
is a dotted key assembled from path segments. JSON arrays use decimal indices
as segments. Leaves are strings only; empty containers and other JSON types
become structural findings. A root that is not an object, invalid JSON,
non-UTF-8 bytes and unreadable files raise `CatalogLoadError` carrying the
rule, message and optional line/column.

The source is loaded first. Failure there is fatal (`AnalysisError`, exit 1,
no report). A target failure is converted into a target-scoped diagnostic and
the other targets still run. A nested invalid leaf may generate
`invalid-value`; a non-object target root is reported once and skipped by
parity checks to avoid a missing-key cascade. Source invalid pointers also
block `extra` noise beneath them.

### 3. Content checks

The pure check modules have no file-system, configuration or printing
responsibilities:

- `placeholders.py` extracts three token families (single brace, double brace,
  printf) after masking overlaps, then compares keys. Printf tokens encode
  conversion and argument position so type changes and positional reorder are
  visible.
- `icu.py` first checks whether a string contains typed ICU syntax. Its
  recursive-descent parser records arguments and the first syntax problem.
  Arguments compare as unordered sets of `name (kind)` labels. It never tries
  to render a message. When either side of a pair attempts ICU, the analyzer
  disables single-brace extraction in the placeholder checker and lets ICU
  collect plain arguments too.
- `markup.py` uses `html.parser.HTMLParser` to turn start/end tags into
  canonical tokens and compares `Counter` multisets.
- `analyzer.py` itself owns the remaining checks because they are tiny:
  `empty`, edge `whitespace`, exact `untranslated`, and optional
  `key-convention` over flattened source keys.

Every check emits through the analyzer's `add(...)` helper. It looks up the
configured severity first and drops the finding entirely when the rule is
`off`; otherwise it appends a `Diagnostic(issue, severity)`. Content checks
never choose their own severity, so baseline fingerprints stay stable across
severity changes. A non-empty target can accumulate diagnostics from several
rules; only `empty` short-circuits the remaining content checks for that
value.

### 4. Suppression and baselines

After all raw diagnostics are collected, each `[[ignore]]` rule is tested
against every diagnostic. A diagnostic matched by any ignore is counted and
removed. The remaining list either:

- is written in full by `write_baseline` when `--update-baseline` is active
  (active list becomes empty, written count is reported as baselined, nothing
  is stale); or
- is matched against the loaded `Baseline.fingerprints`. Matches are counted
  as baselined; unmatched findings stay active; baseline fingerprints that
  matched nothing are counted as stale.

Fingerprints are truncated SHA-256 values over rule identity, locale, report
path, pointer, message and optional parse position in a versioned namespace.
See [configuration.md#baselines](configuration.md#baselines) for the exact
inputs and rationale. Baseline stale entries are advisory and never fail a
run.

### 5. Result and reporters

`AnalysisResult` holds report metadata, target statistics, active diagnostics,
ignore/baseline counts, threshold and resolved rule levels. Convenience
properties compute error/warning counts and `passed`. Passing means:

| `fail_on` | `passed` is true when |
| --- | --- |
| `error` | there are no active errors |
| `warning` | there are no active errors or warnings |
| `never` | always (for a completed analysis) |

Reporters are registered in `reporters/__init__.py` and share the signature
`render(result: AnalysisResult) -> str`:

- **text** — grouped by report file in raw diagnostic order, aligned severity
  and rule columns, summary and PASS/FAIL sentence.
- **json_report** — `schemaVersion: 1`, `tool`, `summary`, `targets`, and
  active `issues` with fingerprints. Fields are stable API; consumers should
  ignore unknown fields added in a future schema-compatible release.
- **markdown** — catalog table (source + targets with per-target error and
  warning counts), issues table with escaped cell content and a result
  banner.
- **sarif** — SARIF 2.1.0 `runs[0]` with the full rule registry (including
  configured default levels), help links back to `docs/rules.md#<id>`, and one
  result per active finding. Regions fall back to line 1, column 1 for
  findings without parse coordinates.
- **github** — workflow command lines (`::error`/`::warning`) with escaped
  data/property characters; returns an empty string when there are no active
  findings.

`--output` renders to a string before writing, so rendering errors are not
half-written; output uses UTF-8 with LF newlines. CLI exit status is 0/1 from
`result.passed`, except that output-writing failures return 2.

## Data model

| Type | Module | Role |
| --- | --- | --- |
| `Rule` | `rules.py` | Immutable rule registry entry: ID, default severity, summary. `RULES` order is the CLI/SARIF rule order. |
| `Issue` | `models.py` | Immutable finding before severity policy: rule, locale, file, pointer, key, message, line, column. Provides `fingerprint()`. |
| `Diagnostic` | `models.py` | Pairs an `Issue` with its active severity. |
| `IgnoreRule` | `models.py` | Optional rule/locale/key/file matchers plus reason; `matches(issue)`. |
| `Settings` | `models.py` | Resolved source/targets, rule map, ignores, baseline, key pattern, threshold, config path and path bases. |
| `KeyEntry` | `catalog.py` | Flattened leaf: dotted key, JSON Pointer, raw string value. |
| `Catalog` | `catalog.py` | Locale, path/report file, ordered `entries` keyed by pointer and structural `issues`. |
| `Baseline` | `baseline.py` | Frozenset of known fingerprints. |
| `TargetInfo` | `models.py` | Per-target locale, report path and leaf count for summaries. |
| `AnalysisResult` | `models.py` | Everything reporters need after suppression; mutable lists because it is assembled once and then only read. |

Most model types are frozen dataclasses with slots. `Settings.rules` is a
plain dict copied on updates so CLI overrides never mutate defaults.

## Determinism and ordering

- Config and CLI target sets are resolved and sorted by lower-cased POSIX
  path before analysis; source key order follows JSON insertion order and
  target order follows that same sorted order.
- Raw finding order is stable: source structural, source key-convention,
  source ICU, then each target's structural findings, per-source-key content
  findings and extra-key findings.
- Baseline entries are deduplicated and sorted by file, locale, pointer, rule
  and message. JSON/SARIF output uses `indent=2` and a trailing newline;
  non-ASCII text is not escaped.
- Report paths are normalized to `/`, including on Windows. They are relative
  to the config directory (or ad-hoc current directory) where possible.
- Locale codes come from file stems, not locale databases or environment
  settings, so results do not depend on the host UI language.

## Failure model

| Situation | Behaviour |
| --- | --- |
| Bad arguments, config, CLI rule override, unmatched catalogs, missing/malformed baseline, baseline write failure, output write failure | Error on stderr; exit 2; no traceback for expected user errors. |
| Source catalog unreadable/invalid JSON/non-object root | `AnalysisError`; exit 1; no report. |
| Target invalid JSON/non-object root | One target-scoped `parse-error`/`invalid-value` diagnostic (if enabled); other targets proceed. |
| Target unreadable file | Same as target invalid catalog: `parse-error` diagnostic. |
| Findings reach threshold | Full report is still written/printed, then exit 1. |
| Findings below threshold or `fail_on = "never"` | Full report, PASS wording, exit 0. |
| Update baseline succeeds | Baseline written, report shows all remaining findings as baselined, exit 0. |

Rules set to `off` can suppress target parse diagnostics too, because every
rule emits through the same severity-aware helper. The source is always
loaded before rules apply; an unusable source cannot be hidden with rule
overrides.

## Extending the code

To add a **reporter**, implement `render(result: AnalysisResult) -> str` in a
new module under `reporters/`, register it in `FORMATTERS`, then document it
in README/docs and add focused rendering tests. Keep rendering pure: no file
writes or analysis in reporters.

To add a **rule**, register it in `rules.py`, emit it through the analyzer's
`add` helper (or catalog loading for structural problems), and update
`docs/rules.md`, README and tests. The heading for a rule in
`docs/rules.md` must be exactly its lowercase ID because SARIF help URIs point
to `#<id>`.

To add a **content check**, keep parsing/comparison in a pure module with
small typed dataclasses, test it independently, then integrate it in
`analyzer.py` with an explicit interaction decision (for example ICU owning
single-brace arguments to avoid duplicate diagnostics).

Structural changes to JSON output or baseline schema need a schema version
decision and migration notes; changing fingerprint inputs silently invalidates
users' baselines.

## Security and resource notes

The tool reads only the source/target catalogs and baseline explicitly
selected by configuration or CLI, discovers config files upward from the
working directory, and writes only `--output` and an explicitly selected
baseline. It does not execute catalog content, evaluate templates, run a
server, make network requests or collect telemetry. HTML is tokenized by the
standard library without rendering; ICU/catalog text is parsed as data only.
Configuration is TOML via `tomllib`, not executable Python.

Catalogs are assumed to be ordinary localization inputs, not adversarial
denial-of-service payloads. Extremely large files or pathologically deep JSON
or ICU nesting can consume substantial time, memory or recursion depth; use
normal CI resource limits for untrusted input. Report a concrete
vulnerability privately as described in [SECURITY.md](../SECURITY.md).

## Testing strategy

Pure modules are tested directly (`test_catalog`, `test_placeholders`,
`test_icu`, `test_markup`, `test_baseline`, `test_reporters`), while
integration tests drive the real CLI in temporary directories (`test_cli`)
and the analyzer across representative catalogs (`test_analyzer`). Config
discovery, strict validation and overrides are covered in `test_config`;
`tests/support.py` writes disposable JSON fixtures. Tests avoid the network
and third-party services. `coverage.py` runs with branch measurement; the
release checklist records the test count and measured coverage in README.
