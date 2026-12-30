"""Extraction boundary plus explicit native-text parsers; never OCR or model inference."""
from .banks import parse_chequing, parse_credit, BANKS, CREDIT
from .shakepay import parse_shakepay
from .model import ParseError

VERSION='native-statements-v7'
FORMATS=tuple(BANKS)+tuple(CREDIT)+('shakepay-card','shakepay-wallet')


def extract_pdf(path):
    import pymupdf
    from pathlib import Path
    content=path if isinstance(path,bytes) else Path(path).read_bytes()
    pages=[]
    with pymupdf.open(stream=content,filetype='pdf') as document:
        if document.needs_pass:raise ParseError('Encrypted PDF is unsupported')
        for i,page in enumerate(document,1):
            words=[list(w) for w in page.get_text('words',sort=False)]
            if not words:
                # Blank continuation pages are harmless; scans/drawings are evidence.
                if (not page.get_text().strip() and not page.get_images(full=True)
                        and not page.get_drawings() and not list(page.annots() or [])
                        and not list(page.widgets() or [])):
                    continue
                raise ParseError('Non-native nonblank PDF page; OCR is not enabled')
            pages.append({'number':i,'words':words})
    if not pages:raise ParseError('Empty document')
    return pages


def parse_pages(pages,format):
    if format in BANKS:return parse_chequing(pages,format)
    if format in CREDIT:return parse_credit(pages,format)
    if format in ('shakepay-card','shakepay-wallet'):return parse_shakepay(pages,format)
    raise ParseError('Unsupported statement format')


def parse_pdf(path,format):return parse_pages(extract_pdf(path),format)
