"""Versioned exports with stable IDs, linked Excel backup and Numbers readback."""
from datetime import datetime, timezone
import json
from pathlib import Path
import shutil
import subprocess
import uuid
from .storage import write_json, private_directory
from .identifiers import readable_ids
from finance.household.inventory import item_category
from finance.sorting.transactions import money, aggregate, EXCLUDED_KINDS


def tables(ledger, *, monthly_summaries=None):
    rows=[dict(row,kind=row.get("kind") or "spending") for row in ledger["transactions"]]
    transactions = [["ID", "Date", "Date Processed", "Description", "Amount", "Currency", "Category", "Status", "Record IDs", "Raw", "Provenance", "Account", "Type"]]
    records = [["ID", "Merchant", "Reference", "Date", "Amount", "Currency", "Kind", "Status", "Source URL", "Superseded By", "Evidence"]]
    items = [["ID", "Name", "Description", "Quantity", "Record ID", "Category"]]
    links = [["ID", "Transaction ID", "Record ID", "Status", "Evidence"]]
    monthly = []
    for row in rows:
        record_ids = [link["record_id"] for link in ledger.get("links", []) if link["transaction_id"] == row["id"]]
        transactions.append([row["id"], row["date"], row.get("processed_date") or "", row["description"], float(money(row["amount"])), row["currency"], (row.get("accepted_category") or "") if row.get("kind") not in ("card_settlement",*EXCLUDED_KINDS) else "", row.get("status") or "", ", ".join(record_ids), json.dumps(row["raw"], ensure_ascii=False), json.dumps(row["provenance"]), row.get("account_id", ""), row["kind"]])
    for row in ledger.get("records", []):
        records.append([row["id"], row.get("merchant") or "", row.get("reference") or "", row.get("date") or "", row.get("amount") or "", row.get("currency") or "", row["kind"], row.get("status") or "", (row.get("source") or {}).get("url", ""), row.get("superseded_by", ""), json.dumps(row, ensure_ascii=False)])
    for row in ledger.get("items", []):
        items.append([row["id"], row["name"], row.get("description") or "", row["quantity"], row["record_id"], row.get("category", "")])
    for row in ledger.get("links", []):
        links.append([row["id"], row["transaction_id"], row["record_id"], row.get("status") or "", json.dumps(row["evidence"])])
    for summary in monthly_summaries if monthly_summaries is not None else aggregate(rows):
        month, currency = summary["month"], summary["currency"]
        if monthly:
            monthly.append(["", "", "", ""])
        monthly.append(["Month: " + month, "Category", "Amount", "Currency"])
        start = len(monthly) + 1  # first category's 1-based XLSX row
        # Match SQL/pure aggregation: exclude semantic kinds, never status or blank category.
        excluded=("card_settlement",*EXCLUDED_KINDS)
        native_types=''.join(f',Transactions::Type,"<>{kind}"' for kind in excluded)
        excel_types=''.join(f',Transactions!M:M,"<>{kind}"' for kind in excluded)
        names=list(summary["categories"])
        for category in (*names,"Uncategorized"):
            criterion="" if category=="Uncategorized" else category
            # Date is ISO text in Transactions, so prefix matching also handles Numbers text dates.
            native = (f'SUMIFS(Transactions::Amount,Transactions::Date,"{month}*",'
                      f'Transactions::Category,"{criterion}",Transactions::Currency,"{currency}"{native_types})')
            # Use the same wildcard match in XLSX; imported dates are deliberate ISO text.
            excel = (f'SUMIFS(Transactions!E:E,Transactions!B:B,"{month}*",'
                     f'Transactions!G:G,"{criterion}",Transactions!F:F,"{currency}"{excel_types})')
            cached = money(summary["unclassified"] if category=="Uncategorized" else summary["categories"][category])
            monthly.append(["", category, {"formula": excel, "numbers_formula": native, "cached": float(cached)}, currency])
        monthly.append(["", "Total", {"formula": f'SUM(C{start}:C{start+len(names)})',
                                      "numbers_formula": f'SUM(C2:C{len(names)+2})',
                                      "cached": float(money(summary["spending"]))}, currency])
    if not monthly:
        monthly = [["Month", "Category", "Amount", "Currency"]]
    result={"Transactions": transactions, "Records": records, "Items": items, "Links": links, "Monthly": monthly}
    if ledger.get('asset_events'):
        from finance.statements.model import quantity
        crypto=[["ID","Date","Account","Asset","Quantity","Kind","Timestamp","Original Quantity","Source Evidence"]]
        for event in ledger['asset_events']:
            crypto.append([event['id'],event['date'],event['account_id'],event['symbol'],quantity(event['quantity_units'],8),
                           event['kind'],event.get('timestamp') or '',event['quantity_text'],event['evidence_json']])
        result['Crypto Activity']=crypto
    return result


def check_integrity(ledger):
    def ids(rows):
        values = [row["id"] for row in rows]
        if len(set(values)) != len(values):
            raise ValueError("Duplicate export IDs")
        return set(values)
    transaction_ids = ids(ledger["transactions"])
    record_ids = ids(ledger.get("records", []))
    ids(ledger.get("items", []))
    ids(ledger.get("links", []))
    for link in ledger.get("links", []):
        if link["transaction_id"] not in transaction_ids or link["record_id"] not in record_ids:
            raise ValueError("Broken cross-reference")
    for item in ledger.get("items", []):
        item_category(item.get("category", ""), allow_legacy=True)
        if item["record_id"] not in record_ids or any(reference not in record_ids for reference in item.get("record_ids", [])):
            raise ValueError("Broken item reference")
    for record in ledger.get("records", []):
        if record.get("superseded_by") and record["superseded_by"] not in record_ids:
            raise ValueError("Broken revision reference")


def xlsx_export(data, path):
    from openpyxl import Workbook, load_workbook
    book = Workbook()
    book.remove(book.active)
    for name, rows in data.items():
        sheet = book.create_sheet(name)
        for values in rows:
            sheet.append(["=" + value["formula"] if isinstance(value, dict) else value for value in values])
        # Force all source strings to text: never evaluate untrusted source as formulas.
        for row in sheet:
            for cell in row:
                expected = rows[cell.row - 1][cell.column - 1]
                if isinstance(cell.value, str) and not isinstance(expected, dict):
                    cell.data_type = "s"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
    positions = {name: {row[0]: index for index, row in enumerate(rows[1:], 2)} for name, rows in data.items()}
    for row in book["Records"].iter_rows(min_row=2):
        url = row[8].value
        if isinstance(url, str) and url.startswith("https://mail.google.com/"):
            row[8].hyperlink = url
    for name, columns in {"Items": {5: "Records"}, "Links": {2: "Transactions", 3: "Records"}}.items():
        for row in book[name].iter_rows(min_row=2):
            for column, target in columns.items():
                cell = row[column - 1]
                if cell.value in positions[target]:
                    from openpyxl.worksheet.hyperlink import Hyperlink
                    cell.hyperlink = Hyperlink(ref=cell.coordinate, location=f"'{target}'!A{positions[target][cell.value]}")
    book.save(path)
    check = load_workbook(path)
    for name, rows in data.items():
        actual = [[value if value is not None else "" for value in row] for row in check[name].values]
        expected = [["=" + v["formula"] if isinstance(v, dict) else v for v in row] for row in rows]
        if actual != expected:
            raise ValueError(f"XLSX readback mismatch: {name}")


def export(ledger, output_dir, *, numbers_python=None, existing=None, numbers_path=None, sidecar_dir=None, preserve_ids=False):
    """Export a ledger to .xlsx and (optionally) .numbers.

    Layout:
    - If numbers_path is given, the .numbers doc is written exactly there
      (atomically, via a sibling temp file). All sidecars (tables.json,
      manifest.json, .xlsx, backups) go into sidecar_dir (default:
      <numbers_path parent>/sidecar/<timestamp>/).
    - Otherwise the previous behaviour is kept: versioned files under output_dir.
    """
    if not preserve_ids:
        ledger = readable_ids(ledger)
    check_integrity(ledger)
    output_dir = Path(output_dir)
    output_dir=private_directory(output_dir)
    stem = "personal-finance-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]

    if numbers_path:
        numbers_path = Path(numbers_path).expanduser()
        private_directory(numbers_path.parent)
        sidecar_dir = Path(sidecar_dir) if sidecar_dir else (numbers_path.parent / "sidecar" / stem)
    else:
        sidecar_dir = Path(sidecar_dir) if sidecar_dir else output_dir
    sidecar_dir=private_directory(sidecar_dir)

    if existing:
        existing = Path(existing)
        if not existing.is_file():
            raise ValueError("Existing workbook must be a file")
        shutil.copy2(existing, sidecar_dir / (stem + "-backup" + existing.suffix))

    data = tables(ledger,monthly_summaries=ledger["monthly"] if preserve_ids else None)
    table_path = sidecar_dir / (stem + "-tables.json")
    write_json(table_path, data)
    ledger_path = sidecar_dir / (stem + "-ledger.json")
    write_json(ledger_path, ledger)
    xlsx_path = sidecar_dir / (stem + ".xlsx")
    xlsx_export(data, xlsx_path)
    xlsx_path.chmod(0o600)

    result = {"xlsx": str(xlsx_path), "tables": str(table_path), "ledger": str(ledger_path), "numbers": None,
              "sidecar_dir": str(sidecar_dir),
              "icloud_upload_verified": False, "amount_storage": "Numeric workbook amounts; exact decimal strings retained in ledger; Monthly derived from Transactions only", "numbers_internal_links": False, "numbers_formulas": False,
              "numbers_formula_limitation": ("SQLite is authoritative. Apply corrections with finance ledger correct and regenerate with finance workbook --db; Numbers is a snapshot." if preserve_ids else "Legacy JSON compatibility export only; this snapshot does not update SQLite. Regenerate from the explicit interchange input.")}

    if numbers_python:
        if numbers_path:
            target = numbers_path
        else:
            target = output_dir / (stem + ".numbers")
        tmp_path = target.with_name(target.name + ".tmp.numbers")
        subprocess.run([str(Path(numbers_python).absolute()), str(Path(__file__).with_name("numbers_worker.py")), str(table_path), str(tmp_path)], check=True, timeout=180)
        tmp_path.replace(target)
        target.chmod(0o600)
        result["numbers"] = str(target)

    write_json(sidecar_dir / (stem + "-manifest.json"), result)
    return result
