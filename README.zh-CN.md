# locale-diff-check

**离线的 JSON 本地化质量检查工具：键值对齐、占位符、ICU MessageFormat、HTML
标记与 CI 报告，运行时零第三方依赖。**

[![CI](https://github.com/ZC-6/locale-diff-check/actions/workflows/ci.yml/badge.svg)](https://github.com/ZC-6/locale-diff-check/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg)](pyproject.toml)
[![Tests: 234 passed](https://img.shields.io/badge/tests-234%20passed-brightgreen.svg)](#质量保证)
[![Coverage: 98%](https://img.shields.io/badge/coverage-98%25-brightgreen.svg)](#质量保证)

[English](README.md) | 简体中文

`locale-diff-check` 将一个或多个目标语言 JSON 目录文件与源语言目录逐条比较，
在代码审查中很难人工发现的问题会被明确报告：丢失的 `{name}` 占位符、写坏的
ICU 复数消息、未被翻译的句子、丢失或多出的 HTML 标签、空翻译，以及只在一种
语言中存在的键。

它是一个只依赖 Python 标准库的本地命令行程序，不会上传字符串、不需要网络、
不收集遥测，也不执行目录文件中的任何内容。

## 特性

- **键值完整性**：递归展平嵌套对象和数组，报告缺失/多余键、空值、重复键、
  非字符串叶节点、非法 JSON 与不合法根节点。
- **占位符检查**：单花括号 `{name}`、双花括号 `{{count}}`、printf 风格
  `%s`、`%(name)s`、`%1$s`；感知占位符类型及位置参数顺序。
- **ICU MessageFormat**：检查 `plural`、`select`、`selectordinal`、嵌套
  分支、`offset:`、类型参数等常见语法的第一个错误，并比较参数名和类型。
- **内联标记与空白**：比较 HTML 标签、属性名和数量；检查首尾空白；可选的
  `untranslated` 规则发现与源文完全相同的值，可选的 `key-convention` 规则
  检查源键命名约定。
- **灵活配置**：严格校验的 TOML 配置，向上查找最近的配置文件，支持 glob、
  排除项、逐规则设置 `error`/`warning`/`off`，以及带原因的定向忽略。
- **基线**：基于指纹的基线文件接受已有问题，只让新增问题失败，并报告过期
  的基线项，适合渐进式接入旧项目。
- **CI 原生**：清晰的退出码、确定性的文本/JSON/Markdown 报告、SARIF 2.1.0
  和 GitHub Actions 原生注解。
- **可移植**：Python 3.11+，Windows、Linux、macOS 均可运行，纯标准库。

## 安装

要求 Python **3.11 或更新版本**，无运行时依赖。项目尚未发布到 PyPI。

```console
git clone https://github.com/ZC-6/locale-diff-check.git
cd locale-diff-check
python -m pip install .
locale-diff-check --version

# 也可以直接从 GitHub 的发布标签安装
python -m pip install "git+https://github.com/ZC-6/locale-diff-check.git@v1.0.0"
```

开发安装：`python -m pip install -e ".[dev]"`。安装后
`locale-diff-check` 与 `python -m locale_diff_check` 等价。

## 60 秒体验

仓库自带 Harbor Notes 演示，包含 en、de、fr、ja、pt-BR 五个目录文件。
在仓库根目录运行：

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

德语 `status.offline` 仍然是英文，触发了默认关闭的 `untranslated` 规则；演示
配置把它打开为 warning。四个语言中保持不变的品牌名 `app.name` 以及葡萄牙语
暂缺的 `nav.help` 共五条问题被带原因的 `[[ignore]]` 规则接受。演示的
`fail_on = "error"`，所以只有 warning 时退出码为 0；加 `--fail-on warning`
即可让它失败。

## 常用命令

```console
# 临时比较：第一个参数是源文件，其后是目标文件或 glob
locale-diff-check locales/en.json locales/fr.json locales/de.json
locale-diff-check locales/en.json "locales/*.json"

# 显式指定源与可重复的目标参数
locale-diff-check --source locales/en.json --target locales/fr.json --target locales/de.json

# 指定配置；不指定时从当前目录向上查找 locale-diff-check.toml
locale-diff-check --config examples/demo/locale-diff-check.toml

# 覆盖规则严重级别和失败阈值
locale-diff-check --rule icu=warning --rule untranslated=warning --fail-on warning

# 选择输出格式并写入文件
locale-diff-check --format markdown --output reports/l10n.md
locale-diff-check --format sarif --output l10n.sarif
locale-diff-check --format github --config examples/demo/locale-diff-check.toml

# 记录当前问题为基线，此后仅新增问题失败
locale-diff-check --baseline locale-baseline.json --update-baseline
locale-diff-check --baseline locale-baseline.json

# 查看全部规则及默认级别
locale-diff-check --list-rules
```

`locale-diff-check --help` 显示完整选项。

### 退出码

| 退出码 | 含义 |
| ---: | --- |
| `0` | 没有活动问题达到 `fail_on` 阈值；或者 `--update-baseline` 成功记录问题；`--list-rules`/`--version` 也返回 0。 |
| `1` | 活动问题达到失败阈值，或源目录无法读取/解析。 |
| `2` | 命令行用法、配置、基线、目录匹配或输出写入错误。 |

`--fail-on` 可取 `error`（默认）、`warning`、`never`。它只影响活动问题：
`warning` 在存在任何 error 或 warning 时失败；`never` 保留报告但总是通过。
无法加载源文件、配置错误和 IO 错误仍然返回非零。被基线接受的问题不属于
活动问题。

## 规则一览

默认未启用的规则为 `untranslated` 与 `key-convention`。使用 `--rule ID=级别`
或配置中的 `[rules]` 可覆盖任意规则的默认值。

| 规则 | 默认 | 检查内容 |
| --- | --- | --- |
| `missing` | `error` | 源目录中的键在目标目录缺失。 |
| `extra` | `warning` | 目标目录的键不在源目录中。 |
| `empty` | `error` | 目标翻译为空字符串或仅含空白。 |
| `placeholder` | `error` | 单花括号、双花括号或 printf 占位符与源文不一致。 |
| `icu` | `error` | ICU MessageFormat 语法错误，或参数名/类型与源文不一致。 |
| `html` | `warning` | HTML 标签或属性名与源文不一致。 |
| `whitespace` | `warning` | 首部或尾部空白与源文不一致。 |
| `untranslated` | `off` | 目标值与源值完全相同（可能未翻译）。 |
| `key-convention` | `off` | 展平后的源键不匹配 `key_pattern`。 |
| `parse-error` | `error` | 文件无法读取/解码或不是严格合法的 JSON。 |
| `duplicate-key` | `error` | 同一 JSON 对象中同一个键出现多次（最后一个值生效）。 |
| `invalid-value` | `error` | 根不是对象，或叶子不是字符串，或出现空对象/空数组。 |

每条规则的触发条件、示例和边界限制详见
[docs/rules.md](docs/rules.md)（英文）。

## 配置

在目录文件所在项目中提交 `locale-diff-check.toml`。配置使用严格校验：未知
顶层键、未知规则、错误类型、非法正则或空目标都会直接报错（退出码 2）。

```toml
schema = 1

source = "locales/en.json"
targets = ["locales/*.json"]
exclude = ["locales/_*.json"]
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
reason = "产品名在所有语言中保持不变。"

[[ignore]]
rule = "missing"
locale = "pt-BR"
key = "nav.help"
reason = "帮助中心尚未本地化（I18N-142）。"
```

- 配置文件内的路径相对于**配置文件所在目录**；`--config`、命令行目录参数、
  `--baseline`、`--output` 相对于**当前工作目录**。
- `targets` 与 `exclude` 是递归 glob。源文件会自动从目标集合剔除；至少要有
  一个目标文件，否则报错。
- `[[ignore]]` 至少提供 `rule`、`locale`、`key`、`file` 之一，所有提供的条件
  必须同时满足（AND）。`rule` 是精确 ID；其余三个是区分大小写的 `fnmatch`
  模式，支持 `*`、`?`、`[seq]`。`reason` 可选但推荐填写。
- 语言代码取自文件名主干：`pt-BR.json` → `pt-BR`。每个语言使用一个文件。
- `locale-diff-check.toml` 与 `.locale-diff-check.toml` 都会被自动发现；当前
  目录及其所有父目录中最近的一个生效。
- 显式命令行目录会替换配置中的目录选择；`--source` 单独使用时保留配置的
  目标并自动排除自身作为目标。`--rule`、`--fail-on`、`--key-pattern`、
  `--baseline` 覆盖对应配置值。`--format`/`--output`/`--update-baseline`
  仅在命令行提供。

完整配置参考见 [docs/configuration.md](docs/configuration.md)（英文）。

## 基线

旧项目可以先用基线接受存量问题，而不必一次修复全部历史问题：

```console
locale-diff-check --config locale-diff-check.toml \
  --baseline l10n-baseline.json --update-baseline
git add l10n-baseline.json
locale-diff-check --config locale-diff-check.toml
```

`--update-baseline` 分析全部文件，去除被忽略的问题，把其余问题写入基线文件
并覆盖旧文件，本次运行视为通过。正常使用时匹配的基线指纹被计为已接受，
不再出现的旧指纹计为过期（`baselineStale`，仅提示、不单独导致失败）。

指纹是以下字段用 U+001F 连接后的 SHA-256 前 32 位十六进制字符，命名空间为
`locale-diff-check/baseline/v1`：规则、语言、报告相对文件路径、JSON Pointer、
消息文本、行、列。它**不包含**严重级别，因此将规则从 warning 升级为 error
不会让基线失效；但消息文本改变、文件移动或路径基准改变会产生新指纹。更新
基线后请像审查代码一样审查基线文件的差异。

基线 JSON 格式及详细语义见
[docs/configuration.md#baselines](docs/configuration.md#baselines)。

## 报告与 CI

| `--format` | 用途 |
| --- | --- |
| `text`（默认） | 终端友好的分组文本、计数、PASS/FAIL 说明。 |
| `json` | `schemaVersion: 1` 的稳定机器可读报告，适合脚本和仪表盘。 |
| `markdown` | 表格适合直接追加到 GitHub Actions `$GITHUB_STEP_SUMMARY`。 |
| `sarif` | SARIF 2.1.0，供 GitHub code scanning 等工具消费。 |
| `github` | 原生 `::error`/`::warning` 工作流行注解。 |

所有格式共享同一次分析；仅活动问题进入问题列表，忽略/基线数量保存在
summary。`--output PATH` 以 UTF-8 和 LF 写入并创建父目录，`--output -`
写标准输出。写入失败退出 2。

GitHub Actions 中可使用：

```yaml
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

完整可复制的 GitHub Actions、GitLab CI、pre-commit、JSON 字段说明和维护者
发布清单在 [docs/ci.md](docs/ci.md)（英文）。

## 质量保证

- **234 个测试**通过，覆盖 JSON 解析与展平、所有 12 条规则、占位符提取、
  ICU 解析器、HTML token、配置发现和严格校验、CLI 参数/退出码、忽略规则、
  基线指纹与过期计算以及五种报告器。
- 使用 Python 3.13 本地测量 **98% 分支感知覆盖率**（`coverage.py`，
  `--source=src/locale_diff_check`）。全部逻辑模块均被覆盖。
- `ruff check .` 与 `ruff format --check .` 通过。
- GitHub Actions CI 在 Linux 上测试 Python 3.11–3.14，并在 Windows、macOS
  的 Python 3.13 上测试；另有打包、CodeQL、Dependabot 与贡献模板。
- 演示目录覆盖真实场景：品牌名忽略、已接受缺失翻译、活动警告、printf 参数、
  ICU 复数与内联 HTML。

```console
python -m pip install -e ".[dev]"
pytest -q
coverage run --source=src/locale_diff_check -m pytest -q
coverage report -m
ruff check .
ruff format --check .
```

## 设计边界

这是快速、确定性的静态检查器，不是翻译管理系统或完整 ICU 运行时：

- 1.0 只解析 JSON 目录（非空对象与非空数组可嵌套）；不解析 YAML、PO、ARB、
  Fluent、XLIFF 等格式。空容器、数字、布尔值、`null` 是 `invalid-value`。
- 占位符检查比较标记集合和 printf 参数类型/位置，不求值表达式、不渲染消息。
  重复的命名占位符按集合比较，不比较出现次数。
- ICU 支持常见类型参数、三种分支类型、嵌套、`offset:`、引号字面量和参数类型
  比较；不限制复数类别必须是 CLDR 关键字，不校验/比较 `number`/`date` 等的
  style 内部内容，把 `#` 视为文本，一条消息只报告第一个语法错误。
- HTML 检查只比较规范化标签/属性名多重集合；不验证嵌套、DOM、属性值、文本
  内容或渲染结果。`<br>` 与 `<br/>` 等价。实体、注释和标签内空白被忽略。
- `untranslated` 只判断字符串是否完全相等，不是语言识别；默认关闭，建议用
  定向 ignore 处理品牌名。
- 不检查拼写、语法、语气、术语一致性、Unicode 规范化等价或特定语言的复数
  规则；不自动修复问题。

详见 [docs/rules.md](docs/rules.md)（英文）与
[docs/architecture.md](docs/architecture.md)。

## 贡献、安全与许可

欢迎提交问题报告、规则改进、文档修订和跨平台验证。参与前请阅读
[CONTRIBUTING.md](CONTRIBUTING.md) 与 [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md)。
安全问题请不要公开提交 issue，而应按照 [SECURITY.md](SECURITY.md) 使用
GitHub 私有漏洞报告。使用问题请附版本、最小可复现的合成 JSON/TOML 和命令。

项目以 [MIT License](LICENSE) 发布。变更见 [CHANGELOG.md](CHANGELOG.md)。
