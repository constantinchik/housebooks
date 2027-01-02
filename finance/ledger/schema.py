"""The ledger schema on Postgres.

Version 13 is the baseline: the SQLite ledger at schema 13 (finance/schema_v13.py) translated
table for table, so the cutover copy is a plain row copy. Later changes are numbered
migrations appended to MIGRATIONS; each runs once, in its own transaction, and is recorded in
schema_migrations.

Lift-and-shift choices (docs/household.md): dates stay ISO text and JSON
stays text, as the code compares and parses them that way; integers are BIGINT; SQLite
"INTEGER PRIMARY KEY" row ids become identity columns; triggers keep their exact messages.
"""

from finance.sorting.categories import DEFAULTS as CATEGORY_DEFAULTS

BASELINE_VERSION = 13

_ABORT = """
CREATE FUNCTION finance_abort() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION '%', TG_ARGV[0] USING ERRCODE = 'integrity_constraint_violation'; END $$;
"""


def _immutable(table, message, events=('UPDATE', 'DELETE')):
    return '\n'.join(
        f"CREATE TRIGGER immutable_{table}_{event} BEFORE {event} ON {table} FOR EACH ROW "
        f"EXECUTE FUNCTION finance_abort('{message}');" for event in events)


def _account_check(name, table, condition, message):
    """A BEFORE INSERT check whose condition needs a subquery (Postgres trigger WHEN can't)."""
    return f"""
CREATE FUNCTION {name}() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF {condition} THEN RAISE EXCEPTION '{message}' USING ERRCODE = 'integrity_constraint_violation'; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER {name} BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION {name}();
"""


BASELINE = _ABORT + """
CREATE TABLE schema_migrations(version BIGINT PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE accounts(id TEXT PRIMARY KEY, institution TEXT NOT NULL, name TEXT NOT NULL, namespace TEXT NOT NULL UNIQUE);
CREATE TABLE entity_ids(id TEXT PRIMARY KEY, entity TEXT NOT NULL CHECK(entity IN ('transactions','records','items','links')));
CREATE TABLE aliases(entity TEXT NOT NULL, scope TEXT NOT NULL, original_id TEXT NOT NULL,
 public_id TEXT NOT NULL REFERENCES entity_ids(id), PRIMARY KEY(entity,scope,original_id));
CREATE TABLE transactions(
 id TEXT PRIMARY KEY REFERENCES entity_ids(id), account_id TEXT NOT NULL REFERENCES accounts(id),
 position BIGINT NOT NULL, date TEXT NOT NULL, processed_date TEXT, description TEXT NOT NULL,
 amount_minor BIGINT NOT NULL, amount_text TEXT NOT NULL,
 currency TEXT NOT NULL, kind TEXT NOT NULL, accepted_category TEXT, status TEXT, namespace TEXT,
 raw_json TEXT NOT NULL, present_json TEXT NOT NULL, extra_json TEXT NOT NULL, input_hash TEXT NOT NULL, reviewed BIGINT NOT NULL);
CREATE TABLE records(
 id TEXT PRIMARY KEY REFERENCES entity_ids(id), position BIGINT NOT NULL, date TEXT,
 amount_minor BIGINT, amount_text TEXT,
 currency TEXT, merchant TEXT, reference TEXT, kind TEXT NOT NULL, status TEXT, purpose TEXT,
 source_json TEXT, superseded_by TEXT REFERENCES records(id) DEFERRABLE INITIALLY DEFERRED,
 present_json TEXT NOT NULL, extra_json TEXT NOT NULL, input_hash TEXT NOT NULL, reviewed BIGINT NOT NULL);
CREATE TABLE items(
 id TEXT PRIMARY KEY REFERENCES entity_ids(id), position BIGINT NOT NULL, name TEXT NOT NULL,
 description TEXT, quantity BIGINT NOT NULL CHECK(quantity>0), category TEXT,
 record_id TEXT NOT NULL REFERENCES records(id), present_json TEXT NOT NULL, extra_json TEXT NOT NULL,
 input_hash TEXT NOT NULL, reviewed BIGINT NOT NULL);
CREATE TABLE item_records(item_id TEXT NOT NULL REFERENCES items(id), ordinal BIGINT NOT NULL,
 record_id TEXT NOT NULL REFERENCES records(id), PRIMARY KEY(item_id,ordinal));
CREATE TABLE record_inventory(record_id TEXT NOT NULL REFERENCES records(id), ordinal BIGINT NOT NULL,
 payload_json TEXT NOT NULL, PRIMARY KEY(record_id,ordinal));
CREATE TABLE links(
 id TEXT PRIMARY KEY REFERENCES entity_ids(id), position BIGINT NOT NULL,
 transaction_id TEXT NOT NULL REFERENCES transactions(id), record_id TEXT NOT NULL REFERENCES records(id),
 status TEXT, evidence_json TEXT, present_json TEXT NOT NULL, extra_json TEXT NOT NULL, input_hash TEXT NOT NULL, reviewed BIGINT NOT NULL);
CREATE INDEX link_pair ON links(transaction_id,record_id);
CREATE TABLE transaction_provenance(transaction_id TEXT NOT NULL REFERENCES transactions(id), ordinal BIGINT NOT NULL,
 source_sha256 TEXT, row_number BIGINT, occurrence BIGINT, row_hash TEXT, payload_json TEXT NOT NULL,
 PRIMARY KEY(transaction_id,ordinal));
CREATE TABLE sources(id BIGINT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), kind TEXT NOT NULL,
 period TEXT NOT NULL, filename TEXT NOT NULL, sha256 TEXT NOT NULL, archive_path TEXT NOT NULL,
 metadata_json TEXT NOT NULL, UNIQUE(account_id,kind,period,filename), UNIQUE(account_id,kind,period,sha256));
CREATE TABLE source_files(source_id BIGINT NOT NULL REFERENCES sources(id), filename TEXT NOT NULL, archive_path TEXT NOT NULL,
 PRIMARY KEY(source_id,filename));
CREATE TABLE transaction_sources(transaction_id TEXT NOT NULL REFERENCES transactions(id), source_id BIGINT NOT NULL REFERENCES sources(id),
 row_number BIGINT NOT NULL, row_hash TEXT NOT NULL, occurrence BIGINT NOT NULL,
 PRIMARY KEY(source_id,row_number));
CREATE TABLE record_sources(record_id TEXT NOT NULL REFERENCES records(id), source_id BIGINT NOT NULL REFERENCES sources(id),
 PRIMARY KEY(record_id,source_id));
CREATE TABLE imports(id BIGINT PRIMARY KEY, identity TEXT NOT NULL UNIQUE, sha256 TEXT NOT NULL,
 kind TEXT NOT NULL, account_id TEXT REFERENCES accounts(id), source_id BIGINT REFERENCES sources(id), metadata_json TEXT NOT NULL);
CREATE TABLE corrections(id BIGINT PRIMARY KEY, public_id TEXT NOT NULL REFERENCES entity_ids(id), field TEXT NOT NULL,
 old_json TEXT NOT NULL, value_json TEXT NOT NULL, reason TEXT NOT NULL, origin TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE ledger_meta(key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE ledger_settings(key TEXT PRIMARY KEY, value_json TEXT NOT NULL);
CREATE TABLE monthly_extras(month TEXT NOT NULL, currency TEXT NOT NULL, extra_json TEXT NOT NULL, PRIMARY KEY(month,currency));
CREATE TABLE review_queue(ordinal BIGINT PRIMARY KEY, record_id TEXT REFERENCES records(id), payload_json TEXT NOT NULL);
CREATE VIEW monthly_transactions AS
 SELECT substr(date,1,7) AS month,currency,kind,accepted_category,amount_minor FROM transactions;
CREATE TRIGGER immutable_raw BEFORE UPDATE OF raw_json ON transactions FOR EACH ROW
 WHEN (NEW.raw_json IS DISTINCT FROM OLD.raw_json) EXECUTE FUNCTION finance_abort('Raw statement rows are immutable');
CREATE TRIGGER immutable_transaction_delete BEFORE DELETE ON transactions FOR EACH ROW EXECUTE FUNCTION finance_abort('Raw statement rows are immutable');
CREATE TRIGGER immutable_record_delete BEFORE DELETE ON records FOR EACH ROW EXECUTE FUNCTION finance_abort('Source evidence is immutable');
CREATE TRIGGER immutable_record_source BEFORE UPDATE OF source_json ON records FOR EACH ROW
 WHEN (NEW.source_json IS DISTINCT FROM OLD.source_json) EXECUTE FUNCTION finance_abort('Source evidence is immutable');
""" + '\n'.join(_immutable(t, 'Immutable provenance') for t in (
    'transaction_provenance', 'transaction_sources', 'record_sources', 'record_inventory', 'sources', 'source_files', 'imports', 'corrections')) + """
CREATE TABLE statement_documents(
 source_id BIGINT PRIMARY KEY REFERENCES sources(id), account_id TEXT NOT NULL REFERENCES accounts(id),
 format TEXT NOT NULL, period_start TEXT NOT NULL, period_end TEXT NOT NULL,
 logical_hash TEXT NOT NULL, controls_json TEXT NOT NULL, parser_version TEXT NOT NULL);
CREATE INDEX statement_logical ON statement_documents(account_id,format,logical_hash);
CREATE TABLE statement_pairs(card_source_id BIGINT PRIMARY KEY REFERENCES statement_documents(source_id),
 wallet_source_id BIGINT NOT NULL REFERENCES statement_documents(source_id), control_json TEXT NOT NULL);
CREATE TABLE asset_events(
 id TEXT PRIMARY KEY, account_id TEXT NOT NULL REFERENCES accounts(id), symbol TEXT NOT NULL CHECK(symbol IN ('BTC','ETH')),
 date TEXT NOT NULL, timestamp TEXT, kind TEXT NOT NULL CHECK(kind IN ('reward','trade','transfer')),
 quantity_units BIGINT NOT NULL, precision BIGINT NOT NULL CHECK(precision=8),
 quantity_text TEXT NOT NULL, origin TEXT NOT NULL, evidence_json TEXT NOT NULL,
 UNIQUE(account_id,symbol,origin));
CREATE TABLE statement_rows(
 source_id BIGINT NOT NULL REFERENCES statement_documents(source_id), row_key TEXT NOT NULL,
 account_id TEXT NOT NULL REFERENCES accounts(id), transaction_id TEXT REFERENCES transactions(id),
 asset_event_id TEXT REFERENCES asset_events(id), fact_hash TEXT NOT NULL, raw_json TEXT NOT NULL,
 CHECK(num_nonnulls(transaction_id, asset_event_id)=1), PRIMARY KEY(source_id,row_key));
CREATE INDEX statement_fact ON statement_rows(account_id,fact_hash);
CREATE TABLE asset_balances(
 source_id BIGINT NOT NULL REFERENCES statement_documents(source_id), account_id TEXT NOT NULL REFERENCES accounts(id),
 symbol TEXT NOT NULL CHECK(symbol IN ('BTC','ETH')), opening_units BIGINT NOT NULL,
 debit_units BIGINT NOT NULL, credit_units BIGINT NOT NULL, closing_units BIGINT NOT NULL,
 evidence_json TEXT NOT NULL, PRIMARY KEY(source_id,symbol));
CREATE TABLE statement_dispositions(
 id BIGINT PRIMARY KEY, plan_hash TEXT NOT NULL, document_key TEXT NOT NULL, path TEXT NOT NULL,
 source_sha256 TEXT, source_id BIGINT REFERENCES sources(id), account_id TEXT,
 disposition TEXT NOT NULL CHECK(disposition IN ('validated','applied','already-applied','zero-activity','rejected')),
 reason TEXT NOT NULL, details_json TEXT NOT NULL, created_at TEXT NOT NULL);
""" + '\n'.join(_immutable(t, 'Immutable statement provenance') for t in (
    'statement_documents', 'statement_pairs', 'asset_events', 'statement_rows', 'asset_balances', 'statement_dispositions')) + \
    _account_check('source_account_match', 'transaction_sources',
                   '(SELECT account_id FROM transactions WHERE id=NEW.transaction_id) <> (SELECT account_id FROM sources WHERE id=NEW.source_id)',
                   'Source belongs to another account') + \
    _account_check('statement_account_match', 'statement_rows',
                   'NEW.transaction_id IS NOT NULL AND (SELECT account_id FROM transactions WHERE id=NEW.transaction_id) <> NEW.account_id',
                   'Statement row account mismatch') + \
    _account_check('statement_source_account', 'statement_documents',
                   '(SELECT account_id FROM sources WHERE id=NEW.source_id) <> NEW.account_id', 'Statement source account mismatch') + \
    _account_check('statement_row_source_account', 'statement_rows',
                   '(SELECT account_id FROM statement_documents WHERE source_id=NEW.source_id) <> NEW.account_id',
                   'Statement row source account mismatch') + \
    _account_check('statement_asset_account', 'statement_rows',
                   'NEW.asset_event_id IS NOT NULL AND (SELECT account_id FROM asset_events WHERE id=NEW.asset_event_id) <> NEW.account_id',
                   'Statement asset account mismatch') + \
    _account_check('statement_balance_account', 'asset_balances',
                   '(SELECT account_id FROM statement_documents WHERE source_id=NEW.source_id) <> NEW.account_id',
                   'Statement balance account mismatch') + """
CREATE TABLE groups(
 id TEXT PRIMARY KEY CHECK(id ~ '^G[0-9]{4}'),
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 80),
 description TEXT, color TEXT, start_date TEXT, end_date TEXT,
 archived BIGINT NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
 created_at TEXT NOT NULL, emoji TEXT);
CREATE UNIQUE INDEX groups_name_nocase ON groups(lower(name));
CREATE TABLE group_transactions(
 group_id TEXT NOT NULL REFERENCES groups(id), transaction_id TEXT NOT NULL REFERENCES transactions(id),
 added_at TEXT NOT NULL, PRIMARY KEY(group_id, transaction_id));
CREATE INDEX group_transactions_by_transaction ON group_transactions(transaction_id);
CREATE TABLE group_events(
 id BIGINT PRIMARY KEY, group_id TEXT NOT NULL REFERENCES groups(id), action TEXT NOT NULL,
 payload_json TEXT NOT NULL, created_at TEXT NOT NULL);
""" + _immutable('group_events', 'Immutable group history') + """
CREATE TRIGGER no_group_delete BEFORE DELETE ON groups FOR EACH ROW EXECUTE FUNCTION finance_abort('Archive groups instead of deleting them');
CREATE TABLE people(
 id TEXT PRIMARY KEY CHECK(id ~ '^P[0-9]{4}'),
 display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 60),
 authentik_sub TEXT UNIQUE,
 created_at TEXT NOT NULL);
CREATE TABLE account_owners(
 account_id TEXT NOT NULL REFERENCES accounts(id), person_id TEXT NOT NULL REFERENCES people(id),
 share_bp BIGINT NOT NULL CHECK(share_bp BETWEEN 1 AND 10000), PRIMARY KEY(account_id, person_id));
CREATE TABLE access_grants(
 viewer_id TEXT NOT NULL REFERENCES people(id), subject_id TEXT NOT NULL REFERENCES people(id),
 level TEXT NOT NULL CHECK(level IN ('view','edit')), created_at TEXT NOT NULL,
 PRIMARY KEY(viewer_id, subject_id), CHECK(viewer_id <> subject_id));
CREATE TABLE account_plans(
 account_id TEXT PRIMARY KEY REFERENCES accounts(id),
 plan TEXT NOT NULL CHECK(plan IN ('TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG', 'CASH', 'CRYPTO', 'CARD', 'EQUITY')),
 opened_on TEXT, first_fhsa_year BIGINT, employer TEXT, match_cap_minor BIGINT, holding_name TEXT);
CREATE TABLE room_baselines(
 id BIGINT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id),
 plan TEXT NOT NULL CHECK(plan IN ('TFSA','FHSA','RRSP')), tax_year BIGINT NOT NULL,
 as_of TEXT NOT NULL, amount_minor BIGINT NOT NULL,
 source TEXT NOT NULL CHECK(source IN ('cra_my_account','noa','manual')), note TEXT, created_at TEXT NOT NULL);
CREATE TABLE account_flows(
 id TEXT PRIMARY KEY CHECK(id ~ '^F[0-9]{4}'),
 account_id TEXT NOT NULL REFERENCES accounts(id), from_account_id TEXT REFERENCES accounts(id),
 date TEXT NOT NULL, amount_minor BIGINT NOT NULL CHECK(amount_minor > 0),
 kind TEXT NOT NULL CHECK(kind IN ('contribution','withdrawal','transfer_in','transfer_out','purchase')),
 payer TEXT NOT NULL CHECK(payer IN ('member','employer','self')),
 tax_year BIGINT, confirmed BIGINT NOT NULL DEFAULT 0 CHECK(confirmed IN (0,1)),
 origin TEXT NOT NULL, note TEXT, evidence_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL,
 removed BIGINT NOT NULL DEFAULT 0 CHECK(removed IN (0,1)),
 UNIQUE(account_id, origin));
CREATE INDEX account_flows_by_account ON account_flows(account_id, date);
CREATE TABLE value_snapshots(
 account_id TEXT NOT NULL REFERENCES accounts(id), as_of TEXT NOT NULL, symbol TEXT NOT NULL DEFAULT '',
 value_minor BIGINT NOT NULL, units_text TEXT, unit_price_text TEXT,
 origin TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(account_id, as_of, symbol));
CREATE TABLE asset_openings(
 person_id TEXT NOT NULL REFERENCES people(id), account_id TEXT NOT NULL REFERENCES accounts(id),
 symbol TEXT NOT NULL CHECK(symbol IN ('BTC','ETH')), as_of TEXT NOT NULL,
 units BIGINT NOT NULL CHECK(units >= 0), cost_minor BIGINT NOT NULL CHECK(cost_minor >= 0),
 evidence_json TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(account_id, symbol));
CREATE TABLE quotes(
 symbol TEXT PRIMARY KEY, price_micros BIGINT NOT NULL CHECK(price_micros > 0), currency TEXT NOT NULL,
 fetched_at TEXT NOT NULL, source TEXT NOT NULL);
CREATE TABLE prices(
 symbol TEXT NOT NULL, date TEXT NOT NULL, close_micros BIGINT NOT NULL CHECK(close_micros > 0),
 currency TEXT NOT NULL, source TEXT NOT NULL, PRIMARY KEY(symbol, date));
CREATE TABLE actions(
 id TEXT PRIMARY KEY CHECK(id ~ '^A[0-9]{4}'), person_id TEXT NOT NULL REFERENCES people(id),
 due_date TEXT, due_label TEXT, title TEXT NOT NULL CHECK(length(trim(title)) BETWEEN 1 AND 160),
 state TEXT NOT NULL CHECK(state IN ('open','done','removed')), done_at TEXT,
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE wealth_events(
 id BIGINT PRIMARY KEY, person_id TEXT, entity TEXT NOT NULL, entity_id TEXT, action TEXT NOT NULL,
 payload_json TEXT NOT NULL, created_at TEXT NOT NULL);
""" + _immutable('wealth_events', 'Immutable wealth history') + '\n' + _immutable('room_baselines', 'Add a newer baseline instead') + """
CREATE TABLE manual_values(
 person_id TEXT NOT NULL REFERENCES people(id), key TEXT NOT NULL CHECK(key IN ('cash_on_hand_usd','cash_on_hand_cad','emergency_target','employer_equity')),
 value_json TEXT NOT NULL, as_of TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(person_id, key));
CREATE TABLE person_settings(
 person_id TEXT NOT NULL REFERENCES people(id),
 key TEXT NOT NULL CHECK(key IN ('timezone','employer_name','equity_plan_name','equity_target_bp')),
 value TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(person_id, key));
CREATE INDEX statement_rows_by_transaction ON statement_rows(transaction_id);
CREATE INDEX statement_rows_by_asset_event ON statement_rows(asset_event_id);
CREATE INDEX transaction_sources_by_transaction ON transaction_sources(transaction_id);
CREATE INDEX transactions_by_account_date ON transactions(account_id, date);
CREATE INDEX asset_events_by_account_symbol_date ON asset_events(account_id, symbol, date);
CREATE TABLE credit_limits(
 account_id TEXT NOT NULL REFERENCES accounts(id),
 effective_from TEXT NOT NULL CHECK(effective_from ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
 limit_minor BIGINT NOT NULL CHECK(limit_minor > 0),
 currency TEXT NOT NULL DEFAULT 'CAD',
 updated_at TEXT NOT NULL,
 PRIMARY KEY(account_id, effective_from));
CREATE TABLE statement_waivers(
 account_id TEXT NOT NULL REFERENCES accounts(id),
 period TEXT NOT NULL CHECK(period ~ '^[0-9]{4}-[0-1][0-9]$'),
 reason TEXT NOT NULL CHECK(reason IN ('no_activity','unavailable','other')),
 note TEXT, created_at TEXT NOT NULL,
 PRIMARY KEY(account_id, period));
CREATE TABLE transaction_names(
 transaction_id TEXT PRIMARY KEY REFERENCES transactions(id),
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
 updated_at TEXT NOT NULL);
CREATE TABLE merchant_names(
 merchant_key TEXT PRIMARY KEY,
 name TEXT NOT NULL CHECK(length(name) BETWEEN 1 AND 120),
 updated_at TEXT NOT NULL);
CREATE TABLE name_events(
 id BIGINT PRIMARY KEY,
 target TEXT NOT NULL CHECK(target IN ('transaction','merchant')),
 target_id TEXT NOT NULL, old_name TEXT, new_name TEXT, reason TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE travel_bookings(
 booking_key TEXT PRIMARY KEY, record_id TEXT NOT NULL UNIQUE REFERENCES records(id),
 destination TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT,
 group_id TEXT REFERENCES groups(id));
CREATE TABLE inventory_photos(
 item_id TEXT PRIMARY KEY REFERENCES items(id), sha256 TEXT NOT NULL,
 extension TEXT NOT NULL CHECK(extension IN ('jpg', 'png', 'webp')),
 source_url TEXT NOT NULL);
CREATE TABLE account_balances(
 account_id TEXT NOT NULL REFERENCES accounts(id), as_of TEXT NOT NULL,
 currency TEXT NOT NULL CHECK(currency IN ('CAD','USD')),
 amount_minor BIGINT NOT NULL,
 note TEXT, created_at TEXT NOT NULL, PRIMARY KEY(account_id, as_of, currency));
""" + "{SEED}"

_SEED = """INSERT INTO people(id, display_name, created_at) VALUES('P0001', 'Owner', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'));
"""
BASELINE = BASELINE.replace("{SEED}", _SEED)
SCHEMA_ONLY = None  # set below, after row-id triggers are added

# (version, SQL) applied in order after the baseline. Never edit one that has shipped.
def _policies(rules):
    """Enable row-level security with one read policy per table (rules: {table: USING expression})."""
    return ''.join(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;\nCREATE POLICY visible ON {t} FOR SELECT USING ({using});\n"
                   for t, using in rules.items())


ACCOUNTS = 'account_id IN (SELECT finance_accounts())'
PEOPLE = 'person_id IN (SELECT finance_people())'

# Schema 14 (Slice 2): every row has an owner and the web role sees only its viewer's rows.
# The web sets finance.subject (Authentik sub) per transaction; finance_viewer() maps it to a
# person. finance_api owns the tables, so policies never apply to it (it checks edit rights in
# code). Tables without a policy below either stay global (quotes, prices, schema_migrations)
# or are closed to the web (RLS on, no policy).
MIGRATION_14 = """
ALTER TABLE groups ADD COLUMN person_id TEXT REFERENCES people(id);
UPDATE groups SET person_id = 'P0001';
ALTER TABLE groups ALTER COLUMN person_id SET NOT NULL;
DROP INDEX groups_name_nocase;
CREATE UNIQUE INDEX groups_name_nocase ON groups(person_id, lower(name));

ALTER TABLE merchant_names ADD COLUMN person_id TEXT REFERENCES people(id);
UPDATE merchant_names SET person_id = 'P0001';
ALTER TABLE merchant_names ALTER COLUMN person_id SET NOT NULL;
ALTER TABLE merchant_names DROP CONSTRAINT merchant_names_pkey;
ALTER TABLE merchant_names ADD PRIMARY KEY (person_id, merchant_key);

ALTER TABLE name_events ADD COLUMN person_id TEXT REFERENCES people(id);
UPDATE name_events SET person_id = 'P0001';
ALTER TABLE name_events ALTER COLUMN person_id SET NOT NULL;

CREATE FUNCTION finance_viewer() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT CASE WHEN current_setting('finance.person', true) = 'first' THEN (SELECT min(id) FROM people)
              ELSE (SELECT id FROM people WHERE authentik_sub = NULLIF(current_setting('finance.subject', true), '')) END
$$;
CREATE FUNCTION finance_people() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT finance_viewer() WHERE finance_viewer() IS NOT NULL
  UNION SELECT subject_id FROM access_grants WHERE viewer_id = finance_viewer()
$$;
CREATE FUNCTION finance_accounts() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT DISTINCT account_id FROM account_owners WHERE person_id IN (SELECT finance_people())
$$;
ALTER VIEW monthly_transactions SET (security_invoker = true);
""" + _policies({
    'people': 'id IN (SELECT finance_people())',
    'access_grants': 'viewer_id = finance_viewer() OR subject_id IN (SELECT finance_people())',
    'accounts': 'id IN (SELECT finance_accounts())',
    'account_owners': ACCOUNTS, 'account_plans': ACCOUNTS, 'account_flows': ACCOUNTS, 'value_snapshots': ACCOUNTS,
    'account_balances': ACCOUNTS, 'credit_limits': ACCOUNTS, 'statement_waivers': ACCOUNTS, 'asset_openings': ACCOUNTS,
    'transactions': ACCOUNTS, 'sources': ACCOUNTS, 'statement_documents': ACCOUNTS, 'statement_rows': ACCOUNTS,
    'asset_events': ACCOUNTS, 'asset_balances': ACCOUNTS, 'imports': ACCOUNTS, 'statement_dispositions': ACCOUNTS,
    'statement_pairs': 'card_source_id IN (SELECT source_id FROM statement_documents)',
    'source_files': 'source_id IN (SELECT id FROM sources)',
    'transaction_sources': 'transaction_id IN (SELECT id FROM transactions)',
    'transaction_provenance': 'transaction_id IN (SELECT id FROM transactions)',
    'transaction_names': 'transaction_id IN (SELECT id FROM transactions)',
    'links': 'transaction_id IN (SELECT id FROM transactions)',
    'record_sources': 'source_id IN (SELECT id FROM sources)',
    'records': 'id IN (SELECT record_id FROM links) OR id IN (SELECT record_id FROM record_sources)',
    'items': 'record_id IN (SELECT id FROM records)',
    'item_records': 'item_id IN (SELECT id FROM items)',
    'record_inventory': 'record_id IN (SELECT id FROM records)',
    'inventory_photos': 'item_id IN (SELECT id FROM items)',
    'travel_bookings': 'record_id IN (SELECT id FROM records)',
    'review_queue': 'record_id IN (SELECT id FROM records)',
    'corrections': ('public_id IN (SELECT id FROM transactions) OR public_id IN (SELECT id FROM records)'
                    ' OR public_id IN (SELECT id FROM items) OR public_id IN (SELECT id FROM links)'),
    'groups': PEOPLE, 'group_events': 'group_id IN (SELECT id FROM groups)',
    'group_transactions': 'group_id IN (SELECT id FROM groups) AND transaction_id IN (SELECT id FROM transactions)',
    'merchant_names': PEOPLE, 'name_events': PEOPLE,
    'person_settings': PEOPLE, 'actions': PEOPLE, 'manual_values': PEOPLE, 'room_baselines': PEOPLE,
    'wealth_events': PEOPLE,
}) + ''.join(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY;\n" for t in (
    'entity_ids', 'aliases', 'ledger_meta', 'ledger_settings', 'monthly_extras')) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO finance_web;
  END IF;
END $$;
"""

# Schema 15 (Slice 3): manually entered holdings — any number, any issuer (employer RSUs, other
# private shares). The single `employer_equity` hand-entered value becomes the first holding.
MIGRATION_15 = """
CREATE TABLE holdings(
 id TEXT PRIMARY KEY CHECK(id ~ '^H[0-9]{4}'),
 person_id TEXT NOT NULL REFERENCES people(id),
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 80),
 issuer TEXT CHECK(issuer IS NULL OR length(issuer) <= 80),
 held_at TEXT CHECK(held_at IS NULL OR length(held_at) <= 80),
 currency TEXT NOT NULL DEFAULT 'CAD' CHECK(currency IN ('CAD','USD')),
 liquid BIGINT NOT NULL DEFAULT 0 CHECK(liquid IN (0,1)),
 vested_minor BIGINT NOT NULL DEFAULT 0 CHECK(vested_minor >= 0),
 unvested_gross_minor BIGINT NOT NULL DEFAULT 0 CHECK(unvested_gross_minor >= 0),
 tax_rate_bp BIGINT NOT NULL DEFAULT 0 CHECK(tax_rate_bp BETWEEN 0 AND 10000),
 as_of TEXT NOT NULL CHECK(as_of ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
 next_event TEXT CHECK(next_event IS NULL OR length(next_event) <= 40),
 archived BIGINT NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
 created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX holdings_by_person ON holdings(person_id);
INSERT INTO holdings(id, person_id, name, issuer, held_at, vested_minor, unvested_gross_minor, tax_rate_bp, as_of, next_event, created_at, updated_at)
SELECT 'H' || lpad((row_number() OVER (ORDER BY m.person_id))::text, 4, '0'), m.person_id,
       COALESCE((SELECT value FROM person_settings s WHERE s.person_id = m.person_id AND s.key = 'employer_name'), 'Employer equity'),
       (SELECT value FROM person_settings s WHERE s.person_id = m.person_id AND s.key = 'employer_name'),
       (SELECT value FROM person_settings s WHERE s.person_id = m.person_id AND s.key = 'equity_plan_name'),
       (m.value_json::jsonb->>'vested_minor')::bigint, (m.value_json::jsonb->>'unvested_gross_minor')::bigint,
       (m.value_json::jsonb->>'tax_rate_bp')::bigint, m.as_of, m.value_json::jsonb->>'next_tender', m.updated_at, m.updated_at
FROM manual_values m WHERE m.key = 'employer_equity';
DELETE FROM manual_values WHERE key = 'employer_equity';
""" + _policies({'holdings': PEOPLE}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON holdings TO finance_web;
  END IF;
END $$;
"""

# Schema 16 (Slice 3): each person's categorization rules (the known-transactions document,
# previously one private JSON file for everyone) live in the ledger, validated on every write.
MIGRATION_16 = """
CREATE TABLE rule_sets(
 person_id TEXT PRIMARY KEY REFERENCES people(id),
 document_json TEXT NOT NULL,
 updated_at TEXT NOT NULL);
""" + _policies({'rule_sets': PEOPLE}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON rule_sets TO finance_web;
  END IF;
END $$;
"""

# Schema 17 (Slice 3): how each account looks and when statements are due, edited in the app
# (previously the private accounts.json). Image paths are relative to the private folder.
MIGRATION_17 = """
CREATE TABLE account_settings(
 account_id TEXT PRIMARY KEY REFERENCES accounts(id),
 display_name TEXT CHECK(display_name IS NULL OR length(trim(display_name)) BETWEEN 1 AND 80),
 type TEXT CHECK(type IS NULL OR type IN ('chequing','savings','credit_card','prepaid_card','wallet','investment','other')),
 logo TEXT, logo_dark TEXT, card_art TEXT,
 color TEXT CHECK(color IS NULL OR color ~ '^#[0-9a-fA-F]{3,8}$'),
 sort_order BIGINT,
 online_banking TEXT CHECK(online_banking IS NULL OR online_banking ~ '^https://'),
 statements_from TEXT CHECK(statements_from IS NULL OR statements_from ~ '^[0-9]{4}-(0[1-9]|1[0-2])$'),
 statement_every BIGINT CHECK(statement_every IS NULL OR statement_every IN (1,2,3,4,6,12)),
 archived BIGINT NOT NULL DEFAULT 0 CHECK(archived IN (0,1)),
 updated_at TEXT NOT NULL);
""" + _policies({'account_settings': ACCOUNTS}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON account_settings TO finance_web;
  END IF;
END $$;
"""

# Preserve bank plans and promote the cash accounts created by the old cash-on-hand form.
MIGRATION_18 = """
ALTER TABLE account_plans DROP CONSTRAINT account_plans_plan_check;
ALTER TABLE account_plans ADD CONSTRAINT account_plans_plan_check
 CHECK(plan IN ('TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG', 'CASH', 'CASH_ON_HAND', 'CRYPTO', 'CARD', 'EQUITY'));
UPDATE account_plans p SET plan = 'CASH_ON_HAND'
 WHERE p.plan = 'CASH' AND p.account_id ~ '^cash-on-hand-(cad|usd)-p[0-9]{4,}$'
 AND EXISTS (SELECT 1 FROM accounts a WHERE a.id = p.account_id AND a.institution = 'cash');
"""

# Prepaid cards become their own kind: only credit cards (CARD) have limits and utilization. Cards set to show as
# prepaid move over; the card kind now decides how a card is shown, so the card values of "type" are cleared.
MIGRATION_19 = """
ALTER TABLE account_plans DROP CONSTRAINT account_plans_plan_check;
ALTER TABLE account_plans ADD CONSTRAINT account_plans_plan_check
 CHECK(plan IN ('TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG', 'CASH', 'CASH_ON_HAND', 'CRYPTO', 'CARD', 'PREPAID_CARD', 'EQUITY'));
UPDATE account_plans p SET plan = 'PREPAID_CARD'
 WHERE p.plan = 'CARD' AND EXISTS (SELECT 1 FROM account_settings s WHERE s.account_id = p.account_id AND s.type = 'prepaid_card');
UPDATE account_settings s SET type = NULL
 WHERE s.type IN ('credit_card', 'prepaid_card')
 AND EXISTS (SELECT 1 FROM account_plans p WHERE p.account_id = s.account_id AND p.plan IN ('CARD', 'PREPAID_CARD'));
"""

# One person at a time: a grant lets the viewer switch to someone else's data; it no longer mixes both
# people's rows on every page. finance.view is a person id or 'household' (everyone visible); anything
# else, or a person without a grant, means the viewer. People and grants stay listed for the switcher.
MIGRATION_20 = """
CREATE FUNCTION finance_granted() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT finance_viewer() WHERE finance_viewer() IS NOT NULL
  UNION SELECT subject_id FROM access_grants WHERE viewer_id = finance_viewer()
$$;
CREATE OR REPLACE FUNCTION finance_people() RETURNS SETOF text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  WITH granted(id) AS (SELECT finance_granted())
  SELECT id FROM granted WHERE current_setting('finance.view', true) = 'household'
     OR id = COALESCE((SELECT g.id FROM granted g WHERE g.id = current_setting('finance.view', true)), finance_viewer())
$$;
ALTER POLICY visible ON people USING (id IN (SELECT finance_granted()));
ALTER POLICY visible ON access_grants USING (viewer_id = finance_viewer() OR subject_id IN (SELECT finance_granted()));
"""

# Slices 6-8: the admin's switches per person (off for everyone new), asking to join, uploaded statements,
# remembered CSV columns, Google connections and secrets. Secrets are encrypted and never granted to the web role.
MIGRATION_21 = """
ALTER TABLE people ADD COLUMN username TEXT;
ALTER TABLE people ADD COLUMN is_admin BIGINT NOT NULL DEFAULT 0 CHECK(is_admin IN (0,1));
ALTER TABLE people ADD COLUMN active BIGINT NOT NULL DEFAULT 1 CHECK(active IN (0,1));
ALTER TABLE people ADD COLUMN ai_parsing BIGINT NOT NULL DEFAULT 0 CHECK(ai_parsing IN (0,1));
ALTER TABLE people ADD COLUMN gmail_import BIGINT NOT NULL DEFAULT 0 CHECK(gmail_import IN (0,1));
UPDATE people SET is_admin = 1, ai_parsing = 1, gmail_import = 1 WHERE id = 'P0001';

CREATE TABLE join_requests(
 subject TEXT PRIMARY KEY CHECK(length(subject) BETWEEN 1 AND 128),
 username TEXT, display_name TEXT NOT NULL CHECK(length(trim(display_name)) BETWEEN 1 AND 60),
 state TEXT NOT NULL DEFAULT 'waiting' CHECK(state IN ('waiting','dismissed')), created_at TEXT NOT NULL);
CREATE TABLE statement_uploads(
 id BIGINT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id), account_id TEXT NOT NULL REFERENCES accounts(id),
 filename TEXT NOT NULL, media TEXT NOT NULL CHECK(media IN ('pdf','csv')), sha256 TEXT NOT NULL, size BIGINT NOT NULL, path TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('ready','needs_columns','unreadable','problem','imported','dismissed')),
 format TEXT, reason TEXT, detail_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX statement_uploads_by_account ON statement_uploads(account_id);
CREATE TABLE csv_columns(
 account_id TEXT PRIMARY KEY REFERENCES accounts(id), columns_json TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE google_connections(
 person_id TEXT PRIMARY KEY REFERENCES people(id), email TEXT NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('connected','expired')), run_requested BIGINT NOT NULL DEFAULT 0,
 connected_at TEXT NOT NULL, last_run_at TEXT, last_result_json TEXT);
CREATE TABLE secrets(name TEXT PRIMARY KEY, ciphertext TEXT NOT NULL, updated_at TEXT NOT NULL);

ALTER TABLE account_plans DROP CONSTRAINT account_plans_plan_check;
ALTER TABLE account_plans ADD CONSTRAINT account_plans_plan_check
 CHECK(plan IN ('TFSA', 'FHSA', 'RRSP', 'GROUP_RRSP', 'NONREG', 'CASH', 'CASH_ON_HAND', 'CRYPTO', 'CARD', 'PREPAID_CARD', 'LOAN', 'EQUITY'));
-- BTC and ETH amounts are coins in units of 1e-8.
ALTER TABLE account_balances DROP CONSTRAINT account_balances_currency_check;
ALTER TABLE account_balances ADD CONSTRAINT account_balances_currency_check CHECK(currency IN ('CAD','USD','BTC','ETH'));

-- A paused person reads nothing.
CREATE OR REPLACE FUNCTION finance_viewer() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT CASE WHEN current_setting('finance.person', true) = 'first' THEN (SELECT min(id) FROM people)
              ELSE (SELECT id FROM people WHERE active = 1 AND authentik_sub = NULLIF(current_setting('finance.subject', true), '')) END
$$;
CREATE FUNCTION finance_is_admin() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT EXISTS (SELECT 1 FROM people WHERE id = finance_viewer() AND is_admin = 1)
$$;
-- What someone Authentik let in but the ledger doesn't show anything to should be told.
CREATE FUNCTION finance_sign_in_state() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT CASE WHEN finance_viewer() IS NOT NULL THEN 'member'
              WHEN EXISTS (SELECT 1 FROM people WHERE authentik_sub = NULLIF(current_setting('finance.subject', true), '')) THEN 'paused'
              ELSE COALESCE((SELECT state FROM join_requests WHERE subject = NULLIF(current_setting('finance.subject', true), '')), 'new') END
$$;
-- Names only, so people can choose whom to share with.
CREATE FUNCTION finance_directory() RETURNS TABLE(id text, display_name text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.id, p.display_name FROM people p WHERE p.active = 1 AND finance_viewer() IS NOT NULL ORDER BY p.id
$$;
-- Whether the admin has set up what Gmail import needs (yes or no, never the values).
CREATE FUNCTION finance_google_ready() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT finance_viewer() IS NOT NULL AND (SELECT COUNT(*) FROM secrets WHERE name IN ('google-client', 'typesafe-key')) = 2
$$;
-- For the People page: who exists and what they may use, never their finances.
CREATE FUNCTION finance_admin_people() RETURNS TABLE(id text, display_name text, username text, linked boolean, is_admin bigint, active bigint,
  ai_parsing bigint, gmail_import bigint, gmail_status text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.id, p.display_name, p.username, p.authentik_sub IS NOT NULL, p.is_admin, p.active, p.ai_parsing, p.gmail_import, g.status
  FROM people p LEFT JOIN google_connections g ON g.person_id = p.id WHERE finance_is_admin() ORDER BY p.active DESC, p.id
$$;
""" + _policies({
    'join_requests': 'finance_is_admin()',
    'statement_uploads': ACCOUNTS, 'csv_columns': ACCOUNTS,
    'google_connections': 'person_id = finance_viewer()',
}) + """
ALTER TABLE secrets ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON join_requests, statement_uploads, csv_columns, google_connections TO finance_web;
  END IF;
END $$;
"""

# Slice 9: the statement pipeline. An upload carries its background job and the steps shown to the person;
# questions are one per merchant nobody and nothing could place.
MIGRATION_22 = """
ALTER TABLE statement_uploads ADD COLUMN job TEXT CHECK(job IN ('queued','running'));
ALTER TABLE statement_uploads ADD COLUMN job_id TEXT;
ALTER TABLE statement_uploads ADD COLUMN job_tries BIGINT NOT NULL DEFAULT 0;
ALTER TABLE statement_uploads ADD COLUMN job_after TEXT;
ALTER TABLE statement_uploads ADD COLUMN steps_json TEXT NOT NULL DEFAULT '[]';
CREATE TABLE upload_questions(
 id BIGINT PRIMARY KEY, upload_id BIGINT NOT NULL REFERENCES statement_uploads(id), merchant_key TEXT NOT NULL,
 question TEXT NOT NULL, detail_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open','answered','skipped')),
 answer TEXT, remembered BIGINT NOT NULL DEFAULT 0 CHECK(remembered IN (0,1)), created_at TEXT NOT NULL, answered_at TEXT,
 UNIQUE(upload_id, merchant_key));
""" + _policies({'upload_questions': 'upload_id IN (SELECT id FROM statement_uploads)'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON upload_questions TO finance_web;
  END IF;
END $$;
"""

# Slice 10: an upload finds its account by itself, so it can exist before one is known. Only the last four
# digits of an account's numbers are kept ('' = its newest statement showed none).
MIGRATION_23 = """
ALTER TABLE statement_uploads ALTER COLUMN account_id DROP NOT NULL;
ALTER TABLE statement_uploads DROP CONSTRAINT statement_uploads_status_check;
ALTER TABLE statement_uploads ADD CONSTRAINT statement_uploads_status_check
 CHECK(status IN ('ready','needs_account','needs_columns','unreadable','problem','imported','dismissed') AND (account_id IS NOT NULL OR status IN ('needs_account','unreadable','problem','dismissed')));
CREATE TABLE account_numbers(
 account_id TEXT NOT NULL REFERENCES accounts(id), ending TEXT NOT NULL CHECK(ending = '' OR ending ~ '^[0-9]{4}$'), PRIMARY KEY(account_id, ending));
ALTER TABLE account_numbers ENABLE ROW LEVEL SECURITY;
DROP POLICY visible ON statement_uploads;
CREATE POLICY visible ON statement_uploads FOR SELECT USING (account_id IN (SELECT finance_accounts()) OR (account_id IS NULL AND person_id IN (SELECT finance_people())));
"""

# The Accounts page shows the last four digits, to those who see the account.
MIGRATION_24 = """
CREATE POLICY visible ON account_numbers FOR SELECT USING (account_id IN (SELECT finance_accounts()));
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON account_numbers TO finance_web;
  END IF;
END $$;
"""

# A replaced card keeps its old number: `seen` is the month of the newest statement showing each.
MIGRATION_25 = "ALTER TABLE account_numbers ADD COLUMN seen TEXT CHECK(seen ~ '^[0-9]{4}-(0[1-9]|1[0-2])$');"

# Slice 11: readable names made automatically, one per merchant and person. NULL: none could be made, the statement
# text shows. A name the person gave (merchant_names, transaction_names) wins over these.
MIGRATION_26 = """
CREATE TABLE merchant_auto_names(
 person_id TEXT NOT NULL REFERENCES people(id), merchant_key TEXT NOT NULL,
 name TEXT CHECK(name IS NULL OR length(name) BETWEEN 1 AND 120),
 source TEXT NOT NULL CHECK(source IN ('rule','ai','checked')), sure BIGINT NOT NULL DEFAULT 0 CHECK(sure IN (0,1)),
 statement_text TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY(person_id, merchant_key));
""" + _policies({'merchant_auto_names': PEOPLE}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON merchant_auto_names TO finance_web;
  END IF;
END $$;
"""

# Slice 12: the AI asked about one transaction again. held_json: what it may not replace (decided by the person,
# a rule or a hand check); result_json: the answer with its reasons, and what happened to it.
MIGRATION_27 = """
CREATE TABLE transaction_reviews(
 transaction_id TEXT PRIMARY KEY REFERENCES transactions(id), state TEXT NOT NULL CHECK(state IN ('queued','done','failed')),
 requested_at TEXT NOT NULL, finished_at TEXT, held_json TEXT NOT NULL DEFAULT '{}', result_json TEXT, error TEXT);
""" + _policies({'transaction_reviews': 'transaction_id IN (SELECT id FROM transactions)'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON transaction_reviews TO finance_web;
  END IF;
END $$;
"""

# A picture of the place (or thing) for each group: a file name under Sources/GroupPhotos/, named by its content.
MIGRATION_28 = r"ALTER TABLE groups ADD COLUMN photo TEXT CHECK(photo ~ '^[0-9a-f]{64}\.(jpg|png|webp)$');"

# Logos and colours of brands, for the whole household (Admin → Brands). A row changes a brand the app ships with
# (the empty columns keep its default) or adds one; match_json is the list of names it goes by. logo is a file name
# under Sources/BrandLogos/, named by its content.
MIGRATION_29 = r"""
CREATE TABLE brand_settings(
 id TEXT PRIMARY KEY CHECK(id ~ '^[a-z0-9][a-z0-9-]{0,59}$'), name TEXT CHECK(length(name) BETWEEN 1 AND 60),
 match_json TEXT, color TEXT CHECK(color ~ '^#[0-9a-f]{6}$'), logo TEXT CHECK(logo ~ '^[0-9a-f]{64}\.(jpg|png|webp)$'),
 hidden BIGINT NOT NULL DEFAULT 0 CHECK(hidden IN (0,1)), updated_at TEXT NOT NULL);
""" + _policies({'brand_settings': 'finance_viewer() IS NOT NULL'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON brand_settings TO finance_web;
  END IF;
END $$;
"""

# Categories move from the code into the ledger, one shared list for now (docs/categories.md). Everything that
# stored a name stores the id instead; `corrections` keeps what was written, and original_name says which category it meant.
def _quoted(text):
    return "'" + text.replace("'", "''") + "'"


MIGRATION_30 = """
CREATE TABLE category_lists(id TEXT PRIMARY KEY CHECK(id ~ '^L[0-9]{4,}$'), created_at TEXT NOT NULL);
CREATE TABLE categories(
 id TEXT PRIMARY KEY CHECK(id ~ '^C[0-9]{4,}$'), list_id TEXT NOT NULL REFERENCES category_lists(id),
 name TEXT NOT NULL CHECK(length(trim(name)) BETWEEN 1 AND 40), meaning TEXT NOT NULL CHECK(length(meaning) <= 300),
 icon TEXT NOT NULL CHECK(icon ~ '^[a-z0-9-]{1,40}$'), color BIGINT NOT NULL CHECK(color BETWEEN 1 AND 14), position BIGINT NOT NULL,
 jev BIGINT NOT NULL DEFAULT 1 CHECK(jev IN (0,1)), trips BIGINT NOT NULL DEFAULT 1 CHECK(trips IN (0,1)),
 original_name TEXT, removed_at TEXT, updated_at TEXT NOT NULL);
CREATE UNIQUE INDEX categories_name ON categories(list_id, lower(name)) WHERE removed_at IS NULL;
INSERT INTO category_lists VALUES('L0001', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"+00:00"'));
INSERT INTO categories(id,list_id,name,meaning,icon,color,position,jev,trips,original_name,updated_at)
 SELECT v.*, v.column3, l.created_at FROM category_lists l, (VALUES
""" + ',\n'.join(f"  ('{c.id}','L0001',{_quoted(c.name)},{_quoted(c.meaning)},'{c.icon}',{c.color},{i},{int(c.jev)},{int(c.trips)})" for i, c in enumerate(CATEGORY_DEFAULTS, 1)) + """
 ) AS v;
ALTER TABLE people ADD COLUMN category_list_id TEXT NOT NULL DEFAULT 'L0001' REFERENCES category_lists(id);

UPDATE transactions SET accepted_category = NULL WHERE accepted_category = '';
UPDATE transactions t SET accepted_category = c.id FROM categories c WHERE c.name = t.accepted_category;
ALTER TABLE transactions ADD CONSTRAINT transactions_category FOREIGN KEY(accepted_category) REFERENCES categories(id);
CREATE INDEX transactions_by_category ON transactions(accepted_category);
UPDATE upload_questions q SET answer = c.id FROM categories c WHERE c.name = q.answer;
UPDATE upload_questions q SET detail_json = jsonb_set(q.detail_json::jsonb, '{options}', (
   SELECT COALESCE(jsonb_agg(COALESCE(to_jsonb(c.id), o.value) ORDER BY o.n), '[]')
   FROM jsonb_array_elements(q.detail_json::jsonb->'options') WITH ORDINALITY AS o(value, n) LEFT JOIN categories c ON to_jsonb(c.name) = o.value))::text
 WHERE jsonb_typeof(q.detail_json::jsonb->'options') = 'array';
DO $$
DECLARE c RECORD; k TEXT;
BEGIN
  FOR c IN SELECT id, to_jsonb(name)::text AS name FROM categories LOOP
    -- Text of the exact JSON pair: inside another value its quotes would be escaped, so only real keys match.
    UPDATE rule_sets SET document_json = replace(document_json, '"category": ' || c.name, '"category": "' || c.id || '"');
    FOREACH k IN ARRAY ARRAY['"category":', '"choice":'] LOOP
      UPDATE statement_uploads SET detail_json = replace(detail_json, k || c.name, k || '"' || c.id || '"') WHERE strpos(detail_json, k || c.name) > 0;
      UPDATE transaction_reviews SET result_json = replace(result_json, k || c.name, k || '"' || c.id || '"') WHERE strpos(result_json, k || c.name) > 0;
    END LOOP;
  END LOOP;
END $$;
""" + _policies({'category_lists': 'finance_viewer() IS NOT NULL', 'categories': 'finance_viewer() IS NOT NULL'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON category_lists, categories TO finance_web;
  END IF;
END $$;
"""

# Removing a category (finance/sorting/category_removal.py) and checking past transactions for a new one (finance/sorting/category_check.py).
# moved_to: where everything went; answers that still name the old one follow it. A removal keeps what is needed to undo it.
# released: the person asked for these rows to be sorted; until then the AI leaves rows a removal cleared alone.
MIGRATION_31 = """
ALTER TABLE categories ADD COLUMN moved_to TEXT REFERENCES categories(id);
CREATE TABLE category_removals(
 id BIGINT PRIMARY KEY, category_id TEXT NOT NULL REFERENCES categories(id), moved_to TEXT REFERENCES categories(id),
 rules_json TEXT NOT NULL, created_at TEXT NOT NULL, restored_at TEXT);
CREATE TABLE category_removal_rows(
 removal_id BIGINT NOT NULL REFERENCES category_removals(id), transaction_id TEXT NOT NULL REFERENCES transactions(id),
 by_hand BIGINT NOT NULL CHECK(by_hand IN (0,1)), automatic_json TEXT, released BIGINT NOT NULL DEFAULT 0 CHECK(released IN (0,1)),
 PRIMARY KEY(removal_id, transaction_id));
CREATE INDEX category_removal_rows_by_transaction ON category_removal_rows(transaction_id);
CREATE TABLE category_checks(
 id BIGINT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES people(id), category_id TEXT NOT NULL REFERENCES categories(id), from_json TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('queued','ready','failed','closed')), error TEXT, created_at TEXT NOT NULL);
CREATE TABLE category_check_items(
 check_id BIGINT NOT NULL REFERENCES category_checks(id), merchant_key TEXT NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('waiting','move','stay','unasked','moved','kept')), sure BIGINT NOT NULL DEFAULT 0 CHECK(sure IN (0,1)), why TEXT,
 PRIMARY KEY(check_id, merchant_key));
ALTER TABLE category_removals ENABLE ROW LEVEL SECURITY;
""" + _policies({'category_removal_rows': 'transaction_id IN (SELECT id FROM transactions)', 'category_checks': PEOPLE,
                 'category_check_items': 'check_id IN (SELECT id FROM category_checks)'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON category_removal_rows, category_checks, category_check_items TO finance_web;
  END IF;
END $$;
"""

# Things no longer owned: sold (for sold_minor) or broken (worth 0). ended_on is the last day its price is spread over.
MIGRATION_32 = """
CREATE TABLE item_archives(
 item_id TEXT PRIMARY KEY REFERENCES items(id), reason TEXT NOT NULL CHECK(reason IN ('sold','broken')),
 ended_on TEXT NOT NULL CHECK(ended_on ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
 sold_minor BIGINT NOT NULL CHECK(sold_minor >= 0 AND (reason = 'sold' OR sold_minor = 0)),
 currency TEXT NOT NULL, created_at TEXT NOT NULL);
""" + _policies({'item_archives': 'item_id IN (SELECT id FROM items)'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON item_archives TO finance_web;
  END IF;
END $$;
"""

# Signing in with a name and password (finance/household/logins.py), for installs without Authentik.
# Such a sign-in has the subject 'login:<person id>', so people.authentik_sub stays as it was and either way can be switched on.
# Only hashes are kept: a password's scrypt hash, and the SHA-256 of a session's token or a link's code (both random).
# The web role can't read passwords or sessions; it may only ask who a session belongs to.
MIGRATION_33 = """
CREATE TABLE logins(
 person_id TEXT PRIMARY KEY REFERENCES people(id), username TEXT NOT NULL UNIQUE CHECK(length(username) BETWEEN 2 AND 60),
 password_hash TEXT NOT NULL, created_at TEXT NOT NULL, changed_at TEXT NOT NULL);
CREATE TABLE login_sessions(
 token_sha256 TEXT PRIMARY KEY, person_id TEXT NOT NULL REFERENCES logins(person_id),
 created_at TEXT NOT NULL, expires_at BIGINT NOT NULL);
CREATE INDEX login_sessions_by_person ON login_sessions(person_id);
-- One-time codes: person_id for someone who exists (first setup, a new password), display_name for someone new.
CREATE TABLE login_links(
 code_sha256 TEXT PRIMARY KEY, person_id TEXT REFERENCES people(id), display_name TEXT, created_by TEXT REFERENCES people(id),
 created_at TEXT NOT NULL, expires_at BIGINT NOT NULL, CHECK((person_id IS NULL) <> (display_name IS NULL)));
CREATE OR REPLACE FUNCTION finance_viewer() RETURNS text LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT CASE WHEN current_setting('finance.person', true) = 'first' THEN (SELECT min(id) FROM people)
              WHEN current_setting('finance.subject', true) LIKE 'login:%' THEN
                (SELECT p.id FROM people p JOIN logins l ON l.person_id = p.id WHERE p.active = 1 AND p.id = substr(current_setting('finance.subject', true), 7))
              ELSE (SELECT id FROM people WHERE active = 1 AND authentik_sub = NULLIF(current_setting('finance.subject', true), '')) END
$$;
-- Whose session this is, while it lasts and the person isn't paused.
CREATE FUNCTION finance_session(token text) RETURNS TABLE(subject text, username text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT 'login:' || p.id, l.username FROM login_sessions s JOIN logins l ON l.person_id = s.person_id JOIN people p ON p.id = s.person_id
  WHERE s.token_sha256 = token AND s.expires_at > extract(epoch FROM now()) AND p.active = 1
$$;
-- Before the first sign-in the page asks for the setup code instead.
CREATE FUNCTION finance_has_login() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT EXISTS (SELECT 1 FROM logins)
$$;
DROP FUNCTION finance_admin_people();
CREATE FUNCTION finance_admin_people() RETURNS TABLE(id text, display_name text, username text, linked boolean, is_admin bigint, active bigint,
  ai_parsing bigint, gmail_import bigint, gmail_status text, login_username text) LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS $$
  SELECT p.id, p.display_name, p.username, p.authentik_sub IS NOT NULL, p.is_admin, p.active, p.ai_parsing, p.gmail_import, g.status, l.username
  FROM people p LEFT JOIN google_connections g ON g.person_id = p.id LEFT JOIN logins l ON l.person_id = p.id
  WHERE finance_is_admin() ORDER BY p.active DESC, p.id
$$;
""" + _policies({'login_links': 'finance_is_admin()'}) + """
ALTER TABLE logins ENABLE ROW LEVEL SECURITY;
ALTER TABLE login_sessions ENABLE ROW LEVEL SECURITY;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    REVOKE ALL ON logins, login_sessions FROM finance_web;
    GRANT SELECT ON login_links TO finance_web;
  END IF;
END $$;
"""

# What the admin chooses for everyone (finance/household/settings.py). No secrets: every member may read it.
MIGRATION_34 = """
CREATE TABLE household_settings(
 key TEXT PRIMARY KEY CHECK(key IN ('timezone','prices','ai_model','ai_small_model')),
 value TEXT NOT NULL CHECK(length(value) BETWEEN 1 AND 100), updated_at TEXT NOT NULL);
""" + _policies({'household_settings': 'finance_viewer() IS NOT NULL'}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON household_settings TO finance_web;
  END IF;
END $$;
"""

# Whether signing out also ends the Authentik session.
MIGRATION_35 = """
ALTER TABLE household_settings DROP CONSTRAINT household_settings_key_check;
ALTER TABLE household_settings ADD CONSTRAINT household_settings_key_check
  CHECK(key IN ('timezone','prices','ai_model','ai_small_model','authentik_sign_out'));
"""

# A statement that isn't out on its predicted day: the month is not overdue before `until`.
MIGRATION_36 = """
CREATE TABLE statement_snoozes(
 account_id TEXT NOT NULL REFERENCES accounts(id),
 period TEXT NOT NULL CHECK(period ~ '^[0-9]{4}-[0-1][0-9]$'),
 until TEXT NOT NULL CHECK(until ~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
 created_at TEXT NOT NULL,
 PRIMARY KEY(account_id, period));
""" + _policies({'statement_snoozes': ACCOUNTS}) + """
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_web') THEN
    GRANT SELECT ON statement_snoozes TO finance_web;
  END IF;
END $$;
"""

# Any currency with two decimals (finance/ledger/currencies.py). What was there before was Canadian.
# setup_guide: 'done' once a person finished or skipped the first steps; people who already have accounts don't need them.
MIGRATION_37 = """
ALTER TABLE accounts ADD COLUMN currency TEXT NOT NULL DEFAULT 'CAD' CHECK(currency ~ '^[A-Z]{3}$');
ALTER TABLE account_balances DROP CONSTRAINT account_balances_currency_check;
ALTER TABLE account_balances ADD CONSTRAINT account_balances_currency_check CHECK(currency ~ '^[A-Z]{3}$');
ALTER TABLE holdings DROP CONSTRAINT holdings_currency_check;
ALTER TABLE holdings ADD CONSTRAINT holdings_currency_check CHECK(currency ~ '^[A-Z]{3}$');
UPDATE accounts SET currency = 'USD' WHERE id ~ '^cash-on-hand-usd-p[0-9]{4,}$';
ALTER TABLE household_settings DROP CONSTRAINT household_settings_key_check;
ALTER TABLE household_settings ADD CONSTRAINT household_settings_key_check
  CHECK(key IN ('timezone','prices','ai_model','ai_small_model','authentik_sign_out','currency','currencies','canadian_accounts'));
ALTER TABLE person_settings DROP CONSTRAINT person_settings_key_check;
ALTER TABLE person_settings ADD CONSTRAINT person_settings_key_check
  CHECK(key IN ('timezone','employer_name','equity_plan_name','equity_target_bp','setup_guide'));
INSERT INTO person_settings(person_id, key, value, updated_at)
  SELECT DISTINCT person_id, 'setup_guide', 'done', to_char(now() AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS"+00:00"') FROM account_owners;
"""

# The currency a person sees totals in, else the household's main one.
MIGRATION_38 = """
ALTER TABLE person_settings DROP CONSTRAINT person_settings_key_check;
ALTER TABLE person_settings ADD CONSTRAINT person_settings_key_check
  CHECK(key IN ('timezone','employer_name','equity_plan_name','equity_target_bp','setup_guide','currency'));
"""

MIGRATIONS = [(14, MIGRATION_14), (15, MIGRATION_15), (16, MIGRATION_16), (17, MIGRATION_17), (18, MIGRATION_18), (19, MIGRATION_19), (20, MIGRATION_20), (21, MIGRATION_21), (22, MIGRATION_22), (23, MIGRATION_23), (24, MIGRATION_24), (25, MIGRATION_25), (26, MIGRATION_26), (27, MIGRATION_27), (28, MIGRATION_28), (29, MIGRATION_29), (30, MIGRATION_30), (31, MIGRATION_31), (32, MIGRATION_32), (33, MIGRATION_33), (34, MIGRATION_34), (35, MIGRATION_35), (36, MIGRATION_36), (37, MIGRATION_37), (38, MIGRATION_38)]

def _rowid(table, column):
    return f"""
CREATE FUNCTION {table}_rowid() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.{column} IS NULL THEN SELECT COALESCE(MAX({column}), 0) + 1 INTO NEW.{column} FROM {table}; END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER {table}_rowid BEFORE INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION {table}_rowid();
"""


LATEST_VERSION = max([BASELINE_VERSION, *(v for v, _ in MIGRATIONS)])

# SQLite row ids: an insert without an id gets MAX(id)+1, exactly like SQLite's INTEGER PRIMARY KEY
# (the ledger has one writer). Explicit ids, as in copies and tests, are kept.
IDENTITY_TABLES = {
    'sources': 'id', 'imports': 'id', 'corrections': 'id', 'review_queue': 'ordinal', 'statement_dispositions': 'id',
    'group_events': 'id', 'room_baselines': 'id', 'wealth_events': 'id', 'name_events': 'id',
}

BASELINE = BASELINE.replace(_SEED, ''.join(_rowid(t, c) for t, c in IDENTITY_TABLES.items()) + _SEED)
SCHEMA_ONLY = BASELINE.replace(_SEED, '')
