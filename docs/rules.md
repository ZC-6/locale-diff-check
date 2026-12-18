# Rules reference

This page documents every rule emitted by `locale-diff-check` 1.0. Each SARIF
rule links to the heading for its ID on this page.

The rule registry, default severities and one-line summaries live in
[`src/locale_diff_check/rules.py`](../src/locale_diff_check/rules.py). Run
`locale-diff-check --list-rules` to print the current table.

| Rule | Default | Category |
| --- | --- | --- |
| [`missing`](#missing) | `error` | Key parity |
| [`extra`](#extra) | `warning` | Key parity |
| [`empty`](#empty) | `error` | Translation value |
| [`placeholder`](#placeholder) | `error` | Interpolation |
| [`icu`](#icu) | `error` | ICU MessageFormat |
| [`html`](#html) | `warning` | Inline markup |
| [`whitespace`](#whitespace) | `warning` | Translation value |
| [`untranslated`](#untranslated) | `off` | Untranslated copy heuristic |
| [`key-convention`](#key-convention) | `off` | Source key naming |
| [`parse-error`](#parse-error) | `error` | Catalog structure |
| [`duplicate-key`](#duplicate-key) | `error` | Catalog structure |
| [`invalid-value`](#invalid-value) | `error` | Catalog structure |

## Severities and evaluation

A rule's configured severity is one of `error`, `warning` or `off`. `off`
prevents its diagnostics from entering the report. Severity does not change
what a check detects, and a rule's severity can be overridden per run with
`--rule ID=SEVERITY`. Changing severity does not invalidate baseline entries.

Every finding carries a rule ID, severity, locale, report-relative file,
JSON Pointer (and dotted display key where applicable), message, and an
optional line/column (current structural errors can provide positions).
Reporters only show **active** findings: ignored findings are counted, and
baselined findings are counted separately.

The analyzer processes a target value in this order:

1. Load and structurally inspect both catalogs; report source structural
   findings, source ICU syntax and optional source key-convention findings.
2. For each target: report its structural findings. A target that could not be
   opened/parsed becomes one catalog-level diagnostic and contributes no
   per-key parity findings.
3. For each translation present in both catalogs: report `empty` and stop
   content checks for that value if it is empty or whitespace-only. Otherwise
   evaluate `icu`/`placeholder`, `html`, `whitespace` and `untranslated`
   independently.
4. Report `extra` target leaves.
5. Apply `[[ignore]]` entries, then apply or update the baseline.

One non-empty value can therefore produce several diagnostics for different
rules. Rules never stop at the first content problem.

## missing

**Default:** `error`.

Reports each flattened source string whose JSON Pointer is not a string leaf
in a target catalog. This includes a target that represents the value as an
object or array instead of a string. The diagnostic uses the target locale/file
and reports the source dotted key and pointer.

Missing target keys are not reported when the target file itself could not be
read, decoded or parsed as JSON; that is a single [`parse-error`](#parse-error).
When a target has an invalid non-string leaf at the pointer (for example
`"greeting": 42`), both [`invalid-value`](#invalid-value) and `missing` can be
reported because there is no usable string.

## extra

**Default:** `warning`.

Reports each target string leaf whose pointer is not in the source catalog.
Arrays use numeric pointer segments for their elements, and a key that moves
from a string to an object is not considered the same leaf.

To avoid misleading cascades, an extra target leaf is not reported when its
pointer lies at or beneath a source location already flagged as
[`invalid-value`](#invalid-value) (an invalid source value or an empty source
container). Likewise when the source root itself is unusable the source is
fatal and no target parity runs.

## empty

**Default:** `error`.

Reports a target translation for which `value.strip()` is empty: `""`, spaces,
tabs, newlines or other Unicode whitespace only. The message is
`Translation is empty or whitespace-only.` This check applies to targets, not
to source text. Because matching source keys with no usable target value are
already reported as `missing`, empty targets do not also emit `missing`.

An empty target short-circuits the remaining content checks for that value:
for example, an empty target is reported as `empty` rather than additionally
as a placeholder mismatch or untranslated copy.

## placeholder

**Default:** `error`.

Compares interpolation tokens between a source string and its non-empty,
non-whitespace-only target translation. Tokens are extracted by
[`placeholders.py`](../src/locale_diff_check/placeholders.py) with three
families:

1. **Single braces** — `{name}`, `{0}`, `{user.name}` with optional whitespace
   inside the braces. Names are an identifier/dotted form or digits.
2. **Double braces** — `{{name}}`, `{{ user.name }}`, `{{0}}` with optional
   whitespace. These are extracted before single-brace tokens, so the same
   characters are not double-counted.
3. **Printf-style tokens** — a pragmatic subset of C printf:
   - named: `%(count)d`, `% (name)` is not accepted because the flag set omits
     space;
   - explicitly indexed: `%1$s`;
   - sequential: `%s`, `%02d`, `%.2f`, `%*.*f`;
   - supported conversions: `d i o u x X e E f F g G c s p a`;
   - flags `- + 0 # '`, numeric or `*` width, optional precision, and common
     length modifiers are consumed. `%%` is a literal percent and is ignored.
   - The space flag is deliberately not parsed: prose such as `100% sure`
     must not become a fake `% s` placeholder.

Named tokens are compared as sets. The diagnostic message lists `missing` and
`unexpected` tokens in sorted order, for example:

```text
Placeholder mismatch: missing {name}; unexpected {nom}.
```

Printf comparison is conversion-aware. Changing `%d` to `%s` for the same
argument is a mismatch. Sequential printf tokens carry their positional
number, so reordering `%s %d` to `%d %s` is reported. Named/indexed printf
duplicates and whitespace/flag differences that do not change the argument
identity are not counted; this is a parity check, not a rendering engine.
Widths, precisions and flags are not compared as translation requirements.

### Interaction with ICU

When either the source or target string looks like a typed ICU message (see
[`icu`](#icu)), the analyzer sets `include_single=False` for this rule. All
single-brace arguments, including plain `{name}`, are then compared by the ICU
argument checker instead, avoiding duplicate diagnostics. Double-brace
`{{name}}` and printf tokens are still checked by this rule. If neither side
uses typed ICU syntax, single braces are compared here.

### Limits

The rule recognizes the three families above; unknown interpolation syntax
(for example `${name}`, Ruby-style `#{}`, or arbitrary template expressions)
is not interpreted. It does not evaluate expressions, format values, check
grammar or compare translated text. Repeated named placeholders are compared
by set membership rather than occurrence count.

## icu

**Default:** `error`.

Provides offline validation and argument parity for a practical subset of
[ICU MessageFormat](https://unicode-org.github.io/icu/userguide/format_parse/messages/).
A string is treated as typed ICU when it contains a typed argument pattern
such as `{count, plural, ...}` or `{date, date, ...}`. Plain `{name}` alone
does not turn on this rule; it remains the [`placeholder`](#placeholder)
rule's responsibility.

### What is checked

- **Typed arguments** `{name, kind}` and `{name, kind, style}` where the kind
  is an identifier. `number`, `date`, `time`, `spellout`, `ordinal`,
  `duration` and other ICU kinds are accepted as opaque types: their optional
  style is consumed without braces but is not validated or compared.
- **Branch arguments** `plural`, `select` and `selectordinal`:
  - a comma and one or more selectors are required;
  - every selector needs a `{...}` message branch;
  - the `other` selector is required;
  - duplicate selectors are rejected;
  - `offset:<non-negative number>` is allowed only before selectors and only
    for `plural`/`selectordinal`, not `select`;
  - branch messages may themselves contain nested arguments, including nested
    plural/select messages.
- **Simple arguments** `{name}` inside an ICU message are collected as
  arguments of kind `simple`.
- **Quoted literals:** doubled apostrophes escape a literal apostrophe, and
  `'{'`, `'}'` or `'#'` starts an ICU quoted literal terminated by the next
  apostrophe. An unterminated quoted literal is a syntax problem.
- Balanced argument braces, valid argument names, valid commas/kinds, and
  closed branches. `#` is treated as text, not as an argument reference.

Every ICU syntax problem yields a diagnostic with the first problem found,
including a line and column **within the translated string**, for example:

```text
Invalid ICU message: plural argument 'count' is missing the required 'other' selector. (line 1, column 1).
```

Source syntax problems are reported once against the source locale; target
syntax problems are reported against the target file. Argument comparison is
skipped for a pair when either message has a syntax problem, so one broken
message does not also cause noisy parity findings.

### Argument parity

When both messages parse, argument labels are compared as unordered sets.
A simple argument's label is its name; a typed argument's label is
`name (kind)`. Therefore dropping a plural in the translation is detected as
a type mismatch even if the same name remains as plain `{count}`.

```text
ICU argument mismatch: missing count (plural); unexpected count.
```

Names and kinds are compared, not branch selector lists, message text,
plural-offset values or opaque styles. A changed argument order is not a
mismatch. If neither side appears to use typed ICU, this rule emits nothing;
double-brace `{{name}}` is never considered a typed ICU argument.

### Limits

This is intentionally not a complete ICU implementation or a renderer.
Specifically:

- only the first syntax error in one message is reported;
- selector tokens (other than duplicate detection and the required `other`)
  are not checked against CLDR plural categories for a locale;
- number/date/time skeletons and other opaque styles are not type-checked,
  evaluated or compared;
- plural offset values are not interpreted to validate branch coverage and
  `#` is treated as text rather than formatted;
- locale-specific plural rules, number formatting, gender/grammar and actual
  message rendering are out of scope.

These deliberate limits keep the tool dependency-free and cross-platform.
Use a platform ICU runtime in tests if you need rendering guarantees.

## html

**Default:** `warning`.

For translated strings containing inline or embedded HTML, compares a
multiset of canonical tag tokens. The extractor uses Python's
`html.parser.HTMLParser` and does not build a DOM.

- A start tag becomes `<tag attr1 attr2>` using the lower-cased tag and
  attribute names sorted alphabetically. Attribute **values** are ignored.
- An end tag becomes `</tag>`.
- `<br/>` and `<br>` produce the same start-tag token for parity.
- Text content, attribute values, entities, comments, declarations and
  whitespace inside tags are ignored.

Example:

```text
HTML markup differs from source: missing </b>, <b>; unexpected <i>.
```

Multiplicity matters: dropping one of two `<b>` elements is reported as
`missing <b>`. Token order is not compared. The rule is tolerant HTML
tokenization, not HTML validation: nesting mistakes, mismatched semantics
where token counts happen to agree, accessibility attributes' values,
attribute value correctness and browser rendering are not checked.

## whitespace

**Default:** `warning`.

Compares the exact leading whitespace and the exact trailing whitespace of
the source and target values (Python's Unicode-aware `str.lstrip()` /
`str.rstrip()` definition). A difference in the number or kind of leading or
trailing whitespace characters is reported as:

```text
Leading or trailing whitespace differs from source.
```

Internal whitespace and newlines are not compared by this rule. Removing a
trailing space that existed in the source is reported, as is adding a leading
newline to a translation. Targets that consist only of whitespace are handled
earlier by [`empty`](#empty), not by this rule. Disable or adjust this rule if
your catalogs intentionally normalize whitespace by locale.

## untranslated

**Default:** `off`.

Reports a target translation that is exactly identical to its source value:

```text
Translation is identical to the source value.
```

This is a heuristic for copy left in the source language, not a language
detector. It only matches byte-for-byte Python string equality, so case,
punctuation or whitespace differences make it silent. Enable it with
`--rule untranslated=warning` or in `[rules]`; scoped `[[ignore]]` entries are
the expected way to accept brand names, product names, acronyms and genuinely
shared words. It runs after the `empty` short-circuit.

## key-convention

**Default:** `off`.

When enabled, every flattened **source** key is matched against `key_pattern`
with Python's `re.fullmatch`. The default pattern is:

```text
^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$
```

It accepts dot-separated lower snake_case segments such as `account.greeting`
or `nav.home`. It rejects camelCase, uppercase letters, hyphens, spaces and
numeric array indices (for example `items.0.title`). Configure a different
regular expression with `key_pattern` in TOML or `--key-pattern REGEX`; the
pattern must match the whole dotted key. Use a pattern that accommodates array
indices if your source catalogs contain arrays.

The finding is reported once on the source locale/file with the entry's
`key` and JSON Pointer. Targets do not independently enforce key naming; they
are covered by `missing`/`extra` for key parity. The rule is off by default so
projects with different naming styles are not disrupted until they opt in.

## parse-error

**Default:** `error`.

Reports a catalog that cannot be used as a JSON catalog at all:

- unreadable path/file (for example a directory or permission error);
- bytes that are not valid UTF-8 (a UTF-8 BOM is accepted);
- malformed JSON, with line/column information from the decoder when
  available;
- non-standard JSON constants `NaN`, `Infinity` and `-Infinity`, which are
  rejected even though Python's default JSON decoder accepts them.

A target problem becomes one `parse-error` diagnostic for that target and no
per-key findings are emitted for it. A source problem is fatal: the analyzer
raises `AnalysisError`, the CLI prints an error to stderr and exits with code
**1** (not 2), and no report is rendered. No partial source comparison is
attempted. Catalogs are read as UTF-8 with an optional BOM.

## duplicate-key

**Default:** `error`.

Reports a JSON object that contains the same key string more than once in the
same object. Standard JSON parsers normally keep only the last value and hide
the ambiguity; `locale-diff-check` uses an `object_pairs_hook` to retain
ordered pairs and reports each repeated occurrence. The last value still
wins for flattening and further checks. The diagnostic points at the repeated
member and says:

```text
Duplicate key 'title' in the same object (the last value wins).
```

This check applies to both source and target catalogs (the issue carries that
catalog's locale/file). It is about members of one JSON object; two different
objects may of course share a key name. Case variants such as `Name` and
`name` are distinct JSON keys and are not duplicates, though `extra`,
`missing` or [`key-convention`](#key-convention) may flag them.

## invalid-value

**Default:** `error`.

Reports catalog shapes that cannot be flattened to translation strings:

- a root that is not a JSON object (for example an array, string, number or
  `null`); the diagnostic has an empty pointer representing the root;
- an empty object `{}` or empty array `[]` at any nested location;
- a leaf that is `null`, a boolean, a number, or any other JSON value that is
  not a string or a non-empty container. (JSON booleans and numbers are
  distinct types here.)

Nested objects and non-empty arrays are containers and are flattened
recursively. Array elements use their decimal index as a pointer/report-key
segment. A translation leaf must be a string; strings containing literal
markup/ICU/template syntax are still valid leaves and are checked by their
respective rules.

For a target root that is not an object, one catalog-level `invalid-value`
diagnostic is reported (with parse position when available); no `missing`
waterfall is produced because no usable translations exist. For an invalid
nested target leaf, the leaf produces `invalid-value` and its source key is
also reported as `missing`; unrelated target leaves still receive normal
checks. For an invalid source location, corresponding target leaves beneath
that pointer are not also reported as `extra` (see [`extra`](#extra)). An
invalid source **root** is fatal and exits 1.

## limits

`locale-diff-check` is deliberately an offline, fast, static QA tool.
Version 1.0 does not:

- translate text, call machine translation, manage translators or store
  translation memory;
- check spelling, grammar, tone, terminology consistency, plural correctness
  for a particular locale, or Unicode normalization equivalence;
- render Interpolations, evaluate expressions, compile message templates or
  run JavaScript/Python in catalogs;
- parse non-JSON localization formats (YAML, PO, ARB, XLIFF, Fluent, etc.);
- validate HTML nesting or DOM structure or compare markup attribute values;
- automatically fix findings; it only reports them with deterministic data.

The report formats and rule IDs are stable for 1.0. See the
[configuration reference](configuration.md) for suppressions and baselines
when a finding is intentional.
