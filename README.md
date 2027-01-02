# Free EXIM trade tools

Free import-export (EXIM) data tools for an AI supply chain agent. They cover part of what paid EXIM data APIs offer, using
official government and UN sources. No API key and no packages to install: just Python 3.9 or newer.

| Tool | Answers | Source |
|---|---|---|
| `market_size` | How much of a product does a country import, and from where? | UN Comtrade |
| `us_duty` | What is the US base duty for this code or product? | US tariff schedule (USITC) |
| `tariff_notices` | Have US tariff rules changed for this product? | US Federal Register |
| `screen_party` | Is this company on a US sanctions or export-control list? | US Consolidated Screening List |
| `canadian_importers` | Which Canadian companies import this product, from which country? | Canadian Importers Database, 2024 |
| `company_report` | Who supplies this company, by which route, and what changed? | Your own shipment file |

## Set up

Run this once in the project folder. It downloads the Canadian importer file (23 MB) and builds a local lookup (76 MB).

```bash
python3 importers.py
```

Try it:

```bash
python3 trade_tools.py canadian_importers hs_code=7325 country=India
```

## Connect your agent

**Claude Code:** open this folder and approve `trade-data` when Claude asks. `.mcp.json` has the settings. Then ask in plain
words, for example: "Which companies in Ontario import HS 7325 from India, and are any of them on a US restricted list?"

**Other MCP agents:** add this to the agent's MCP settings, with the full path to this folder.

```json
{"mcpServers": {"trade-data": {"command": "python3", "args": ["/full/path/to/mcp_server.py"]}}}
```

**Your own Python agent:** `TOOLS` holds each tool's name, description and JSON input schema. `call_tool` runs one.

```python
from trade_tools import TOOLS, call_tool

call_tool("market_size", {"hs_code": "7325", "partner": "India"})
```

Every answer has `ok`. If it is `false`, `error` says why, and nothing was checked.

## Company supply chain report

### Without installing anything

1. Download [company-report.html](company-report.html) (open it on GitHub, then use the download button) and double-click it.
2. Choose a shipment file (`.xlsx` or `.csv`), then a company.
3. Read, save or print the report.

It works offline in an up-to-date browser, and the page is blocked from sending your file anywhere. To change the page, edit
`web/` and run `python3 build_page.py`.

### From a terminal or an agent

Give it a shipment file (`.xlsx` or `.csv`) that you got from a service such as Volza or ImportYeti. Try the made-up sample:

```bash
python3 trade_tools.py company_report file=sample/shipments_sample.csv company="Demo Pumps"
```

It saves a web page in `reports/` with the company's suppliers, countries, routes, products, recent changes, sales openings and
possible partners. Leave out `company` to list the importers in the file.

- **Needed columns:** a date and the supplier. Importer, supplier country, product, HS code, weight and ports make it better.
- **Other column names:** if a column is not recognised, add for example `columns="date=ETA; supplier=Shipper Name"`.
- **Best file:** 24 months, and more than one importer, so that it can suggest other buyers and partners.
- Files and reports stay on your computer and are left out of Git. If an agent runs the tool, the agent sees the results.

## What it cannot do

- **No company shipment records included.** To see who a US company buys from, bring a shipment file from a paid source.
- **`us_duty` gives the base rate only.** Section 232, Section 301, country tariffs and antidumping duties are extra.
  Product searches match words, so treat them as suggestions, not a classification.
- **`screen_party` compares names only.** Expect some false alarms. A person must review matches, and "no match" is not a legal
  clearance.
- **`canadian_importers` lists major importers only,** with no values or volumes. Some are brokers or based outside Canada.

This is information for research, not legal, customs or tax advice.

## Good to know

- Everything downloaded is kept in `data/`, which is not part of the repository.
- The tariff schedule (11 MB) and screening list (17 MB) are downloaded on first use and checked daily. If a site is down, the
  saved copy is used and the answer says so. Names you screen are never sent anywhere.
- Without a key, UN Comtrade is rate-limited. For more, get a free key from UN Comtrade and set `COMTRADE_API_KEY`.
  The free plan is for individuals, so check its terms for company use.

## Tests

```bash
python3 tests/test_offline.py
```

```bash
python3 tests/test_company_report.py
```

Checks that the browser page and the Python tool give the same reports (needs Node):

```bash
python3 tests/test_web_page.py
```

```bash
python3 tests/test_live.py
```

## Data credits

UN Comtrade; US International Trade Commission; US Federal Register; US International Trade Administration; Innovation,
Science and Economic Development Canada. Contains information licensed under the Open Government Licence – Canada.
