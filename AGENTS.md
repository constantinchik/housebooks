# Agent notes

README.md is for people. Agent instructions live in these skills; if your tool doesn't load skills, read the linked file.

| Task | Skill |
|---|---|
| Change or test code; commit, push, open a pull request | [finance-dev](.agents/skills/finance-dev/SKILL.md) |
| Any UI work in `web/` (read it first) | [finance-ui](.agents/skills/finance-ui/SKILL.md) |
| Read or change the ledger; import, correct or export its data | [personal-finance-ledger](skills/personal-finance-ledger/SKILL.md). Never connect to the database directly. |
| Build images, start test containers, deploy | [docker-tidy](.agents/skills/docker-tidy/SKILL.md) |

- This repository is public. Work on `dev`, read every commit for personal data before pushing it, and reach `main` only through a pull request (finance-dev, "Ship").
- No personal data in this repo: names, places, real amounts, account ids. Fixtures and screenshots use invented values.
- Keep README.md free of agent rules and operating detail: put those in the matching skill.
