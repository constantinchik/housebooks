"""Optional isolated Numbers snapshot writer; never starts application automation."""
import json
import math
from pathlib import Path
import sys


def monthly_blocks(rows):
    blocks = []
    current = []
    for row in rows:
        if not any(row):
            if current:
                blocks.append(current)
            current = []
        else:
            current.append(row)
    if current:
        blocks.append(current)
    return blocks


def table_specs(data):
    for name, rows in data.items():
        if name != 'Monthly':
            yield name, name, rows
        else:
            for block in monthly_blocks(rows):
                currency = block[1][3] if len(block) > 1 else ''
                yield 'Monthly', block[0][0].replace('Month: ', 'Month ') + (' ' + currency if currency else ''), block


def convert(table_path, output_path):
    from numbers_parser import Document
    data = json.loads(Path(table_path).read_text())
    specs = list(table_specs(data))
    first_sheet, first_name, first_rows = specs[0]
    doc = Document(sheet_name=first_sheet, table_name=first_name, num_rows=max(2, len(first_rows)),
                   num_cols=len(first_rows[0]), num_header_cols=0)
    for index, (sheet, name, rows) in enumerate(specs):
        if index:
            if sheet not in [s.name for s in doc.sheets]:
                doc.add_sheet(sheet, name, num_rows=max(2, len(rows)), num_cols=len(rows[0]))
            else:
                doc.sheets[sheet].add_table(name, x=0, y=(index-4)*420, num_rows=max(2,len(rows)),
                                           num_cols=len(rows[0]), num_header_cols=0)
        table = doc.sheets[sheet].tables[name]
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                table.write(r, c, value['cached'] if isinstance(value, dict) else value)
    doc.save(str(output_path))
    Path(output_path).chmod(0o600)
    check = Document(str(output_path))
    for sheet, name, rows in specs:
        table = check.sheets[sheet].tables[name]
        for r, row in enumerate(rows):
            for c, value in enumerate(row):
                cell = table.cell(r,c)
                if isinstance(value, dict):
                    if not math.isclose(cell.value, value['cached'], rel_tol=0, abs_tol=1e-9):
                        raise ValueError(f'Numbers cached-value readback mismatch: {name}')
                elif isinstance(value, float):
                    if not isinstance(cell.value, (float, int)) or not math.isclose(cell.value, value, rel_tol=0, abs_tol=1e-9):
                        raise ValueError(f'Numbers numeric readback mismatch: {name} cell {r},{c}')
                elif (cell.value if cell.value is not None else '') != value:
                    raise ValueError(f'Numbers readback mismatch: {name} cell {r},{c}')


if __name__ == '__main__':
    convert(Path(sys.argv[1]), Path(sys.argv[2]))
