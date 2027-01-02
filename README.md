<div align="center">

<img src="favicon.svg" width="84" alt="">

# Housebooks

**Your household's money in one private place, on your own computer.**

Drop in bank statements. See where the money goes, what you own, and what needs your attention.

**[Read the story: what it is, how it started and why it’s built this way →](https://chiker.dev/about/housebooks)**

[What it does](#what-it-does) · [Try it](#try-it-in-a-few-minutes) · [How it works](#how-it-works) · [Run it yourself](#run-it-yourself) · [Privacy](#privacy)

<br>

<img src="docs/images/spending.webp" alt="Spending page: typical month, this month so far, and a year of spending by category">

<br><sub>All pictures show invented data.</sub>

</div>

## What it does

**Reads statements from any bank.** Upload PDFs or CSVs, all at once if you like. With your ChatGPT plan connected, AI reads layouts it has never seen and asks you when it gets stuck. Each file finds its account, and its rows must add up to the balances it prints; if it prints none, you are told to compare. You confirm every import, and if something is wrong afterwards, say so in your own words and it is corrected.

**Sorts your spending.** Your own rules come first, then what you decided for the same shop before. If something is still unclear, it asks you once and can remember the answer. AI help is optional.

**Shows your net worth.** Cash, cards, loans, investments and crypto together, with live prices and every currency converted to yours. In Canada, also the contribution room left in TFSA, FHSA and RRSP.

**Keeps the evidence.** The original statement stays attached to its transactions. Corrections are recorded with a reason, and the bank's own text is never overwritten.

**Remembers what you bought.** Connect Gmail (read-only) and receipts are matched to card charges. Things you bought get their own page, and trips become groups with a total.

**Works for a household.** Everyone signs in and sees only their own finances. Sharing is each person's own choice.

<table>
<tr>
<td width="50%" valign="top"><img src="docs/images/net-worth.webp" alt="Net worth page: totals, growth by month and contribution room"><br><b>Net worth</b>: what you have, what you owe and how it grows</td>
<td width="50%" valign="top"><img src="docs/images/statements.webp" alt="Statements page: credit utilization by month and card"><br><b>Statements</b>: what is due, what is missing and how much credit is used</td>
</tr>
</table>

<div align="center">
<img src="docs/images/phone.webp" width="31%" alt="Spending on a phone">
<img src="docs/images/phone-tx.webp" width="31%" alt="Transactions on a phone">
<img src="docs/images/phone-nw.webp" width="31%" alt="Net worth on a phone">
</div>

### Made in Canada, for any country

The author lives in Canada, and the app began there. Your country shouldn't matter: the setup guide asks which currency you count in, and Canada's own accounts are a switch.

| | Today |
|---|---|
| Banks | Any with AI on; without it, CSV files and the PDFs of a few Canadian banks, listed below |
| Currencies | 36, each account in its own; totals are converted to your main one. Currencies without cents, like the yen, aren't supported. Bitcoin and Ether are kept as coins. |
| Registered accounts | TFSA, FHSA and RRSP with Canadian contribution rules, if you switch them on. Other countries' plans are ordinary investment accounts. |
| Live prices | Exchange rates, Bitcoin, Ether, and XEQT for Canada |
| Email | Gmail only, and receipts in dollars |
| Language | English |

**You are welcome to make it fit your country better**, for yourself or for everyone: your country's accounts and rules, a translation. [What to change where](docs/adapting.md) shows the places.

### Which statements it reads

| Without AI | With AI |
|---|---|
| PDFs from CIBC and RBC (bank accounts, CIBC Visa, RBC Mastercard), Walmart Mastercard, and Shakepay card and wallet<br>CSVs from Amex and Wealthsimple; for any other CSV, say once which column is which | PDFs and scans from any other bank<br>A bank on the left that changes its layout |

The built-in readers are a shortcut: instant, and reading a file with them sends nothing out. New banks don't need one.

## Try it in a few minutes

This starts the app on your computer with a year of invented data. No sign-in, bank or AI account is needed. You need Docker, Python 3.11+ and Node 22.

```sh
python3 -m venv .venv
.venv/bin/pip install -e '.[export,documents,google]'
(cd web && npm ci)
scripts/demo.sh
```

Open <http://127.0.0.1:4320>. You can click and edit freely: every start makes a new demo.

## How it works

```mermaid
flowchart LR
  you(["You, at home<br/>or on VPN"]) --> door["Tailscale or<br/>a reverse proxy"]
  door --> web

  subgraph docker["Docker Compose"]
    web["<b>finance-web</b><br/>Next.js pages"]
    api["<b>finance-api</b><br/>Python: imports, rules,<br/>every change"]
    db[("<b>finance-db</b><br/>Postgres ledger")]
    ai["<b>finance-ai</b><br/>optional, isolated"]
    web -- "reads only" --> db
    web -- "asks for changes" --> api
    api -- "the only writer" --> db
    api -.-> ai
  end

  files[/"Private folder<br/>statements, photos, backups"/] --- api
  api -.-> out["Prices, Gmail,<br/>merchant sorting"]
  ai -.-> gpt["ChatGPT"]
```

| Part | Job | Built with |
|---|---|---|
| [`web/`](web) | The pages and the sign-in. It can read the ledger but not write to it. | Next.js, React, Tailwind, Recharts |
| [`finance/`](finance) | The API and the `finance` command. Reads statements, sorts, matches receipts, fetches prices, makes backups. The only part that changes the ledger. | Python, psycopg, PyMuPDF |
| `finance-db` | The ledger. The database itself decides whose rows a signed-in person may see. | Postgres 17 |
| [`ai/`](ai) | Reads statements no built-in reader knows. It has no access to the ledger or your files. | Codex on your ChatGPT plan |
| [`deploy/`](deploy), [`scripts/`](scripts) | Containers, install, backup and restore. | Docker Compose, Bash |
| [`install/`](install) | The one file to download for a ready-made install. | Docker Compose |

Your statements and backups are ordinary files in a private folder outside this repository.

## Run it yourself

You need a Mac or Linux computer that stays on, with Docker. The images run on Intel and ARM.

**1. Download one file** into a folder of its own, somewhere in your home folder, and start it:

```sh
mkdir ~/housebooks && cd ~/housebooks
curl -LO https://github.com/constantinchik/housebooks/releases/latest/download/compose.yaml
docker compose up -d
```

On Linux, if `id -u` prints something other than 1000, first run `printf "HOUSEBOOKS_UID=$(id -u)\nHOUSEBOOKS_GID=$(id -g)\n" > .env`.

**2. Open <http://localhost:4311> and create your sign-in.** The page asks for a setup code, which this prints:

```sh
docker compose logs finance-api
```

**3. Follow the setup guide.** It asks for your currencies and time zone, connects ChatGPT and live prices if you want them, invites others, and ends at your first statements. Everything in it can be skipped and changed later: Gmail and the other connections under **Admin → Connections**, the rest under **Admin → Household**, which also opens the guide again. **Admin → Server** shows how the app runs.

**4. Choose how your other devices reach it.** So far the app answers on this computer only.

| Setup | Encrypted | Good for |
|---|---|---|
| Only this computer | nothing leaves it | Trying it out |
| Home network without HTTPS | **no**: others on the network can read passwords and finances, and the app keeps warning you | A quick start |
| [Tailscale](https://tailscale.com) | yes | Most homes; also works when you're away |
| Your own domain with Caddy | yes | A home server with other apps |
| [Authentik](https://goauthentik.io) in front | yes | One sign-in for many apps |

[Ways to connect](docs/deployment.md#ways-to-connect) has the steps. Never open the app to the internet.

**5. Upload your first statements**, and invite others in your household under **Admin → People**.

### Optional services

| Connect | What you get |
|---|---|
| ChatGPT, with your own plan | Reads unknown PDFs and scans, sorts what is left, gives merchants readable names |
| Jev, by TypeSafe | Sorts merchants quickly and picks out purchase emails |
| Gmail (needs Jev and your own free Google client) | Receipts, things you bought, trips. Each person connects their own mailbox. |
| Live prices | Net worth with today's prices |

**Admin → Connections** leads through each one and checks that it works. AI and Gmail stay off for each new person until the admin allows them.

### Look after it

```sh
docker compose pull && docker compose up -d                          # update; the ledger is backed up first
docker compose exec finance-api python -m finance ledger backup      # back up now; it also happens weekly
docker compose run --rm restore ledger-….zip                         # test a backup without changing anything
```

Your files, backups and the app's own passwords are in the `data` folder. **Copy that folder somewhere else regularly**: a backup on the same disk doesn't survive that disk. [Deployment](docs/deployment.md) covers restoring, moving to a new computer, family members and building the images yourself.

## Privacy

- The ledger, statements and backups stay on your computer. Only the optional services below ever see part of them.
- Price lookups send ticker symbols only, never amounts or names.
- With AI on, statement text or page pictures go to ChatGPT with long account and card numbers masked in the text. So does what you write when you correct an import, with that statement's transactions. Merchant names also go to Jev if you set it up. Sorting never includes the names of people you send money to.
- Gmail access is read-only. Senders and subjects go to Jev to find purchase emails. Gmail tokens are stored encrypted.
- The AI container cannot reach the ledger, because a statement is text from outside and could contain instructions.

## Develop

```sh
scripts/test.sh                                              # Python tests, on a throwaway Postgres
(cd web && npm run typecheck && npm run lint && npm test)    # web checks
```

| Read | For |
|---|---|
| [Deployment](docs/deployment.md) | Containers, backups, restore, family members |
| [Web app](web/README.md) | Running and testing the pages |
| [Adapting it](docs/adapting.md) | Another country, bank, currency or language |
| [Statements](docs/statements.md), [categories](docs/categories.md), [net worth](docs/net-worth.md), [household](docs/household.md) | The rules each part follows |
| [AGENTS.md](AGENTS.md) | Instructions for coding agents |

Never commit personal data. Tests and pictures use invented values.

Ideas and fixes are welcome: see [Contributing](CONTRIBUTING.md). Please report weaknesses privately, as in [Security](SECURITY.md).

## License

[MIT](LICENSE). The app installs PyMuPDF, which is AGPL, and shows company logos that belong to their owners; [third-party parts](THIRD_PARTY.md) explains what that means if you pass the app on.
