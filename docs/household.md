# People and what they see

## Rules
- A person signs in with a password or through Authentik; see [Signing in](#signing-in).
- Everything belongs to a person: accounts through `account_owners` (joint accounts have shares), transactions and receipts through their account, and rules, names, groups and settings directly.
- **The database enforces it.** The web app reads as `finance_web`, which row-level security limits to the viewer's own rows plus what others granted. finance-api checks edit rights in `finance/household/owners.py`. `tests/test_isolation.py` proves both with two people.
- One person is shown at a time, or the whole household; the sidebar switcher decides (`finance.view`). Settings are always your own.
- Sharing is each person's own decision (Settings → Sharing). View access never allows a change.
- The admin decides who may join and who may use AI and Gmail (Admin → People), and sees no one's finances. Each background job checks those switches again.
- Receipts match only charges on accounts of the person whose mail they came from.
- Shared by everyone: categories, brands, prices, yearly limits, and the household settings (`finance/household/settings.py`: time zone, live prices, AI models, signing out of Authentik). Rules and merchant names stay personal.

## The setup guide
`/setup` opens by itself when someone first comes to the Spending page: for an admin the household (currencies, Canadian accounts, time zone), connections and people; for others sharing; for everyone their first statements or accounts. Finishing or skipping it sets `setup_guide` in `person_settings`. Each step is the same form as its own page. Admin → Household opens it again, or shows it to everyone once more.

## Signing in
`FINANCE_AUTH` in `deploy/finance.env` chooses one way for everyone.

**`password`** (`finance/household/logins.py`):
- Nobody can sign up. Everyone starts with a one-time code: the setup code in finance-api's log while nobody has a password, an invite (Admin → People, 7 days), or a link for a forgotten password (1 day). They choose the password themselves. If the admin forgot theirs: `scripts/finance login code`.
- After 5 wrong tries for a name, each further try waits 30 seconds, then longer, up to 15 minutes.
- A session lasts 30 days in a cookie scripts can't read. Every request asks the database whose it is, so signing out, a new password or a pause counts at once.
- Only hashes are stored: scrypt for passwords, SHA-256 for the random session tokens and codes. `finance_web` can't read passwords or sessions. A restored backup keeps passwords and signs everyone out.
- Whoever holds a link can sign in as that person. The admin makes these links, so the household trusts its admin; using one signs the person's other devices out, and they notice that their old password stopped working.

**`authentik`**: the Authentik user id is `people.authentik_sub`; an unknown one sees only **Ask to join**. **Sign out** goes to Authentik's own page for it. That ends the session for this app; while the person's Authentik session lasts, the app opens again without asking. With **Admin → Server → Sign out of Authentik too**, it goes to Authentik's default invalidation flow instead, which ends that session and the app's with it.

Both can be linked to the same person, so changing the setting keeps everyone's data. A password sign-in has the subject `login:<person id>`; Authentik ids that look like that are refused.

Over plain HTTP on a network, every page shows a warning that can't be dismissed and leads to `/connection`, which compares the setups.

## Gmail
- The admin adds a Google client and the Jev key once. Each person then connects their own mailbox, read-only.
- finance-api reads it daily after 6:00 in the person's time zone, sender and subject first, and fetches only bodies that look like a purchase or travel.
- `gmail.readonly` is a restricted scope: while the Google app is in Testing, connections end after 7 days.

## Names and brands
- Every merchant gets a short name by itself (`finance/sorting/autoname.py`). What shows: the transaction's own name, the person's name for the merchant, the automatic one, the statement text. The statement text is never edited.
- Names of people in e-transfers never leave the server.
- About 200 well-known brands ship with a logo (`web/src/lib/finance/brand-defaults.ts`); the admin changes or adds others. Whole words from the start decide, the longest match wins.

## Ask the AI about one transaction
Spending nobody could sort is asked about once per merchant. A sure answer sorts it; a guess becomes a suggestion with a **Use** button. It replaces only automatic values, never what a person or rule decided. It may see dates, amounts and nearby purchases; never people's names, balances or account numbers.
