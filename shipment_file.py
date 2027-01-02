"""Reads a shipment file (.xlsx or .csv) from any trade-data service. Standard library only."""
import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import date, datetime, timedelta
from pathlib import Path

from names import plain

# Column names seen in, or expected from, trade-data files. The first match in each list wins.
COLUMNS = {
    "date": "arrival date|actual arrival date|date of arrival|arrival|estimated arrival date|eta|shipment date|import date|"
            "date of import|bill of lading date|bl date|be date|bill of entry date|date",
    "importer": "importer name|importer|consignee name|consignee|buyer name|buyer|company name|company|us company|customer",
    "supplier": "supplier name|supplier|shipper name|shipper|exporter name|exporter|foreign supplier|foreign exporter|"
                "seller name|seller|manufacturer",
    "country": "supplier country|supplier country name|shipper country|exporter country|supplier address country|"
               "country of origin|origin country|country of export|origin|supplier country code|foreign country|coo",
    "hs_code": "hs code|hscode|hs codes|hts code|hts|hsn code|hsn|hs|tariff code",
    "product": "product description|product|goods description|description of goods|goods shipped|cargo description|"
               "description|commodity|hs description|hs code description",
    "weight": "gross weight|weight|net weight|total weight|weight in|quantity|qty|std quantity",
    "weight_unit": "weight unit|gross weight unit|net weight unit|weight uom|quantity unit|qty unit|unit|uom|std unit",
    "value": "total value|value|declared value|customs value|invoice value|assessable value|fob value|cif value|fob|cif",
    "currency": "currency|value currency|currency code",
    "loading_port": "loading port|port of loading|port of lading|foreign port of lading|foreign port|port of departure|"
                    "origin port|exit port",
    "arrival_port": "arrival port|port of arrival|port of unlading|us port of unlading|port of discharge|discharge port|"
                    "destination port|port of entry|entry port|us port|indian port",
    "carrier": "carrier|carrier name|shipping line|carrier code|carrier scac code",
    "bol": "bill of lading number|bill of lading|bol number|bol|bl number|bl no|b l no|house bill of lading number|"
           "bill of entry number|be no|declaration number",
    "master_bol": "master bill of lading number|master bill of lading|master bol number|master bol|mbl number|mbl",
}
COLUMNS = {field: names.split("|") for field, names in COLUMNS.items()}
NEEDED = ("date", "supplier")
KG = {"kg": 1, "kgs": 1, "kgm": 1, "kilogram": 1, "kilograms": 1, "kilos": 1, "mt": 1000, "mts": 1000, "tne": 1000,
      "tonne": 1000, "tonnes": 1000, "metric ton": 1000, "metric tons": 1000, "lb": 0.45359237, "lbs": 0.45359237,
      "pound": 0.45359237, "pounds": 0.45359237}
CURRENCIES = {"usd", "inr", "eur", "cad", "gbp", "cny", "mxn", "aud", "jpy"}
HIDDEN = {"", "n a", "na", "nan", "null", "none", "nil", "not available", "not declared", "not disclosed", "unavailable",
          "undisclosed", "confidential", "unknown", "withheld", "hidden"}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


# ---------------------------------------------------------------- cells

def _xlsx_sheets(path):
    """Yield the rows of each worksheet as lists of text and numbers."""
    def local(element):
        return element.tag.rsplit("}", 1)[-1]

    def text(element):  # skips the phonetic guide some Asian files carry
        return "".join(t.text or "" for part in element for t in ([part] if local(part) == "t" else part)
                       if local(part) in ("t", "r") and local(t) == "t")

    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        shared, old_dates = [], False
        if "xl/sharedStrings.xml" in names:
            with z.open("xl/sharedStrings.xml") as f:
                for _, e in ET.iterparse(f):
                    if local(e) == "si":
                        shared.append(text(e))
                        e.clear()
        if "xl/workbook.xml" in names:
            old_dates = bool(re.search(rb'date1904="(1|true)"', z.read("xl/workbook.xml")))
        for sheet in sorted(n for n in names if re.fullmatch(r"xl/worksheets/[^/]+\.xml", n)):
            rows = []
            with z.open(sheet) as f:
                for _, e in ET.iterparse(f):
                    if local(e) != "row":
                        continue
                    row = []
                    for cell in e:
                        letters = re.match(r"[A-Z]+", cell.get("r") or "")
                        at = len(row)
                        if letters:
                            at = 0
                            for c in letters[0]:
                                at = at * 26 + ord(c) - 64
                            at -= 1
                        row += [""] * (at - len(row))
                        kind, value = cell.get("t"), ""
                        for part in cell:
                            if local(part) == "is":
                                value = text(part)
                            elif local(part) == "v" and kind != "e":
                                value = part.text or ""
                                if kind == "s":
                                    value = shared[int(value)]
                                elif kind in (None, "n") and value:
                                    value = float(value)
                        row.append(value)
                    rows.append(row)
                    e.clear()
            yield rows, 1462 if old_dates else 0


def _csv_rows(path):
    raw = path.read_bytes()
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        content = raw.decode("utf-16")
    else:
        try:
            content = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            content = raw.decode("cp1252", "replace")
    start = "\n".join(content.splitlines()[:30])
    csv.field_size_limit(10_000_000)
    return list(csv.reader(io.StringIO(content, newline=""), delimiter=max(",;\t|", key=start.count)))


def _number(value):
    if isinstance(value, float):
        return value if value > 0 else None
    found = re.search(r"\d[\d,]*(?:\.\d+)?|\.\d+", str(value))
    return float(found[0].replace(",", "")) or None if found and "-" not in str(value)[:found.start()] else None


def _text(value):
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else str(value)
    return re.sub(r"\s+", " ", value).strip()


def _party(value):
    """A company name, or '' when the file hides it."""
    name, key = _text(value), plain(_text(value))
    return "" if (key in HIDDEN and name.isascii()) or re.match(r"(to )?(the )?order( of|$)", key) else name


def _country(value):
    value = _text(value)
    if plain(value) in HIDDEN:
        return ""
    return value.upper() if len(value) < 4 else " ".join(w.capitalize() for w in value.split())


# ---------------------------------------------------------------- dates

NUMERIC = re.compile(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)")


def _day_first(values, asked):
    """Work out 03/04/2026 from the whole column, because a wrong guess would change the findings."""
    pairs = [(int(m[1]), int(m[2])) for m in (NUMERIC.match(v) for v in values if isinstance(v, str)) if m]
    day, month = any(a > 12 for a, _ in pairs), any(b > 12 for _, b in pairs)
    if day and month:
        raise ValueError("The date column mixes day/month/year and month/day/year, so the dates cannot be trusted.")
    if day or month:
        return day
    if pairs and asked is None and any(a != b for a, b in pairs):
        raise ValueError("Dates like 03/04/2026 could be 3 April or March 4. Say day_first=yes or day_first=no.")
    return bool(asked)


def _date(value, day_first, shift):
    try:
        if isinstance(value, float):
            if 19000101 <= value <= 21001231:
                return datetime.strptime(str(int(value)), "%Y%m%d").date()
            return date(1899, 12, 30) + timedelta(days=int(value) + shift) if 20000 < value < 80000 else None
        value = value.strip()
        m = re.match(r"(\d{4})[/.\-]?(\d{1,2})[/.\-]?(\d{1,2})(?!\d)", value)
        if m:
            return date(int(m[1]), int(m[2]), int(m[3]))
        m = NUMERIC.match(value)
        if m:
            day, month = (int(m[1]), int(m[2])) if day_first else (int(m[2]), int(m[1]))
            return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), month, day)
        word = re.search(r"[A-Za-z]{3}", value)
        numbers = re.findall(r"\d+", value)
        if word and word[0].lower() in MONTHS and len(numbers) >= 2:
            year = int(numbers[1])
            return date(year + (2000 if year < 100 else 0), MONTHS[word[0].lower()], int(numbers[0]))
    except ValueError:
        pass
    return None


# ---------------------------------------------------------------- the file

def _pick_columns(header, chosen):
    """{field: column number} for one header row. `chosen` are the user's own matches and always win."""
    names = [plain(_text(h)) for h in header]
    # a unit or currency in the name, as in 'Weight (KG)' or 'Total Value USD', is not part of the match
    bare = [" ".join(w for w in n.split() if w not in KG and w not in CURRENCIES) for n in names]
    found = {}
    for field, wanted in chosen.items():
        if plain(wanted) in names:
            found[field] = names.index(plain(wanted))
    for field, aliases in COLUMNS.items():
        for alias in aliases if field not in found else ():
            at = next((i for i, (n, b) in enumerate(zip(names, bare))
                       if alias in (n, b) and i not in found.values()), None)
            if at is not None:
                found[field] = at
                break
    return found


def read(path, columns=None, day_first=None):
    """Return (rows, info). Each row is a dict; info says which columns were used and what was left out."""
    path = Path(path).expanduser()
    if not path.is_file():
        raise ValueError(f"No file at {path}")
    chosen = {}
    for part in filter(None, (p.strip() for p in re.split(r"[;\n]", columns or ""))):
        field, _, header = part.partition("=")
        if field.strip() not in COLUMNS or not header.strip():
            raise ValueError(f"'{part}' is not a column match. Write field=Column Name; with these fields: "
                             + ", ".join(COLUMNS))
        chosen[field.strip()] = header.strip()

    kind = path.suffix.lower()
    if kind in (".xlsx", ".xlsm"):
        try:
            sheets = list(_xlsx_sheets(path))
        except (zipfile.BadZipFile, ET.ParseError, KeyError, IndexError):
            raise ValueError("This Excel file could not be opened. If it has a password, save a copy without one.") from None
    elif kind in (".csv", ".txt", ".tsv"):
        sheets = [(_csv_rows(path), 0)]
    else:
        raise ValueError(f"Cannot read {kind or 'this'} files. Open it in Excel and save it as .xlsx or .csv.")

    best = ({}, None, None, 0)
    for rows, shift in sheets:
        for at, header in enumerate(rows[:30]):  # some files start with a title or a logo
            found = _pick_columns(header, chosen)
            if len(found) > len(best[0]):
                best = (found, rows, at, shift)
    found, rows, at, shift = best
    wrong = [f"{f}={h}" for f, h in chosen.items() if f not in found]
    lacking = [f for f in NEEDED if f not in found]
    if wrong or lacking:
        shown = [_text(h) for h in rows[at] if _text(h)] if rows else []
        raise ValueError((f"Column not in the file: {', '.join(wrong)}. " if wrong else "")
                         + (f"Could not find a column for: {', '.join(lacking)}. Name it with columns, such as "
                            "'date=ETA; supplier=Shipper Name'. " if lacking else "")
                         + f"Columns seen: {', '.join(shown[:60]) or 'none'}")

    header, body = rows[at], [r for r in rows[at + 1:] if any(c != "" for c in r)]
    cell = lambda r, field: r[found[field]] if field in found and found[field] < len(r) else ""  # noqa: E731
    dates = [cell(r, "date") for r in body]
    day_first = _day_first(dates, day_first)
    notes, left_out, seen, out = [], Counter(), set(), []
    if any(isinstance(d, float) for d in dates) and any(isinstance(d, str) and NUMERIC.match(d) for d in dates):
        notes.append("Some dates are real Excel dates and others are text. Excel may have swapped day and month in some of "
                     "them, so check a few against the original file.")

    heading = {f: plain(_text(header[i])) for f, i in found.items()}
    named_unit = next((w for w in heading.get("weight", "").split() if w in KG), None)
    quantity = ("quantity", "qty", "std quantity")
    if heading.get("weight", "") not in quantity and any(plain(_text(h)) in quantity for h in header) \
            and "weight" not in heading.get("weight_unit", ""):
        found.pop("weight_unit", None)  # a plain 'Unit' column beside a quantity describes the quantity
    units = {plain(_text(cell(r, "weight_unit"))) for r in body} - {""} if "weight_unit" in found else set()
    if named_unit is None and not units & set(KG) and heading.get("weight", "").startswith(("quantity", "qty", "std")):
        found.pop("weight")  # a count of pieces, not a weight
    currency = next((w.upper() for w in heading.get("value", "").split() if w in CURRENCIES), "")

    today, masters = date.today(), {plain(_text(cell(r, "master_bol"))) for r in body} - HIDDEN
    for r in body:
        when = _date(cell(r, "date"), day_first, shift)
        if when is None or when > today:
            left_out["no readable date" if when is None else "a date in the future"] += 1
            continue
        bol = plain(_text(cell(r, "bol")))
        bol = "" if bol in HIDDEN else bol
        line = tuple(_text(cell(r, f)) for f in found)
        if bol and line in seen:
            left_out["an exact repeat of another row"] += 1
            continue
        seen.add(line)
        if bol in masters and plain(_text(cell(r, "master_bol"))) != bol:
            left_out["a master bill already covered by its house bills"] += 1
            continue
        weight, unit = _number(cell(r, "weight")), plain(_text(cell(r, "weight_unit")))
        if weight and units & set(KG):
            weight = weight * KG[unit] if unit in KG else None
        elif weight and named_unit:
            weight *= KG[named_unit]
        digits = re.sub(r"\D", "", re.split(r"[,;|/]| - ", _text(cell(r, "hs_code")))[0])
        out.append({
            "date": when, "bol": bol, "importer": _party(cell(r, "importer")), "supplier": _party(cell(r, "supplier")),
            "country": _country(cell(r, "country")),
            "hs": digits.zfill(len(digits) + len(digits) % 2)[:6], "product": _text(cell(r, "product")),
            "weight": weight, "value": _number(cell(r, "value")),
            "currency": _text(cell(r, "currency")).upper() or currency,
            "loading_port": _text(cell(r, "loading_port")), "arrival_port": _text(cell(r, "arrival_port")),
            "carrier": _text(cell(r, "carrier"))})
    if not out:
        raise ValueError("No shipment rows with a readable date were found."
                         + (" Every date is in the future." if left_out["a date in the future"] else ""))
    if left_out["no readable date"] > 0.2 * len(body):
        raise ValueError(f"{left_out['no readable date']} of {len(body)} rows have no readable date in the column "
                         f"'{_text(header[found['date']])}'. Name the right one with columns, such as 'date=ETA'.")
    notes += [f"{count} row{'s' * (count != 1)} left out: {why}." for why, count in left_out.items()]
    return out, {"file": path.name, "rows_read": len(body), "notes": notes,
                 "weight_unit": "kg" if named_unit or units & set(KG) else "",
                 "columns_used": {f: _text(header[i]) for f, i in found.items()}}
