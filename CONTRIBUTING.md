# Contributing

You are welcome to change Housebooks, for yourself or for everyone. A reader for your bank or support for your country is especially useful: [Adapting it](docs/adapting.md) shows where to start.

1. For anything bigger than a small fix, open an issue first, so we agree on the direction before you spend time on it.
2. Fork the repository and start a branch from `dev`, where the next version is prepared.
3. Set it up and run the checks as in the [README](README.md#develop). `scripts/demo.sh` gives you invented data to click through.
4. Keep the ledger's guarantees listed under "Keep these true" in [finance-dev](.agents/skills/finance-dev/SKILL.md). They are for people as much as for coding agents.
5. Open a pull request **into `dev`**, not `main` (GitHub suggests `main`, so change the base). Say what changed and how you checked it. GitHub runs the same checks.

**Never include real data:** no statements, names, account numbers, amounts or screenshots of your own finances, not even in an issue. Rebuild the problem with invented values. If a statement can't be read, describe its layout or make a fake one.

By contributing you agree that your work is published under the [MIT License](LICENSE).
