# Security policy

## Supported versions

Security fixes are provided for the latest released minor version.

| Version | Supported |
| --- | --- |
| 1.0.x | Yes |
| < 1.0 | No |

## Reporting a vulnerability

Please **do not open a public issue for a security vulnerability**. Use
[GitHub private vulnerability reporting](https://github.com/ZC-6/locale-diff-check/security/advisories/new)
to share the details with the maintainer.

Include the affected version, operating system, a minimal reproduction and the
impact you observed. Please avoid including real credentials or private
translation catalogs; reduce the input to the smallest synthetic example.

This tool is designed to run offline. If a report describes a parser crash,
excessive resource use on untrusted catalogs, an unsafe baseline/output path
handling issue or a problem in the release workflow, it is in scope.

The maintainer will try to acknowledge a report within five business days and
will coordinate disclosure and a fixed release with the reporter.
