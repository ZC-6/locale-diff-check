# Changelog

All notable changes to this project are documented in this file.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Nothing yet.

## [1.0.0] - 2026-12-18

The first stable release turns the original locale parity check into a
self-contained localization QA toolkit for JSON catalogs.

### Added

- Recursive JSON catalog flattening with RFC 6901 pointers, strict object/array
  handling, duplicate-key detection, UTF-8 BOM support and rejection of
  non-standard JSON constants.
- Twelve configurable rules: key parity (`missing`, `extra`), `empty`,
  `placeholder`, `icu`, `html`, `whitespace`, `untranslated`, `key-convention`,
  `parse-error`, `duplicate-key` and `invalid-value`.
- Placeholder parity for single braces, double braces, named and indexed
  printf tokens, plus positional printf argument order.
- An offline ICU MessageFormat subset parser covering typed arguments,
  `plural`, `select`, `selectordinal`, nested branches, `offset:`, `#`,
  quoted literals and argument-type parity.
- HTML tag and attribute-name parity with canonical start/end tokens.
- Strict TOML configuration (`schema = 1`) with upward discovery, glob
  expansion, exclusions, per-rule severities, scoped `[[ignore]]` rules and
  configurable failure thresholds.
- Stale-aware fingerprint baselines with `--baseline`, `--update-baseline` and
  deterministic JSON output.
- Five report formats: readable `text`, machine-readable `json`, `markdown`
  for job summaries, SARIF 2.1.0 for code scanning and native GitHub Actions
  workflow commands.
- A zero-dependency Python 3.11+ package with a console script, module entry
  point, inline type information (`py.typed`) and no network access.
- A five-locale Harbor Notes demo and end-user documentation covering rules,
  configuration, baselines, architecture, CI integration and design limits.
- A test suite covering catalog parsing, every rule, configuration validation,
  CLI behavior, baselines and reporters, with branch-aware coverage.

[Unreleased]: https://github.com/ZC-6/locale-diff-check/compare/v1.0.0...HEAD
[1.0.0]: https://github.com/ZC-6/locale-diff-check/releases/tag/v1.0.0
