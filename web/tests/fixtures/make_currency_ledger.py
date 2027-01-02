"""Synthetic ledger of a household that counts in euros and still has Canadian accounts. No private data."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from finance.ledger.database import LedgerDB  # noqa: E402
from finance.networth import wealth  # noqa: E402


def main(path):
    with LedgerDB(path) as db:
        wealth.set_person(db, 'P0001', display_name='Alex', authentik_sub='sub-alex')
        sam = wealth.add_person(db, 'Sam', authentik_sub='sub-sam')
        wealth.set_settings(db, sam, {'setup_guide': 'done'})
        wealth.add_account(db, 'bank', 'SynBank', 'Syn Chequing', 'CASH')
        wealth.add_account(db, 'card', 'SynBank', 'Syn Card', 'CARD')
        wealth.add_account(db, 'fund', 'SynBroker', 'Syn Fund', 'NONREG')
        wealth.set_manual(db, 'P0001', 'emergency_target', {'amount_minor': 100000}, '2030-01-01')
        db.connection.execute("INSERT INTO household_settings VALUES('currency','EUR','x')")
        wealth.add_account(db, 'giro', 'EuroBank', 'Syn Giro', 'CASH')
        wealth.add_account(db, 'lost', 'ZlotyBank', 'Syn Konto', 'CASH', currency='PLN')
        for sid, account, money, closing in ((1, 'bank', 'CAD', 200000), (2, 'giro', 'EUR', 100000)):
            db.connection.execute("INSERT INTO sources(id,account_id,kind,period,filename,sha256,archive_path,metadata_json) VALUES(?,?,'Statements','2030-02',?,?,?,'{}')",
                                  (sid, account, f'{account}.pdf', f'{sid:064d}', f'/x/{sid}.pdf'))
            db.connection.execute("INSERT INTO statement_documents VALUES(?,?,'synthetic','2030-02-01','2030-02-28',?,?,'test')",
                                  (sid, account, f'h{sid}', json.dumps({'balances': [{'symbol': money, 'opening': 0, 'closing': closing}]})))
        wealth.set_balance(db, 'P0001', 'card', '2030-03-01', 50000)
        wealth.set_balance(db, 'P0001', 'fund', '2030-03-01', 100000)
        wealth.set_balance(db, 'P0001', 'lost', '2030-03-01', 5000)
        for i, (date, amount, currency, account) in enumerate((('2030-02-03', '10.00', 'EUR', 'giro'), ('2030-02-28', '10.01', 'CAD', 'bank'), ('2030-02-28', '10.01', 'CAD', 'bank'),
                                                               ('2030-01-05', '7.00', 'CAD', 'bank'), ('2030-02-04', '5.00', 'PLN', 'lost'))):
            db.insert('transactions', {'id': f's{i}', 'date': date, 'description': f'SYN SHOP {i}', 'amount': amount, 'currency': currency, 'kind': 'spending', 'accepted_category': 'Food & Drink',
                                       'status': 'classified', 'raw': {'i': i}, 'provenance': []}, account=account)
        wealth.record_price(db, 'CAD-EUR', '2030-02-27', 600000, 'EUR', 'test')
        wealth.record_quote(db, 'CAD-EUR', 700000, 'EUR', 'test', '2030-03-10T12:00:00+00:00')


if __name__ == '__main__':
    main(sys.argv[1])
    from finance.ledger.pg import test_database_name  # noqa: E402
    print(test_database_name(sys.argv[1]))  # the test database this ledger lives in
