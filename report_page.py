"""Turns a company report into one self-contained web page. Everything from the file is escaped."""
import math
from datetime import date
from html import escape

COLORS = ("--series-1", "--series-2", "--series-3")

STYLE = """
:root{color-scheme:light;--page:#f9f9f9;--surface:#fff;--ink:#191919;--ink-2:#666;--grid:#e7e7e7;--axis:#c2c2c2;
--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--other:#a9a9a9}
@media (prefers-color-scheme:dark){:root{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink-2:#9c9c9c;
--grid:#303030;--axis:#474747;--series-1:#338ced;--series-2:#e76624;--series-3:#00a888;--other:#6e6e6e}}
@media print{:root{color-scheme:light;--page:#fff;--surface:#fff;--ink:#191919;--ink-2:#555;--grid:#e7e7e7;--axis:#c2c2c2;
--series-1:#257de0;--series-2:#f47230;--series-3:#00b894;--other:#a9a9a9}section{break-inside:avoid}}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:960px;margin:0 auto;padding:40px 16px 64px}
h1{font-size:30px;line-height:1.2;margin:0 0 6px;overflow-wrap:anywhere}h2{font-size:18px;margin:0 0 4px}
p{margin:0}.soft{color:var(--ink-2)}
section{background:var(--surface);border:1px solid var(--grid);border-radius:10px;padding:20px;margin-top:20px}
section>.soft{margin-bottom:14px}
.sample{display:inline-block;border:1px solid var(--axis);border-radius:6px;padding:2px 10px;margin-bottom:12px;font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:20px;margin-top:28px}
.tiles b{display:block;font-size:26px;line-height:1.25;font-weight:600;overflow-wrap:anywhere}
ol.found{margin:14px 0 0;padding:0;list-style:none}ol.found li{padding:14px 0;border-top:1px solid var(--grid)}
ol.found li:first-child{border-top:0;padding-top:0}ol.found li:last-child{padding-bottom:0}ol.found b{display:block}
.do{margin-top:4px}
.scroll{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:14px}
th{color:var(--ink-2);font-weight:500;text-align:left;vertical-align:bottom}
th,td{padding:8px 14px 8px 0;border-bottom:1px solid var(--grid)}tr:last-child td{border-bottom:0}td{vertical-align:top}
.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}.day{white-space:nowrap}th.n{white-space:normal}
td:first-child{min-width:150px}
.legend{display:flex;flex-wrap:wrap;gap:4px 18px;font-size:14px;margin:6px 0 2px}
.legend i{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:7px}
svg{display:block;width:100%;min-width:600px;height:auto}svg text{fill:var(--ink-2);font-size:12px}
.col:focus{outline:none}.col:hover .hit,.col:focus-visible .hit{fill:var(--ink);opacity:.06}
details{margin-top:14px}summary{cursor:pointer;color:var(--ink-2)}details table{margin-top:8px}
#tip{position:fixed;pointer-events:none;display:none;background:var(--surface);color:var(--ink);border:1px solid var(--axis);
border-radius:8px;padding:8px 12px;font-size:13px;white-space:pre-line;box-shadow:0 4px 14px rgba(0,0,0,.14);max-width:260px}
ul{margin:10px 0 0;padding-left:20px}li+li{margin-top:5px}
"""

SCRIPT = """
const tip=document.getElementById('tip');
for(const c of document.querySelectorAll('.col')){
  const show=(x,y)=>{tip.textContent=c.dataset.tip;tip.style.display='block';
    tip.style.left=Math.max(8,Math.min(x+14,innerWidth-tip.offsetWidth-8))+'px';
    tip.style.top=Math.max(8,Math.min(y+14,innerHeight-tip.offsetHeight-8))+'px'};
  c.addEventListener('pointermove',e=>show(e.clientX,e.clientY));
  c.addEventListener('focus',()=>{const r=c.getBoundingClientRect();show(r.right,r.top)});
  for(const end of ['pointerleave','blur'])c.addEventListener(end,()=>tip.style.display='none');
}
"""


def _day(value):
    d = date.fromisoformat(str(value))
    return f"{d.day} {d:%b %Y}"


def _percent(value):
    return "–" if value is None else "under 1%" if 0 < value < 1 else f"{value:.0f}%"


def _change(now, before):
    if before is None:
        return "–"
    points = round(now) - round(before)
    return "no change" if not points else f"{'▲' if points > 0 else '▼'} {abs(points)} pts"


def _table(heads, rows):
    """heads: (title, css class). Cells are escaped here, so callers pass plain text."""
    top = "".join(f'<th class="{c}" scope="col">{escape(h)}</th>' for h, c in heads)
    body = "".join("<tr>" + "".join(f'<td class="{c}">{escape(str(v))}</td>' for v, (_, c) in zip(row, heads)) + "</tr>"
                   for row in rows)
    return f'<div class="scroll"><table><thead><tr>{top}</tr></thead><tbody>{body}</tbody></table></div>'


def _section(title, intro, body):
    return f'<section><h2>{escape(title)}</h2><p class="soft">{escape(intro)}</p>{body}</section>'


def _chart(timeline, amount, scale, axis_name, period, before):
    """Stacked columns: one per quarter of a period, split by supplier country."""
    names = list(timeline[0]["amounts"])
    color = {n: f"var({COLORS[i]})" if n != "Other" and i < 3 else "var(--other)" for i, n in enumerate(names)}
    highest = max(sum(q["amounts"].values()) for q in timeline) / scale or 1
    step = 10 ** math.floor(math.log10(highest / 4 or 1))
    step = next(step * m for m in (1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10) if step * m * 4 >= highest)
    if axis_name == "shipments":
        step = math.ceil(step)
    left, top, height, width = 58, 26, 210, 720
    slot, base = (width - left - 8) / len(timeline), top + height
    y = lambda v: base - height * v / (4 * step)  # noqa: E731
    parts = [f'<text x="{left - 8}" y="12" text-anchor="end">{escape(axis_name)}</text>']
    for i in range(5):
        parts.append(f'<line x1="{left}" x2="{width}" y1="{y(i * step):.1f}" y2="{y(i * step):.1f}" '
                     f'stroke="var(--{"grid" if i else "axis"})"/>'
                     f'<text x="{left - 8}" y="{y(i * step) + 4:.1f}" text-anchor="end">{i * step:,.10g}</text>')
    for i, q in enumerate(timeline):
        middle, at, drawn = left + slot * (i + .5), 0, ""
        shown = [(n, v / scale) for n, v in q["amounts"].items() if v]
        for j, (n, v) in enumerate(shown):
            low, high = y(at) - (2 if j else 0), y(at + v)
            at += v
            tall = max(low - high, 1)
            r = min(4, tall) if j == len(shown) - 1 else 0
            x = middle - 12
            drawn += (f'<path d="M{x:.1f},{low:.1f}v{-(tall - r):.1f}q0,{-r:.1f} {r},{-r:.1f}h{24 - 2 * r:.1f}'
                      f'q{r},0 {r},{r:.1f}v{tall - r:.1f}z" fill="{color[n]}"/>')
        lines = [f"3 months to {_day(q['ending'])}" if len(timeline) == 8 and period == "latest 12 months"
                 else f"Period to {_day(q['ending'])}"]
        lines += [f"{amount(v)}  {n}" for n, v in q["amounts"].items() if v] or ["No shipments"]
        label = escape("\n".join(lines), quote=True)
        parts.append(f'<g class="col" tabindex="0" role="img" aria-label="{label}" data-tip="{label}">'
                     f'<rect class="hit" x="{middle - slot / 2:.1f}" y="{top}" width="{slot:.1f}" height="{height}" opacity="0"/>'
                     f'{drawn}</g><text x="{middle:.1f}" y="{base + 18}" text-anchor="middle">{q["ending"]:%b %Y}</text>')
    if before:
        half = left + slot * len(timeline) / 2
        parts.append(f'<line x1="{half:.1f}" x2="{half:.1f}" y1="{top}" y2="{base + 42}" stroke="var(--axis)"/>')
        for x, words in ((left + slot * len(timeline) / 4, before), (half + slot * len(timeline) / 4, period)):
            parts.append(f'<text x="{x:.1f}" y="{base + 40}" text-anchor="middle">{escape(words.capitalize())}</text>')
    legend = "".join(f'<span><i style="background:{color[n]}"></i>{escape(n)}</span>' for n in names)
    table = _table([("Period to", "day")] + [(n, "n") for n in names],
                   [[_day(q["ending"])] + [amount(v) for v in q["amounts"].values()] for q in timeline])
    return (f'<div class="legend">{legend}</div><div class="scroll"><svg viewBox="0 0 {width} {base + 50}" role="group" '
            f'aria-label="Imports by supplier country over time">{"".join(parts)}</svg></div>'
            f'<details><summary>Show the numbers</summary>{table}</details>')


def page(r, timeline, currency, weight_unit, is_sample=False):
    measure, period, before = r["shares_measured_by"], r["period"], r["compared_with"]
    biggest = max(sum(q["amounts"].values()) for q in timeline)
    tonnes = measure == "weight" and weight_unit == "kg" and biggest >= 10_000
    scale, unit = (1000, "tonnes") if tonnes else (1, r["unit"] or measure)

    def amount(v):
        return f"{v / scale:,.0f} {unit}" if v / scale >= 10 or not v or measure == "shipments" else f"{v / scale:,.1f} {unit}"

    def against(now, then):
        return "" if then is None else f"{then:,} in the {before}" if isinstance(now, int) else ""

    suppliers = r["suppliers"]
    active = sum(1 for s in suppliers if s["shipments_now"] and s["supplier"] != "(name hidden)")
    tiles = [("Shipments", f"{r['shipments_now']:,}", against(r["shipments_now"], r["shipments_before"]))]
    if measure != "shipments":
        tiles.append(("Total " + measure, amount(r["total_now"]),
                      "" if r["total_before"] is None else f"{amount(r['total_before'])} in the {before}"))
    tiles.append(("Named suppliers", str(active), f"in the {period}"))
    if suppliers:
        tiles.append(("Largest supplier's share", _percent(suppliers[0]["share_now"]), suppliers[0]["supplier"]))

    out = ['<span class="sample">Made-up sample data</span>' if is_sample else "", f"<h1>{escape(r['company'])}</h1>",
           f'<p class="soft">Supply chain report to {_day(r["report_date"])}. Shows the {escape(period)}'
           + (f", compared with the {escape(before)}" if before else "") + ".</p>",
           '<div class="tiles">' + "".join(f'<div><span class="soft">{escape(a)}</span><b>{escape(b)}</b>'
                                           f'<span class="soft">{escape(c)}</span></div>' for a, b, c in tiles) + "</div>"]
    if r["findings"]:
        items = "".join(f'<li><b>{escape(f["finding"])}</b>{escape(f["evidence"])}'
                        f'<p class="do soft">What you could do: {escape(f["action"])}</p></li>' for f in r["findings"])
        out.append(f'<section><h2>What stands out</h2><ol class="found">{items}</ol></section>')
    else:
        out.append(_section("What stands out", "No clear change or sales opening was found in this data.", ""))

    share = f"Share of {measure}" + (" (number of shipments)" if measure == "shipments" else "")
    pair = [(f"{period.capitalize()}", "n")] + ([(before.capitalize(), "n"), ("Change", "n")] if before else [])
    both = lambda x: [_percent(x["share_now"])] + ([_percent(x["share_before"]), _change(x["share_now"], x["share_before"])]  # noqa: E731
                                                   if before else [])
    unknown = lambda v: "not given" if v in ("?", None) else v  # noqa: E731
    out.append(_section("Where they buy from", f"Imports by supplier country, in {unit}.",
                        _chart([{**q, "amounts": {n: v for n, v in q["amounts"].items()}} for q in timeline], amount, scale,
                               unit, period, before)
                        + "<br>" + _table([("Country", "")] + pair, [[unknown(c["country"])] + both(c) for c in r["countries"]])))

    priced = any(s["value_per_weight_unit"] for s in suppliers)
    heads = [("Supplier", ""), ("Country", "")] + pair + [("First seen", "day"), ("Last shipment", "day"), ("Usual gap", "n")]
    heads += ([("Status", "")] if before else []) + ([(f"{currency} per {weight_unit or 'unit of weight'}", "n")] if priced else [])
    rows = []
    for s in suppliers[:40]:
        name = s["supplier"] + (" (freight company?)" if s["may_be_a_forwarder"] else "")
        rows.append([name, unknown(s["country"])] + both(s) + [_day(s["first_shipment"]), _day(s["last_shipment"]),
                     f"{s['usual_days_between']} days" if s["usual_days_between"] else "–"]
                    + ([s["status"] or "–"] if before else [])
                    + ([f"{s['value_per_weight_unit']:,.2f}" if s["value_per_weight_unit"] else "–"] if priced else []))
    more = f" The {len(suppliers) - 40} smallest are not shown." if len(suppliers) > 40 else ""
    out.append(_section("Their suppliers", f"{share}. First seen means first in this file.{more}", _table(heads, rows)))

    used = r["columns_used"]
    if "loading_port" in used or "arrival_port" in used:
        out.append(_section("The route", f"{share}, by route.", _table(
            [("From", ""), ("Loading port", ""), ("Arrival port", ""), ("Main shipping line", "")] + pair,
            [[unknown(x["from_country"]), unknown(x["loading_port"]), unknown(x["arrival_port"]), x["main_carrier"] or "–"]
             + both(x) for x in r["routes"][:15]])))
    if "product" in used or "hs_code" in used:
        out.append(_section("What they buy", share + ".", _table(
            [("Product", ""), ("HS code", "")] + pair + [("Amount", "n")],
            [[unknown(x["product"]), x["hs_code"] or "–"] + both(x) + [amount(x["amount_now"])] for x in r["products"][:15]])))
    if r["other_buyers"]:
        out.append(_section("Other companies to contact", "Other importers in this file who use the same suppliers or buy the same "
                            f"products, in the {period}.", _table(
            [("Company", ""), ("Suppliers in common", ""), ("Same products (HS)", ""), ("Shipments", "n")],
            [[x["company"], ", ".join(x["shared_suppliers"]) or "–", ", ".join(x["same_products"]) or "–", x["shipments"]]
             for x in r["other_buyers"]])))
    if r["possible_partners"]:
        out.append(_section("Possible partners", "Suppliers of the same products that this company has not bought from in this file.",
                            _table([("Supplier", ""), ("Country", ""), ("Same products (HS)", ""), ("Buyers in file", "n"),
                                    ("Shipments", "n")],
                                   [[x["supplier"], unknown(x["country"]), ", ".join(x["same_products"]), x["buyers_in_file"],
                                     x["shipments"]] for x in r["possible_partners"]])))
    notes = "".join(f"<li>{escape(n)}</li>" for n in r["notes"])
    columns = _table([("Used for", ""), ("Column in your file", "")],
                     [[f.replace("_", " ").replace("bol", "bill of lading"), h] for f, h in used.items()])
    out.append(f'<section><h2>Before you rely on this</h2><ul>{notes}</ul><details><summary>Which columns were used from '
               f'{escape(r["file"])} ({r["rows_read"]:,} rows)</summary>{columns}</details></section>')

    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,'
            'initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src '
            f"'unsafe-inline'; script-src 'unsafe-inline'\"><title>{escape(r['company'])} supply chain report</title>"
            f"<style>{STYLE}</style></head><body><main>{''.join(out)}</main><div id=\"tip\" role=\"status\"></div>"
            f"<script>{SCRIPT}</script></body></html>")
