"""Canadian Importers Database (2024): turn the government file into a local SQLite lookup.

The file is named .xls but is really a binary Excel workbook (.xlsb), which pandas and
openpyxl cannot open without an extra package, so the few record types it uses are read here.
"""
import os
import re
import sqlite3
import struct
import urllib.request
import zipfile
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
SOURCE_NAME = "cid-bdic-majorimportersbyhs6bycountry2024.xls"
SOURCE_URL = "https://ised-isde.canada.ca/site/ised/sites/default/files/documents/" + SOURCE_NAME
SOURCE_FILE = DATA / "raw" / SOURCE_NAME
DB_FILE = DATA / "importers.sqlite"

COLUMNS = ["HS6-SH6", "COMPANY-ENTREPRISE", "COUNTRY", "PAYS", "PROVINCE_ENG", "PROVINCE_FRA",
           "CITY-VILLE", "POSTAL_CODE-CODE_POSTAL"]
MAX_SHEET_BYTES = 1_000_000_000

ROW, NUMBER, INLINE_TEXT, RICH_TEXT, BLANK = 0, 5, 6, 62, 1
OTHER_CELLS = {2, 3, 4, 7, 8, 9, 10, 11}  # cell types this file has never used


def read_rows(path):
    """Yield each sheet row as {column index: value}."""
    with zipfile.ZipFile(path) as z:
        info = z.getinfo("xl/worksheets/sheet1.bin")
        if info.file_size > MAX_SHEET_BYTES:
            raise ValueError(f"{path.name}: sheet is unexpectedly large ({info.file_size:,} bytes)")
        buf = z.read(info)
    u32 = struct.Struct("<I").unpack_from
    f64 = struct.Struct("<d").unpack_from
    pos, end, row = 0, len(buf), None
    while pos < end:
        kind = buf[pos]
        pos += 1
        if kind & 0x80:
            kind |= buf[pos] << 8
            pos += 1
        size = 0
        for shift in (0, 7, 14, 21):
            byte = buf[pos]
            pos += 1
            size |= (byte & 0x7F) << shift
            if byte < 0x80:
                break
        if kind == ROW:
            if row:
                yield row
            row = {}
        elif kind in (RICH_TEXT, INLINE_TEXT):
            at = pos + (9 if kind == RICH_TEXT else 8)
            row[u32(buf, pos)[0]] = buf[at + 4: at + 4 + 2 * u32(buf, at)[0]].decode("utf-16-le")
        elif kind == NUMBER:
            row[u32(buf, pos)[0]] = f64(buf, pos + 8)[0]
        elif kind in OTHER_CELLS:
            raise ValueError(f"{path.name}: unexpected cell type {kind}; the file layout has changed")
        pos += size
    if row:
        yield row


def build(source=SOURCE_FILE, db=DB_FILE):
    """Build the lookup. Stops without touching the old one if the file looks wrong."""
    source, db = Path(source), Path(db)
    if not source.exists():
        raise FileNotFoundError("The Canadian importer file has not been downloaded yet. "
                                f"Run once: python3 {Path(__file__).name}")
    rows = read_rows(source)
    header = next(rows, {})
    if [header.get(i) for i in range(len(COLUMNS))] != COLUMNS:
        raise ValueError(f"{source.name}: columns are not the expected ones: {list(header.values())}")

    def records():
        for n, r in enumerate(rows, start=2):
            hs, company, country = r.get(0), r.get(1), r.get(2)
            if not (isinstance(hs, str) and re.fullmatch(r"\d{6}", hs) and company and country):
                raise ValueError(f"{source.name}: row {n} is not a valid importer record: {r}")
            yield (hs, company.strip(), country.strip(), (r.get(4) or "").strip(),
                   (r.get(6) or "").strip(), (r.get(7) or "").strip(), int(r[8]))

    db.parent.mkdir(parents=True, exist_ok=True)
    tmp = db.with_name(f"{db.name}.{os.getpid()}.tmp")
    con = sqlite3.connect(tmp)
    try:
        con.execute("CREATE TABLE importers (hs6 TEXT, company TEXT, country TEXT, province TEXT, "
                    "city TEXT, postal_code TEXT, year INTEGER)")
        con.executemany("INSERT INTO importers VALUES (?,?,?,?,?,?,?)", records())
        con.execute("CREATE INDEX by_hs ON importers (hs6, country)")
        con.execute("CREATE INDEX by_company ON importers (company)")
        con.commit()
        count = con.execute("SELECT COUNT(*) FROM importers").fetchone()[0]
        con.close()
        os.replace(tmp, db)
    finally:
        con.close()
        tmp.unlink(missing_ok=True)
    return count


def download(url=SOURCE_URL, to=SOURCE_FILE):
    """Fetch the government file (23 MB)."""
    to.parent.mkdir(parents=True, exist_ok=True)
    tmp = to.with_name(f"{to.name}.{os.getpid()}.tmp")
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            tmp.write_bytes(response.read())
        if not zipfile.is_zipfile(tmp):
            raise ValueError(f"{url} did not return the expected file")
        os.replace(tmp, to)
    finally:
        tmp.unlink(missing_ok=True)


def connect(db=DB_FILE):
    if not Path(db).exists():
        build(db=db)
    return sqlite3.connect(f"{Path(db).as_uri()}?mode=ro", uri=True)


if __name__ == "__main__":
    if not SOURCE_FILE.exists():
        print(f"Downloading {SOURCE_URL}")
        download()
    print(f"{build():,} importer records saved to {DB_FILE}")
