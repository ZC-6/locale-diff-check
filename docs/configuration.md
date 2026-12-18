# Configuration reference

`locale-diff-check` works without a configuration file for quick ad-hoc
checks. For repeatable project use, commit a TOML file named
`locale-diff-check.toml` or `.locale-diff-check.toml`.

## Discovery and path resolution

When `--config PATH` is present, exactly that file is loaded. A relative
`--config` path is resolved from the current working directory. Without
`--config`, the CLI searches the current directory and its parents for the
nearest `locale-diff-check.toml` (checked first) or
`.locale-diff-check.toml`. A file passed directly to `--config` may have any
name; the standard names matter only for discovery.

Paths **inside** the configuration file (`source`, `targets`, `exclude` and
`baseline`) are relative to the directory containing that file. Command-line
catalog arguments, `--config`, `--baseline` and `--output` are relative to the
current working directory. Leading `~` is expanded for path values. Display
paths in reports are relative to the config directory, or to the current
directory for ad-hoc runs, and always use `/` separators.

The nearest-file search does not stop at a Git boundary or read environment
variables; it starts at `cwd` and checks each parent up to the filesystem
root. Use `--config` to select a specific file explicitly.

## Minimal example

```toml
schema = 1
source = "locales/en.json"
targets = ["locales/*.json"]
```

Both `source` and `targets` are required in a configuration file. The
following larger example shows every supported key:

```toml
schema = 1
source = "locales/en.json"
targets = ["locales/*.json", "packages/*/i18n/messages.json"]
exclude = ["locales/_*.json", "locales/drafts/**"]
baseline = "l10n-baseline.json"
fail_on = "error"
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

## Top-level keys

Unknown top-level keys are rejected instead of silently ignored. The file
must be UTF-8 TOML; a UTF-8 BOM is accepted. TOML syntax errors, unreadable
files and validation failures are reported on stderr and exit with code **2**.

| Key | Type | Default | Meaning |
| --- | --- | --- | --- |
| `schema` | integer | `1` | Configuration schema version. Only integer `1` is supported; booleans and other integers are rejected. |
| `source` | non-empty string | required | Path to the source JSON catalog. It must exist as a regular file when the config is loaded. |
| `targets` | non-empty array of non-empty strings | required | File paths and/or glob patterns for target catalogs. At least one file must match after exclusions and removing the source. |
| `exclude` | array of non-empty strings | `[]` | Paths/globs removed from the files matched by `targets`. |
| `baseline` | non-empty string | none | Baseline JSON path used for filtering, or written by `--update-baseline`. The file must exist on a normal run; update mode may create it. |
| `fail_on` | string | `"error"` | Active-finding failure threshold: `error`, `warning` or `never`. |
| `key_pattern` | non-empty string | `^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$` | Regular expression used with `fullmatch` when `key-convention` is enabled. It must compile. |
| `rules` | table | defaults in [rules.md](rules.md) | Maps rule IDs to `error`, `warning` or `off`. Omitted rules retain their defaults. |
| `ignore` | array of tables (`[[ignore]]`) | `[]` | Scoped suppressions; see below. |

Wrong types, empty strings, empty `targets`, unknown rules, invalid severity
values, bad regular expressions, missing source files, unmatched targets and
unknown keys all raise a configuration error. The config is fully validated
when loaded, including its catalog selection, even if CLI arguments later
override some values.

### `targets`, `exclude` and globs

Patterns are expanded relative to the config directory using Python's
`glob.glob(..., recursive=True)` with the current platform's path rules.
Only regular files are included; directories are skipped. `*` matches within
a path segment, `?` matches one character, `[...]` is a character class and
`**` matches recursively when used as a path segment. Duplicate matches are
removed. `exclude` patterns are expanded the same way and subtracted.
Finally the resolved source path is removed from the target set. If no
targets remain, loading fails with an error telling you to check the patterns
and exclusions.

Targets are processed in a deterministic, case-insensitive sort of their
POSIX-style paths. The locale code for a catalog is its filename stem:
`pt-BR.json` → `pt-BR`, `messages.en.json` → `messages.en`. Use one file per
locale; two files with the same stem represent the same locale code in
reports.

### `[rules]`

```toml
[rules]
missing = "error"
extra = "off"
untranslated = "warning"
```

Every key must be a known rule ID. Every value must be the exact lowercase
string `error`, `warning` or `off`. Rules not listed keep their registry
default. Setting a rule to `off` suppresses its findings; it does not run a
different algorithm. Changing severity does not invalidate baseline entries.

### `[[ignore]]`

An ignore entry is a TOML array-of-tables item. Allowed fields are exactly:

| Field | Required | Matching |
| --- | --- | --- |
| `rule` | one of the four matchers is required | Exact rule ID; unknown rule IDs are rejected. |
| `locale` | one of the four matchers is required | Case-sensitive `fnmatchcase` pattern against the finding's locale code. |
| `key` | one of the four matchers is required | Case-sensitive `fnmatchcase` pattern against the dotted key (may be empty for catalog-level findings). |
| `file` | one of the four matchers is required | Case-sensitive `fnmatchcase` pattern against the report-relative POSIX file path. |
| `reason` | optional | Free-text explanation, default `""`; not used for matching. |

At least one of `rule`, `locale`, `key` or `file` must be present. Each
specified field must match the finding; fields combine with logical AND.
`fnmatchcase` supports `*`, `?` and `[seq]` patterns; there is no regex
syntax. For example:

```toml
[[ignore]]
rule = "untranslated"
locale = "ja*"
key = "brand.*"
reason = "Unchanged product and brand names in Japanese catalogs."

[[ignore]]
rule = "extra"
file = "locales/legacy/*.json"
reason = "Legacy locale bundles are scheduled for removal."
```

Empty or whitespace-only matcher strings are rejected. Unknown fields inside
an ignore table are rejected. Ignore matching happens after all checks run and
before baseline filtering. Ignored findings are counted in the report summary
and never become active or baselined. The `reason` field is for reviewers and
is not printed inline with suppressed findings.

### `baseline`

The configured baseline path is anchored at the config directory. On a normal
run the file must exist and be valid; otherwise the CLI reports a baseline
error and exits **2**. `--update-baseline` does not require an existing file
and overwrites the target path. See [Baselines](#baselines).

### `key_pattern`

The regular expression is compiled with Python's `re` module and applied with
`fullmatch` to each flattened source key. It is validated even when
`key-convention` is off. The default accepts lowercase dotted snake_case
segments (`a`, `nav.home`, `account.unread_messages`). Single-quoted TOML
strings are literal, which is convenient for backslashes in regexes. Example
for camelCase: `key_pattern = '^[a-z][A-Za-z0-9]*(\.[a-z][A-Za-z0-9]*)*$'`.

## Ad-hoc mode and CLI precedence

Without a config, defaults are: all registry default severities, no ignores,
no baseline, `fail_on = "error"`, default `key_pattern`, and the current
directory as the report base. The defaults for `untranslated` and
`key-convention` are `off`.

The CLI first loads an explicit `--config` or discovers the nearest config.
Catalog arguments then act as follows:

1. **CLI source plus CLI targets.** If `--source` is supplied, all
   positional catalog arguments and all `--target` values are targets.
   Otherwise, when positionals exist, the first positional is the source and
   the remaining positionals plus `--target` values are targets. When both a
   CLI source and CLI targets exist, they replace the config's `source` and
   `targets` entirely. Source and targets are resolved from the current
   directory; target arguments may be paths or globs, the source is removed
   from the target matches, and at least one target must match.
2. **CLI source only.** A single source argument (or `--source` with no
   targets) reuses the configured targets, removing the chosen source itself;
   without configured targets it gives the ad-hoc usage error. The positional
   source is resolved from the current directory; configured targets remain
   relative to the config directory.
3. **CLI targets only.** `--target` without any positional or `--source`
   requires a loaded config's source. It replaces the configured targets with
   the listed target paths/globs resolved from the current directory. Without
   a config it fails with `No source catalog`.
4. **No CLI catalogs.** Configured source/targets are used. With no config
   there is no source/targets and the command reports a usage error.

Further overrides, applied after catalog selection:

| CLI option | Effect |
| --- | --- |
| `--rule RULE=SEVERITY` | Repeatable; each occurrence replaces that rule's configured severity. Format, rule ID and severity are validated. |
| `--fail-on LEVEL` | Replaces `fail_on`. |
| `--key-pattern REGEX` | Replaces `key_pattern` and is compiled immediately. |
| `--baseline PATH` | Replaces the configured baseline path; relative to the current directory. |
| `--update-baseline` | Requires a baseline path from `--baseline` or config. |
| `--format FMT` | Selects `text` (default), `json`, `markdown`, `sarif` or `github`. Not configurable in TOML. |
| `--output PATH` | Report destination; `-` or omitted means stdout. Parent directories are created, UTF-8 + LF is used. A write failure exits 2. |
| `--config PATH` | Selects the config file; explicit `--config` never discovers a different file. |

`--config` pointing at a missing file, a TOML parse error, invalid values,
an existing-but-malformed baseline and any configuration problem exit **2**.
An unusable **source catalog** — unreadable, invalid JSON or a root that is
not a JSON object — is fatal after configuration succeeds: the CLI prints an
error to stderr and exits **1** without producing a report. Recoverable
structural findings inside a source object (such as nested empty containers
or duplicate keys) are ordinary diagnostics. Problems in individual targets
are ordinary `parse-error`/`invalid-value` findings when those rules are
enabled.

## Baselines

Baselines allow a project to accept its current findings while failing on new
ones. `--update-baseline` performs the full analysis, removes ignored findings,
then writes all remaining findings to the baseline (creating parent
directories), suppresses them from the active list and passes the run. It
**replaces** the baseline; it does not merge with old entries. The resulting
report has no active findings and shows them as baselined. A confirmation is
written to stderr:

```text
locale-diff-check: updated baseline /path/to/l10n-baseline.json with 12 issue(s).
```

Normal runs load the baseline and classify findings by fingerprint. Findings
whose fingerprint is absent remain active; matching findings are counted as
baselined. Entries that match no current finding are counted as stale.
Stale entries are reported in text, Markdown and JSON output, and do not fail
the run by themselves. Refresh with `--update-baseline` after intentionally
resolving, restructuring or rewording something.

### File format

```json
{
  "schemaVersion": 1,
  "tool": "locale-diff-check",
  "issues": [
    {
      "fingerprint": "5f0d02daab9df6f1aa7e3b231405754e",
      "rule": "untranslated",
      "severity": "warning",
      "locale": "de",
      "file": "locales/de.json",
      "key": "status.offline",
      "pointer": "/status/offline",
      "message": "Translation is identical to the source value."
    }
  ]
}
```

Issues are sorted by report file, locale, pointer, rule and message, and are
deduplicated by fingerprint. The file is UTF-8 JSON with a trailing newline
and non-ASCII characters preserved. On load, `schemaVersion` must be integer
`1` (booleans rejected), `issues` must be an array of objects, and each item
must contain a non-empty string `fingerprint`. Extra fields are allowed for
forward-compatible tooling and human context; only fingerprints drive
suppression. A missing, unreadable, malformed or wrong-version baseline is a
configuration error (exit 2).

### Fingerprint inputs

The fingerprint is the first 32 hexadecimal characters of SHA-256 over these
fields joined by U+001F, encoded as UTF-8:

```text
locale-diff-check/baseline/v1
rule
locale
file
pointer
message
line (or 0 when absent)
column (or 0 when absent)
```

It intentionally excludes severity, dotted key, configured ignore entries,
failure threshold and counters. Consequences:

- changing a rule's severity preserves its baseline entry;
- adding/removing an ignore entry is evaluated before baselining and does not
  alter fingerprints;
- a changed diagnostic message or parse position produces a new fingerprint
  and re-surfaces the finding;
- the `file` is the report-relative path, so moving a catalog or changing the
  config/report base can invalidate entries.

Run `--update-baseline` and review the baseline diff as part of the change
that caused it. Do not edit fingerprints by hand to hide unexpected findings.

## Examples

Test a work-in-progress locale only, with a stricter failure threshold:

```console
locale-diff-check --config configs/i18n.toml \
  --source locales/en.json --target locales/fr.json \
  --fail-on warning --rule untranslated=warning
```

Emit GitHub annotations directly instead of SARIF for a lightweight CI job:

```console
locale-diff-check --format github --config configs/i18n.toml
```

Record accepted debt after adding new features, while keeping ignored brand
names out of the baseline:

```console
locale-diff-check --config configs/i18n.toml --update-baseline
```

Test a single rule in isolation using `off` overrides:

```console
locale-diff-check --rule missing=error --rule extra=off \
  --rule empty=off --rule placeholder=off --rule icu=off --rule html=off \
  --rule whitespace=off --rule parse-error=off --rule duplicate-key=off \
  --rule invalid-value=off --rule key-convention=off --rule untranslated=off \
  locales/en.json locales/fr.json
```

## Troubleshooting

- **`No target catalogs matched ...`** — check the path is relative to the
  config directory (or current directory for CLI catalogs), and that source
  and exclude patterns did not remove every target. Quote globs in your shell
  so the tool, not the shell, expands them consistently.
- **`No source catalog`** — `--target` alone needs a config with `source`, or
  supply a positional source / `--source`.
- **`Baseline file not found`** — create it with `--update-baseline`, or fix
  the config/`--baseline` path.
- **`Source catalog not found` / cannot analyze source** — path resolution
  differs between config and CLI as described above; source problems are
  fatal and exit 1.
- **A warning does not fail but you expect failure** — the default threshold
  is `error`; use `--fail-on warning` or change its severity to `error`.
- **Need to silence one intentional sentence** — prefer a narrowly scoped
  `[[ignore]]` with a `reason`, not disabling the whole rule.
