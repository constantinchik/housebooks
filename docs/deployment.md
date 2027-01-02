# Deployment

This page explains the parts and how to look after them. There are two ways to install:

| | Ready-made images | Built from the repository |
|---|---|---|
| Start with | [README, Run it yourself](../README.md#run-it-yourself) | [Build it yourself](#build-it-yourself) |
| Settings | `.env` beside `compose.yaml` | `deploy/finance.env` |
| Apply settings | `docker compose up -d` | `scripts/deploy.sh` |
| Update | `docker compose pull && docker compose up -d` | `git pull`, then `scripts/deploy.sh` |
| `finance …` below | `docker compose exec finance-api python -m finance …` | `scripts/finance …` |
| Your files | `data/files` | `FINANCE_PRIVATE_DIR` |
| Passwords between the parts | `data/secrets` | `FINANCE_DB_SECRETS_DIR` |
| The ledger | Docker volume `housebooks_database` | Docker volume `finance_pgdata` |

```
You, at home or on VPN
      │ HTTPS through Tailscale or a reverse proxy (or plain HTTP, with a warning)
      ▼ 127.0.0.1:4311
finance-web (Next.js)   checks who is signed in on every request
      │ reads as finance_web (SELECT only)      writes → finance-api
finance-api (Python)    the only writer; commands through scripts/finance
      │ internal network                         private folder (mounted at the same path)
finance-db (Postgres 17, volume finance_pgdata)
finance-ai (optional)   reachable only by finance-api
```

## Ways to connect
The app's own page `/connection` compares them; it opens without signing in. In short:

| Setup | Setting: ready-made / built | Also |
|---|---|---|
| Only this computer | nothing | |
| Home network without HTTPS | `HOUSEBOOKS_ADDRESS=0.0.0.0` / `FINANCE_WEB_ADDRESS=0.0.0.0` | Others on the network can read everything, so the app keeps warning |
| Tailscale | nothing | `tailscale serve --bg 4311` on the server |
| Your domain with Caddy | nothing, or your name in `HOUSEBOOKS_HOSTS` / `FINANCE_ALLOWED_HOSTS` | `reverse_proxy 127.0.0.1:4311`, with a certificate from the DNS challenge |
| Authentik in front | [Below](#use-authentik) | |

A proxy must keep the `Host` header and send `X-Forwarded-Proto`; Caddy and Tailscale do both.

### Use Authentik
1. Create a proxy provider for one application (forward auth), with the user's UUID as its subject. Save its client secret in a file only you can read: `data/secrets/web/authentik_client_secret`, or the file named in `AUTHENTIK_CLIENT_SECRET_PATH`.
2. Have the reverse proxy use Authentik forward auth and pass the `X-authentik-jwt` header on to the app. It must also send `/outpost.goauthentik.io/*` on the app's address to Authentik: signing in and out go there. `AUTHENTIK_ISSUER` must start with the address people open Authentik at: **Sign out of Authentik too** (Admin → Server) leads there.
3. Set `AUTHENTIK_ISSUER`, `AUTHENTIK_AUDIENCE`, the names the app is opened by (`HOUSEBOOKS_HOSTS` / `FINANCE_ALLOWED_HOSTS`) and `HOUSEBOOKS_AUTH=authentik` / `FINANCE_AUTH=authentik`, and apply them.
4. Link yourself: `finance networth person-set P0001 --name "Your name" --sub <your-authentik-user-uuid>`

## How it is protected
- **No public door.** finance-web is published on `127.0.0.1` unless you change it; put a proxy on your home network or VPN, never on the internet. Behind Docker Desktop a containerized proxy sees every client as one address, so an IP allow-list there lets everyone in. Run the proxy natively, or don't forward its port from the router.
- **Every request needs a sign-in**, else the sign-in page or 401, and no data ([household.md](household.md#signing-in)). With Authentik that is its `X-authentik-jwt` header. Proxy providers sign it with HS256 and the provider's client secret, so the app gets that secret as a file.
- **Database roles** (`deploy/postgres-init.sql`, first start only): `finance_owner` for setup and emergencies, `finance_api` the only writer, `finance_web` read-only under row-level security ([household.md](household.md)).
- **finance-web sees four private folders, read-only:** `Sources`, `Uploads`, `AccountImages`, `account-images`. Never `Backups`.
- **finance-ai** has no ledger, private folder or other secret, and the model gets no shell, web or tools: statements are untrusted text.
- **Secrets** are files outside git; each container gets only its own. Missing ones are made at the start (`finance/server/setup.py`, or `scripts/db-secrets.sh` run by deploy) and existing ones never change. `secrets-key` encrypts Google tokens and API keys in the ledger.
- On Linux the containers run as the user who deploys (`HOUSEBOOKS_UID` with ready-made images), because only that user can read the secrets and the private folder.

## Build it yourself
You also need Python 3 and git. Builds use committed code only; passwords between the parts are made for you.

```sh
cp deploy/finance.env.example deploy/finance.env && chmod 600 deploy/finance.env   # then fill in the two folders
scripts/deploy.sh --build-only
scripts/finance-compose.sh up -d --wait finance-db
scripts/finance-compose.sh run --rm --no-deps finance-api python -m finance ledger init
scripts/deploy.sh
scripts/finance-compose.sh logs finance-api   # the setup code for http://localhost:4311
```

### Look after a built install
```sh
scripts/deploy.sh                       # build committed HEAD, (re)start, wait for health
scripts/finance-compose.sh ps           # or logs -f finance-web
scripts/finance ledger status           # any command, inside finance-api
```
- Settings are in `deploy/finance.env` (git-ignored). Uncommitted changes are never deployed.
- finance-api upgrades the schema when it starts, after a backup.
- Backups are made weekly into the private folder's `Backups/`: all of the last 7 days, then one a week for a month, then one a month. **Admin → Backups** warns when the last is over 8 days old.

## Restore a backup
The backup is first loaded into a separate database, upgraded and checked, so a bad one changes nothing. Without `--replace` that is all.

```sh
docker compose run --rm restore ledger-….zip --replace              # ready-made: a name in data/files/Backups
scripts/restore-ledger.sh /path/to/private/Backups/ledger-….zip --replace   # built: a path inside the private folder
```

`--replace` makes it the live ledger and signs everyone out. The previous ledger is kept as `finance_before_<time>`; the command prints how to remove it. Anything written after the backup is only in the previous ledger.

**On a new computer** a backup alone is not enough: it has no statement files, pictures or keys.

*Ready-made:* copy the whole `data` folder and `.env` beside `compose.yaml`, run `docker compose up -d`, then restore the newest backup with `--replace`.

*Built:*
1. Put back the private folder, `deploy/finance.env` and the secret files.
2. `scripts/deploy.sh --build-only`
3. `scripts/restore-ledger.sh <backup> --replace`

Then open the app and compare a recent month and Net Worth with what you expect. ChatGPT always needs a new sign-in.

**If `data/secrets` is lost** but the ledger is still there, the app refuses to start, because new passwords wouldn't open it. If you have no copy: copy the newest backup somewhere safe, run `docker compose down -v` (this deletes the ledger), then `docker compose up -d`, and restore that backup with `--replace`. Connect Google and enter the service keys again.

## Add a family member
1. They need your home network or a VPN connection of their own.
2. **Admin → People → Invite someone** makes a link for them. They open it and choose their password. (With Authentik: let their user open the application; they choose **Ask to join** and you approve them.)
3. Switch on AI statement parsing or Gmail import if they should have them.

To stop someone: **Pause** in Admin → People. Their data is kept. With Authentik, remove them there too.

**Forgotten password:** the key button beside the person makes a link for a new one. For yourself, run `finance login code` and enter the code at `/join`.

## Optional services
**Admin → Connections** leads through each and checks it. Good to know:
- **ChatGPT:** the models can be changed there when OpenAI renames one. The Codex version is pinned in `deploy/ai.Dockerfile`.
- **Google** needs HTTPS with a public name, or `http://localhost`; the page says so when it can't work. Google is asked to exchange a made-up code, which tells a wrong client from a right one.
- **Gmail:** each person then connects their own under Settings → Connections ([household.md](household.md#gmail)).

**Admin → Household** has the currencies, Canadian accounts and the time zone (with password sign-in the first person's browser sets it). **Admin → Server** explains how the install runs: what each setting that needs a restart is for (with Authentik its values too, never the secret), and the steps to change it. A choice in the app wins over the same setting in the file.

## Publish a release
Push a tag such as `v1.0.0`. GitHub runs the checks, builds the images for Intel and ARM, installs them like a new user would (`scripts/test-install.sh`) and publishes them with `install/compose.yaml`. A tag such as `v1.1.0-rc1` is a preview and doesn't become `latest`. Nothing is published while the repository is private.

After the very first release, make the three packages public on GitHub (each package's settings); new ones start private. To try it before: `scripts/build-images.sh 0.0.1-test local-test && scripts/test-install.sh 0.0.1-test local-test`.
