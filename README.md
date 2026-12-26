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

## What it cannot do

- **No company shipment records.** It cannot tell you who a US company buys from, or how much. That needs a paid source.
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
python3 tests/test_live.py
```

## Data credits

UN Comtrade; US International Trade Commission; US Federal Register; US International Trade Administration; Innovation,
Science and Economic Development Canada. Contains information licensed under the Open Government Licence – Canada.
