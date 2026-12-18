# Contributing to locale-diff-check

Thanks for considering a contribution! Bug reports, focused rule
improvements, documentation fixes, new test cases and cross-platform checks
are all valuable. This guide explains how to set up a development environment
and what a pull request should contain.

By participating you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).
For security reports, follow [SECURITY.md](SECURITY.md) instead of opening a
public issue.

## Development setup

You need Python 3.11 or newer and Git. From the repository root:

```console
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

The package has no runtime dependencies. The `dev` extra only installs
`pytest`, `coverage` and `ruff`.

## Running checks

```console
pytest -q
ruff check .
ruff format --check .

coverage run --source=src/locale_diff_check -m pytest -q
coverage report -m --skip-covered
```

Before opening a pull request, all four commands should pass with no failures
and no coverage regression on changed modules. On Windows use the same
commands after activating `.venv\Scripts\Activate.ps1`. From the repository
root, the CLI can also be run without installation with
`python -m locale_diff_check --config examples/demo/locale-diff-check.toml`
after `pip install -e .` or with `PYTHONPATH=src`.

## How the code is organized

- `catalog.py` turns JSON into `KeyEntry` values and structural findings. It
  must not perform locale-dependent comparisons.
- `placeholders.py`, `icu.py` and `markup.py` are small, independently testable
  content checks. Keep them free of CLI and file-system concerns.
- `analyzer.py` composes catalogs, checks and rule severities into
  `AnalysisResult`. Content checks add diagnostics through its local `add`
  helper; they do not print or format output.
- `config.py` and `cli.py` resolve paths, validate inputs and merge explicit
  CLI choices over a config file. Errors that the user can fix belong in
  `ConfigError`; an unexpected inability to analyze the source is an
  `AnalysisError`.
- `baseline.py` is deterministic and uses fingerprints from `models.py`.
- Each module in `reporters/` renders an `AnalysisResult` without changing its
  findings. Add new formats to `reporters/__init__.py` and document them in
  README/docs.

The public Python API is the CLI and the documented report schemas. Internal
modules are covered by tests and may evolve, but avoiding unnecessary churn
keeps integrations stable.

## Adding or changing a rule

1. Register its ID, default severity and one-line summary in
   `src/locale_diff_check/rules.py`.
2. Emit findings with the rule ID through the analyzer (or catalog loading for
   structural findings). Do not hard-code a severity in check code.
3. Add focused unit tests for the check itself and analyzer tests for:
   default behavior, each configurable severity including `off`, ignore
   matching, interaction with baselines and any reporter-specific output.
4. Add at least one demo or fixture-style example when the rule is user-facing.
5. Document the rule, its default and limitations in `docs/rules.md`, keeping
   the heading equal to the rule ID (SARIF `helpUri` anchors rely on it).
   Update README's rule table and `CHANGELOG.md`.
6. Run the full test and lint commands above.

Changes to fingerprints or baseline schema are compatibility-sensitive; bump
or version the relevant schema and add migration notes rather than silently
invalidating existing baselines.

## Pull-request checklist

- [ ] The change is focused and explains the problem and user-visible effect.
- [ ] Tests cover the new behavior, error paths and edge cases.
- [ ] `pytest -q`, `ruff check .` and `ruff format --check .` pass locally.
- [ ] New rule IDs, CLI flags, config keys or report fields are documented.
- [ ] `CHANGELOG.md` has an entry under `Unreleased` for user-visible changes.
- [ ] No runtime dependency, network access or telemetry was added without a
      prior design discussion.
- [ ] All new text/catalog fixtures are synthetic or properly licensed; do not
      include private product strings or credentials.
- [ ] Commits have clear messages (imperative subject, short body when
      helpful). Small, logical commits are easier to review than one large
      mixed change.

Please open an issue before a large refactor, a new output format or a change
to path resolution so the approach can be agreed first. Draft pull requests
are welcome for work in progress.

## Reporting bugs and requesting features

Use the issue templates. A good bug report contains:

- the output of `locale-diff-check --version` and your operating system/Python;
- the exact command and a minimal JSON/TOML reproduction (replace private text);
- expected and actual output or exit code;
- the rule(s) or format(s) involved.

For feature requests describe the localization workflow, input format and what
the diagnostic should tell a translator or maintainer. "False positive" reports
are especially useful when a real catalog pattern is included.

## License

By contributing you agree that your contribution is licensed under the
project's [MIT License](LICENSE). No copyright assignment or sign-off bot is
required.
