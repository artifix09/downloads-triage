# Security

Downloads Triage moves a person's files, so a safety bug matters more than most bugs. Examples:
- a write outside the Downloads folder;
- a file lost or overwritten;
- a move without an approved plan;
- a file name or file content that changes what the app does;
- data sent somewhere the person did not choose.

## Reporting
Please report a vulnerability privately, through GitHub's **Report a vulnerability** button on this repository's Security tab. Do not open a public issue for it.

Please include the Windows version, what you did, and what happened. If you have one, include a small reproduction that uses generated files (`python -m evals.cli build`), never real personal files.

## The safety rules the code enforces
They are listed in [CLAUDE.md](CLAUDE.md) and specified in [docs/03-harness-spec.md](docs/03-harness-spec.md) (guards G1 to G11). Any way around one of them is a vulnerability.
