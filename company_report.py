"""Who supplies a company, by which route, and what changed: worked out from a shipment file."""
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, timedelta

import importers
import shipment_file
from names import name_score, name_tokens, plain, trigrams
from report_page import page

REPORTS = importers.DATA.parent / "reports"
SAMPLE = importers.DATA.parent / "sample" / "shipments_sample.csv"
YEAR = 365
SHIFT = 10            # percentage points that count as a real change in share
RELIANCE = 60         # percent from one supplier that counts as relying on it
FEW = 5               # below this many shipments in a period, changes are not judged
FORWARDER = {"logistics", "freight", "forwarding", "forwarder", "forwarders", "cargo", "shipping", "nvocc", "consolidators"}
ALIKE = 70            # name likeness, 0 to 100, worth pointing out to the reader
HIDDEN = "(name hidden)"
LIMITS = ["Shipment records show port to port, not factory to warehouse, and a loading port can be a transfer port.",
          "They show what changed, not why. Confirm with the company before acting on it.",
          "Goods bought inside the country, and shipments the data service does not hold, are missing."]


def _key(name):
    return " ".join(name_tokens(name)) or name.casefold()


def _alike(a, b):
    first, second = a.split(), b.split()
    if not (plain(a) and plain(b)):
        return 0
    return name_score(*((frozenset(w), frozenset(trigrams(w))) for w in (first, second)))


def _pick_company(rows, company):
    """The rows' importer keys that are this company, plus similar names left out."""
    names = defaultdict(Counter)
    for r in rows:
        if r["importer"]:
            names[_key(r["importer"])][r["importer"]] += 1
    picked = set()
    for part in filter(None, (p.strip() for p in company.split("|"))):
        key = _key(part)
        close = [k for k in names if set(key.split()) <= set(k.split())]
        if key in names:
            picked.add(key)
        elif len(close) == 1:
            picked.add(close[0])
        else:
            close = close or sorted((k for k in names if _alike(key, k) >= 50), key=lambda k: -_alike(key, k))
            shown = "; ".join(names[k].most_common(1)[0][0] for k in close[:10])
            raise ValueError(f"'{part}' " + ("matches several companies" if len(close) > 1 else "is not an importer in this file")
                             + (f". Did you mean: {shown}? To combine names, separate them with |" if shown else
                                ". Leave company empty to list the importers."))
    others = [names[k].most_common(1)[0][0] for k in names
              if k not in picked and any(_alike(k, p) >= ALIKE for p in picked)]
    label = Counter()
    for k in picked:
        label += names[k]
    return picked, label, others


def _shipments(rows):
    """Join rows that belong to one shipment (same bill, or same day, parties and ports when there is no bill)."""
    found = {}
    for r in rows:
        who = (_key(r["importer"]), _key(r["supplier"]) if r["supplier"] else HIDDEN)
        key = (*who, r["bol"]) if r["bol"] else (*who, r["date"], r["loading_port"], r["arrival_port"])
        s = found.setdefault(key, {**r, "buyer": who[0], "seller": who[1], "lines": []})
        s["lines"].append(r)
    return list(found.values())


def _share(amounts, total):
    return round(100 * amounts / total, 1) if total else 0.0


class _Analysis:
    def __init__(self, rows, info, company, as_of, measure):
        rows = [r for r in rows if r["date"] <= as_of]
        self.notes, self.as_of = list(info["notes"]), as_of
        picked, self.labels, others = _pick_company(rows, company) if "importer" in info["columns_used"] else \
            ({_key("")}, Counter(), [])
        self.everyone = _shipments(rows)
        self.own = [s for s in self.everyone if s["buyer"] in picked]
        self.picked = picked
        self.one_company = len({s["buyer"] for s in self.everyone} - {""}) < 2
        if not self.own:
            raise ValueError("This company has no shipments up to that date.")
        if others:
            self.notes.append("Similar importer names that were not included: " + "; ".join(others[:8]) + ".")
        self._periods(min(r["date"] for r in rows))
        self._measure(measure, info)
        self.sellers = defaultdict(Counter)
        for s in self.everyone:
            self.sellers[s["seller"]][s["supplier"] or HIDDEN] += 1

    # -------------------------------------------------- periods and amounts

    def _periods(self, first):
        span = (self.as_of - first).days
        if span >= 2 * YEAR - 30:
            self.days, self.period, self.before = YEAR, "latest 12 months", "12 months before"
        elif span >= 180:
            self.days = span // 2
            months = max(3, round(self.days / 30.4))
            self.period, self.before = f"latest {months} months", f"{months} months before"
            self.notes.append(f"The file covers about {round(span / 30.4)} months, so the two halves are compared. A change may "
                              "only be the season. Use 24 months for a fair comparison.")
        else:
            self.days, self.period, self.before = max(span + 1, 1), "whole file", None
            self.notes.append("The file covers under 6 months, so changes over time cannot be shown. Use 24 months.")
        cut = self.as_of - timedelta(days=self.days)
        self.now = [s for s in self.own if s["date"] > cut]
        self.then = [s for s in self.own if cut - timedelta(days=self.days) < s["date"] <= cut] if self.before else []
        self.comparable = len(self.now) >= FEW and len(self.then) >= FEW
        if self.before and not self.comparable:
            self.notes.append(f"Only {len(self.now)} shipments in the {self.period} and {len(self.then)} in the {self.before}: "
                              "too few to judge changes.")

    def _measure(self, asked, info):
        lines = [line for s in self.now + self.then for line in s["lines"]]
        filled = {f: sum(1 for x in lines if x[f]) / len(lines) if lines else 0 for f in ("weight", "value")}
        currencies = {x["currency"] for x in lines if x["value"]}
        if asked == "value" and len(currencies) > 1:
            raise ValueError(f"Values are in several currencies ({', '.join(sorted(currencies))}), so they cannot be added up.")
        if asked in ("weight", "value") and filled[asked] < 0.9:
            raise ValueError(f"Only {filled[asked]:.0%} of this company's rows have a {asked}, so shares by {asked} would mislead.")
        self.measure = asked or ("weight" if filled["weight"] >= 0.9 else "shipments")
        self.currency = next(iter(currencies)) if len(currencies) == 1 else ""
        self.weight_unit = info["weight_unit"]
        self.priced = filled["value"] >= 0.5 and filled["weight"] >= 0.5 and len(currencies) == 1
        self.unit = {"weight": self.weight_unit, "value": self.currency, "shipments": "shipments"}[self.measure]
        if not asked and self.measure == "shipments" and filled["weight"]:
            self.notes.append(f"Only {filled['weight']:.0%} of rows have a usable weight, so shares count shipments instead.")
        if self.measure == "weight" and not self.weight_unit:
            self.notes.append("The file does not say the weight unit. Shares are right only if every row uses the same one.")

    def amount(self, shipment, lines=None):
        if self.measure == "shipments":
            return 1
        return sum(x[self.measure] or 0 for x in (lines or shipment["lines"]))

    def totals(self, shipments, by):
        out = Counter()
        for s in shipments:
            groups = defaultdict(list)
            for line in s["lines"]:
                groups[by(s, line)].append(line)
            for group, lines in groups.items():
                out[group] += self.amount(s, lines)
        return out

    def compare(self, by):
        """[(group, share now, share before, amount now, amount before)], largest first."""
        now, then = self.totals(self.now, by), self.totals(self.then, by)
        all_now, all_then = sum(now.values()), sum(then.values())
        if self.measure == "shipments":  # one shipment can hold several products
            all_now, all_then = len(self.now), len(self.then)
        return sorted(((g, _share(now[g], all_now), _share(then[g], all_then) if self.then else None, now[g], then[g])
                       for g in now | then), key=lambda x: (-x[1], -(x[2] or 0), str(x[0])))

    # -------------------------------------------------- findings

    def suppliers(self):
        out = []
        for key, now, then, _, _ in self.compare(lambda s, _: s["seller"]):
            mine = [s for s in self.own if s["seller"] == key]
            days = sorted({s["date"] for s in mine})
            gaps = [(b - a).days for a, b in zip(days, days[1:])]
            usual, silent = round(statistics.median(gaps)) if gaps else None, (self.as_of - days[-1]).days
            named = key != HIDDEN
            status = ""
            if named and self.comparable:
                if len(days) >= 3 and silent > max(90, 2 * usual):
                    status = "Stopped?"
                elif days[0] > self.as_of - timedelta(days=self.days):
                    status = "New"
                elif abs(now - then) >= SHIFT:
                    status = "Growing" if now > then else "Shrinking"
                else:
                    status = "Steady"
            recent = [x for s in self.now if s["seller"] == key for x in s["lines"] if x["value"] and x["weight"]]
            weight = sum(x["weight"] for x in recent)
            out.append({
                "supplier": self.sellers[key].most_common(1)[0][0],
                "country": Counter(s["country"] for s in mine).most_common(1)[0][0] or None,
                "share_now": now, "share_before": then, "shipments_now": sum(s["seller"] == key for s in self.now),
                "first_shipment": days[0].isoformat(), "last_shipment": days[-1].isoformat(),
                "usual_days_between": usual, "days_since_last": silent, "status": status or None,
                "value_per_weight_unit": round(sum(x["value"] for x in recent) / weight, 2) if self.priced and weight else None,
                "may_be_a_forwarder": named and bool(FORWARDER & set(plain(self.sellers[key].most_common(1)[0][0]).split())),
                "_key": key})
        gone, new = ([x for x in out if x["status"] == s] for s in ("Stopped?", "New"))
        for a in gone:
            for b in new:
                if _alike(a["_key"], b["_key"]) >= ALIKE:
                    self.notes.append(f"'{a['supplier']}' and '{b['supplier']}' have similar names. They may be one supplier, "
                                      "so check before calling this a change.")
        return out

    def table(self, by, name):
        return [{name: g, "share_now": now, "share_before": then, "amount_now": round(a), "amount_before": round(b)}
                for g, now, then, a, b in self.compare(by)]

    def routes(self):
        where = lambda s, _: (s["country"] or "?", s["loading_port"] or "?", s["arrival_port"] or "?")  # noqa: E731
        out = []
        for (country, load, arrive), now, then, _, _ in self.compare(where):
            lines = Counter(s["carrier"] for s in self.now + self.then if where(s, 0) == (country, load, arrive) and s["carrier"])
            out.append({"from_country": country, "loading_port": load, "arrival_port": arrive, "share_now": now,
                        "share_before": then, "main_carrier": lines.most_common(1)[0][0] if lines else None})
        return out

    def _product(self, line):
        return line["hs"] or " ".join(plain(line["product"]).split()[:6]) or "?"

    def products(self):
        words = defaultdict(Counter)
        for s in self.own:
            for line in s["lines"]:
                words[self._product(line)][line["product"]] += 1
        out = []
        for key, now, then, a, b in self.compare(lambda _, line: self._product(line)):
            out.append({"hs_code": key if key.isdigit() else None, "product": words[key].most_common(1)[0][0][:120] or None,
                        "share_now": now, "share_before": then, "amount_now": round(a), "amount_before": round(b),
                        "growth_percent": round(100 * (a / b - 1)) if b and self.comparable else None})
        return out

    def rhythm(self):
        days = sorted({s["date"] for s in self.now})
        if len(days) < 6:
            return None
        usual = round(statistics.median((b - a).days for a, b in zip(days, days[1:])))
        return {"usual_days_between_shipments": usual, "last_shipment": days[-1].isoformat(),
                "next_expected_about": (days[-1] + timedelta(days=usual)).isoformat() if usual >= 7 else None}

    def leads(self, suppliers):
        """Other buyers of the same suppliers, and suppliers of the same products this company does not use."""
        cut = self.as_of - timedelta(days=self.days)
        recent = [s for s in self.everyone if s["date"] > cut and s["buyer"] not in self.picked]
        mine = {x["_key"] for x in suppliers if x["_key"] != HIDDEN and not x["may_be_a_forwarder"]}
        goods = {self._product(line) for s in self.now for line in s["lines"]} - {"?"}
        buyers, partners = {}, {}
        for s in recent:
            same = {self._product(line) for line in s["lines"]} & goods
            if s["buyer"] and (s["seller"] in mine or same):
                b = buyers.setdefault(s["buyer"], {"names": Counter(), "shared": set(), "same": set(), "n": 0})
                b["names"][s["importer"]] += 1
                b["n"] += 1
                b["same"] |= same
                b["shared"] |= {s["seller"]} & mine
            if same and s["seller"] != HIDDEN and s["seller"] not in {x["_key"] for x in suppliers}:
                p = partners.setdefault(s["seller"], {"country": s["country"], "same": set(), "buyers": set(), "n": 0})
                p["same"] |= same
                p["buyers"].add(s["buyer"])
                p["n"] += 1
        label = lambda k: self.sellers[k].most_common(1)[0][0]  # noqa: E731
        return ([{"company": b["names"].most_common(1)[0][0], "shared_suppliers": sorted(map(label, b["shared"])),
                  "same_products": sorted(b["same"]), "shipments": b["n"]}
                 for b in sorted(buyers.values(), key=lambda b: (-len(b["shared"]), -b["n"]))[:15]],
                [{"supplier": label(k), "country": p["country"] or None, "same_products": sorted(p["same"]),
                  "buyers_in_file": len(p["buyers"] - {""}), "shipments": p["n"]}
                 for k, p in sorted(partners.items(), key=lambda kp: -kp[1]["n"])[:15]])

    def timeline(self, countries):
        """Amount per country for eight equal periods ending on the report date (four when there is nothing to compare)."""
        step, count = self.days / 4, 8 if self.before else 4
        shown = [c["country"] for c in countries if c["country"] != "?"]
        shown.sort(key=lambda c: -sum(x["amount_now"] + x["amount_before"] for x in countries if x["country"] == c))
        top = shown[:3]
        rest = len(countries) > len(top)
        ends = [self.as_of - timedelta(days=round(step * i)) for i in range(count - 1, -1, -1)]
        out = [{"ending": e, "amounts": {c: 0 for c in top + ["Other"] * rest}} for e in ends]
        for s in self.now + self.then:
            at = count - 1 - min(count - 1, int((self.as_of - s["date"]).days / step))
            out[at]["amounts"][s["country"] if s["country"] in top else "Other"] += self.amount(s)
        return out

    def signals(self, suppliers, countries, products, rhythm):
        """Plain findings, each with the numbers behind it and what a seller could do."""
        out = []
        if self.comparable:
            change = {c["country"]: c["share_now"] - c["share_before"] for c in countries if c["country"] != "?"}
            if change and max(change.values()) >= SHIFT and min(change.values()) <= -SHIFT:
                up, down = max(change, key=change.get), min(change, key=change.get)
                get = {c["country"]: c for c in countries}
                out.append({"finding": f"Buying is moving from {down} to {up}",
                            "evidence": f"{down} went from {get[down]['share_before']:.0f}% to {get[down]['share_now']:.0f}%, and "
                                        f"{up} from {get[up]['share_before']:.0f}% to {get[up]['share_now']:.0f}%.",
                            "action": f"If you can supply from {up}, contact them while they are still switching."})
            for x in suppliers:
                if x["status"] == "Stopped?" and max(x["share_before"], x["share_now"]) >= SHIFT:
                    out.append({"finding": f"{x['supplier']} may have stopped supplying",
                                "evidence": f"Last shipment {x['days_since_last']} days ago. It used to ship about every "
                                            f"{x['usual_days_between']} days and held {max(x['share_before'], x['share_now']):.0f}%.",
                                "action": "Ask whether they still need those products, and offer to fill the gap."})
            new = [x for x in suppliers if x["status"] == "New"]
            if new:
                out.append({"finding": f"They started with {len(new)} new supplier{'s' * (len(new) > 1)}",
                            "evidence": "; ".join(f"{x['supplier']} ({x['country'] or 'country not given'}) since {x['first_shipment']}, "
                                                  f"now {x['share_now']:.0f}%" for x in new[:4]) + ".",
                            "action": "They are open to new suppliers, so an introduction now is well timed."})
        named = [x for x in suppliers if x["_key"] != HIDDEN]
        if named and len(self.now) >= FEW and named[0]["share_now"] >= RELIANCE:
            out.append({"finding": f"They rely on one supplier, {named[0]['supplier']}",
                        "evidence": f"It supplied {named[0]['share_now']:.0f}% in the {self.period}.",
                        "action": "Offer yourself as a backup supplier to lower their risk."})
        growing = [p for p in products if (p["growth_percent"] or 0) >= 25 and p["share_now"] >= SHIFT
                   and (p["product"] or p["hs_code"])]
        for p in sorted(growing, key=lambda p: -p["growth_percent"])[:2]:
            out.append({"finding": f"They are buying more {(p['product'] or 'HS ' + str(p['hs_code'])).lower()[:60]}",
                        "evidence": f"Up {p['growth_percent']}% on the {self.before}, now {p['share_now']:.0f}% of imports.",
                        "action": "Lead with this product in your first message."})
        if rhythm and rhythm["next_expected_about"]:
            late = date.fromisoformat(rhythm["next_expected_about"]) < self.as_of
            out.append({"finding": "The next shipment " + ("looks late" if late else "can be estimated"),
                        "evidence": f"They receive one about every {rhythm['usual_days_between_shipments']} days. The last was "
                                    f"{rhythm['last_shipment']}, so the next was due" + (" " if late else " about ")
                                    + f"{rhythm['next_expected_about']}.",
                        "action": "Orders are placed weeks before arrival, so contact them well ahead."})
        return out


def report(file, company=None, as_of=None, measure=None, columns=None, day_first=None):
    """Analyse one company. Without `company`, list the importers in the file."""
    rows, info = shipment_file.read(file, columns, {"yes": True, "no": False}.get(day_first))
    newest = max(r["date"] for r in rows)
    if as_of:
        try:
            newest = date.fromisoformat(as_of)
        except ValueError:
            raise ValueError("as_of must be a date such as 2026-12-31.") from None
    if not company and "importer" in info["columns_used"]:
        names, last = defaultdict(Counter), {}
        for s in _shipments(rows):
            if s["importer"]:
                names[s["buyer"]][s["importer"]] += 1
                last[s["buyer"]] = max(last.get(s["buyer"], s["date"]), s["date"])
        top = sorted(names, key=lambda k: -sum(names[k].values()))
        return {"importers_total": len(top), "importers": [
            {"company": names[k].most_common(1)[0][0], "shipments": sum(names[k].values()), "last_shipment": last[k].isoformat()}
            for k in top[:50]], **info, "notes": info["notes"] + ["Pass one of these as company to get its report."]}

    a = _Analysis(rows, info, company or "", newest, measure)
    suppliers = a.suppliers()
    countries = a.table(lambda s, _: s["country"] or "?", "country")
    routes, products, rhythm = a.routes(), a.products(), a.rhythm()
    buyers, partners = a.leads(suppliers)
    signals = a.signals(suppliers, countries, products, rhythm)
    if any(x["may_be_a_forwarder"] for x in suppliers):
        a.notes.append("Suppliers marked 'freight company?' probably moved the goods but did not make them.")
    hidden = next((x for x in suppliers if x["_key"] == HIDDEN), None)
    if hidden and hidden["share_now"]:
        a.notes.append(f"{hidden['share_now']:.0f}% of imports in the {a.period} have a hidden supplier name."
                       + (" That share has grown, so a supplier that looks stopped may only be hidden now."
                          if a.comparable and hidden["share_now"] - hidden["share_before"] >= SHIFT else ""))
    if a.one_company:
        a.notes.append("The file holds one importer, so it cannot suggest other buyers or partners, or show that this company "
                       "stopped importing altogether.")
    if (date.today() - newest).days > 90:
        a.notes.append(f"The newest data is from {newest}, so the picture may have changed since.")
    if not a.priced:
        a.notes.append("No price comparison: the file has no usable value and weight together. US sea shipment records usually "
                       "leave out the price.")
    for x in suppliers:
        x.pop("_key")

    title = a.labels.most_common(1)[0][0] if a.labels else (company or "Company in this file")
    total_now, total_then = sum(map(a.amount, a.now)), sum(map(a.amount, a.then))
    result = {
        "company": title, "also_written_as": [n for n, _ in a.labels.most_common(9)[1:]], "report_date": newest.isoformat(),
        "period": a.period, "compared_with": a.before, "shares_measured_by": a.measure, "unit": a.unit or None,
        "shipments_now": len(a.now), "shipments_before": len(a.then) if a.before else None,
        "total_now": round(total_now), "total_before": round(total_then) if a.before else None,
        "findings": signals, "suppliers": suppliers, "countries": countries, "routes": routes, "products": products,
        "order_rhythm": rhythm, "other_buyers": buyers, "possible_partners": partners,
        "columns_used": info["columns_used"], "rows_read": info["rows_read"], "file": info["file"],
        "notes": a.notes + LIMITS}
    REPORTS.mkdir(exist_ok=True)
    name = re.sub(r"[^a-z0-9]+", "-", plain(title)).strip("-")[:60] or "company"
    path = REPORTS / f"{name}-{newest}.html"
    path.write_text(page(result, a.timeline(countries), a.currency, a.weight_unit,
                         shipment_file.Path(file).expanduser().resolve() == SAMPLE.resolve()), encoding="utf-8")
    for field in ("suppliers", "countries", "routes", "products"):  # the page has them all; the agent gets the largest
        result[f"{field}_total"], result[field] = len(result[field]), result[field][:15]
    return {**result, "report_page": str(path)}
