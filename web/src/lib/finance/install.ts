/** How this copy was installed (FINANCE_INSTALL), for the settings and commands the app tells people to use. */
const images = process.env.FINANCE_INSTALL === "images"

export const install = images
  ? { logs: "docker compose logs finance-api", settings: ".env", where: "beside compose.yaml", prefix: "HOUSEBOOKS_", apply: "docker compose up -d", update: "docker compose pull && docker compose up -d",
      restartWeb: "docker compose restart finance-web", signInLink: "docker compose exec finance-api python -m finance login code", authentikSecret: "data/secrets/web/authentik_client_secret, beside compose.yaml" }
  : { logs: "scripts/finance-compose.sh logs finance-api", settings: "deploy/finance.env", where: "in the project folder", prefix: "FINANCE_", apply: "scripts/deploy.sh", update: "git pull && scripts/deploy.sh",
      restartWeb: "scripts/finance-compose.sh restart finance-web", signInLink: "scripts/finance login code", authentikSecret: "the file that AUTHENTIK_CLIENT_SECRET_PATH in deploy/finance.env names" }

const names = images ? { address: "ADDRESS", port: "PORT", hosts: "HOSTS", auth: "AUTH" } : { address: "WEB_ADDRESS", port: "WEB_PORT", hosts: "ALLOWED_HOSTS", auth: "AUTH" }

/** One line for the settings file. */
export const setting = (name: keyof typeof names, value: string) => `${install.prefix}${names[name]}=${value}`

/** Only ready-made images know their version. */
export const version = process.env.HOUSEBOOKS_VERSION || null

export const SOURCE_URL = "https://github.com/constantinchik/housebooks"
