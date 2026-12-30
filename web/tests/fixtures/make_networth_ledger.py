"""Synthetic Net Worth ledger (schema 5) for web tests: two people, cash and crypto statements,
registered accounts with flows, quotes and prices. No private data."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from finance.ledger.database import LedgerDB  # noqa: E402
from finance.networth import wealth  # noqa: E402
from finance.statements.shakepay_export import import_shakepay_export  # noqa: E402


def statement(db, sid, account, start, end, balances):
    db.connection.execute("INSERT INTO sources(id,account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,?,?,?,?,?,?)",
                          (sid, account, 'Statements', end[:7], f'{account}-{end}.pdf', f'{sid:064d}', f'/x/{sid}.pdf', '{}'))
    db.connection.execute("INSERT INTO statement_documents VALUES(?,?,?,?,?,?,?,?)",
                          (sid, account, 'synthetic', start, end, f'h{sid}', json.dumps({'balances': balances}), 'test'))


def main(path):
    with LedgerDB(path) as db:
        wealth.set_person(db, 'P0001', display_name='Alex', authentik_sub='sub-alex')
        sam = wealth.add_person(db, 'Sam', authentik_sub='sub-sam')
        wealth.add_account(db, 'bank', 'SynBank', 'Syn Chequing', 'CASH')
        wealth.add_account(db, 'wallet', 'SynCrypto', 'Syn Wallet', 'CRYPTO')
        wealth.add_account(db, 'tfsa', 'SynBroker', 'Syn TFSA', 'TFSA')
        wealth.add_account(db, 'sam-bank', 'SynBank', 'Sam Chequing', 'CASH', person_id=sam)
        db.connection.execute("DELETE FROM account_owners WHERE account_id='sam-bank' AND person_id='P0001'")
        statement(db, 1, 'bank', '2030-01-01', '2030-01-31', [{'symbol': 'CAD', 'opening': 100000, 'closing': 120000}])
        statement(db, 2, 'bank', '2030-02-01', '2030-02-28', [{'symbol': 'CAD', 'opening': 120000, 'closing': 150000}])
        statement(db, 3, 'wallet', '2030-02-01', '2030-02-28', [{'symbol': 'CAD', 'opening': 0, 'closing': 0},
                                                                {'symbol': 'BTC', 'opening': 0, 'closing': 50000000}])
        statement(db, 4, 'sam-bank', '2030-02-01', '2030-02-28', [{'symbol': 'CAD', 'opening': 0, 'closing': 999900}])
        wealth.set_asset_opening(db, 'P0001', 'wallet', 'BTC', '2030-01-01', 50000000, 4000000, evidence={'test': True})
        wealth.add_flow(db, 'P0001', 'tfsa', '2030-03-05', 50000, from_account_id='bank')
        wealth.set_settings(db, 'P0001', {'employer_name': 'Example Co', 'timezone': 'America/Vancouver', 'equity_target_bp': 3000})
        wealth.set_holding_name(db, 'P0001', 'tfsa', 'Synthetic ETF')
        wealth.set_cash_on_hand(db, 'P0001', 'USD', '2030-03-01', 10000)
        wealth.set_cash_on_hand(db, 'P0001', 'CAD', '2030-01-15', 2000)
        wealth.set_cash_on_hand(db, 'P0001', 'CAD', '2030-03-01', 3000)
        wealth.set_manual(db, 'P0001', 'emergency_target', {'amount_minor': 100000}, '2030-03-01')
        wealth.set_holding(db, 'P0001', name='Synthetic Co RSUs', issuer='Synthetic Co', vested_minor=100000, unvested_gross_minor=50000,
                           tax_rate_bp=5000, as_of='2030-03-01', next_event='tender ~Apr')
        wealth.set_holding(db, 'P0001', name='Other Startup', currency='USD', vested_minor=10000, as_of='2030-02-01')
        wealth.set_holding(db, sam, name='Sam private shares', vested_minor=999900, as_of='2030-02-01')
        from finance.sorting.rules import DbRules  # noqa: E402
        DbRules(db, 'P0001').write({'about': 'synthetic', 'rules': [{'merchant': 'SYN CAFE', 'category': 'Food & Drink', 'reason': 'synthetic'}]})
        wealth.create_action(db, 'P0001', 'Fund TFSA', due_date='2030-03-05', state='done')
        wealth.create_action(db, sam, 'Sam private action')
        # Full-history export rows after the wallet's last statement (Feb): March has no statement yet.
        wealth.add_account(db, 'card', 'SynCrypto', 'Syn Card', 'CARD')
        root = Path(path).parent
        (root / 'cash.csv').write_text('"Date","Account","Initiated by","Type","Description","Debit","Credit","Spot Rate","Buy / Sell Rate","Balance"\n'
                                       '"2030-03-02 10:00:00","Spending","","Interac e-Transfer","syn@example.com",,100,,,100\n'
                                       '"2030-03-02 10:05:00","Spending","","Buy","Bought 0.001 BTC @ CA$50,000.00",50,,,50000,50\n')
        (root / 'crypto.csv').write_text('"Date","Account","Initiated by","Amount Debited","Asset Debited","Amount Credited","Asset Credited","Market Value","Market Value Currency","Book Cost","Book Cost Currency","Type","Spot Rate","Buy / Sell Rate","Description"\n'
                                         '"2030-03-02 10:05:00","Spending","",,,0.001,"BTC",49,"CAD",49.5,"CAD","Buy",49000,50000,"Bought @ CA$50,000.00"\n')
        import_shakepay_export(db, root / 'cash.csv', root / 'crypto.csv', apply=True, archive_root=root, card='card', wallet='wallet')
        with db.atomic():
            wealth.record_quote(db, 'BTC-CAD', 100000_000000, 'CAD', 'test', '2030-03-10T12:00:00+00:00')
            wealth.record_quote(db, 'USD-CAD', 1_400000, 'CAD', 'test', '2030-03-10T12:00:00+00:00')
            wealth.record_price(db, 'BTC-CAD', '2030-02-28', 90000_000000, 'CAD', 'test')
            wealth.record_price(db, 'BTC-CAD', '2030-03-09', 95000_000000, 'CAD', 'test')


if __name__ == '__main__':
    main(sys.argv[1])
    from finance.ledger.pg import test_database_name  # noqa: E402
    print(test_database_name(sys.argv[1]))  # the test database this ledger lives in
