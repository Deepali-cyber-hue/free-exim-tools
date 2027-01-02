// Browser version of shipment_file.py, company_report.py and report_page.py. tests/test_web_page.py checks that both agree.
'use strict';
const COLUMNS = /*COLUMNS*/{}/*END*/, STYLE = /*STYLE*/''/*END*/, TIPS = /*TIPS*/''/*END*/;  // filled in by build_page.py
const KG = {kg: 1, kgs: 1, kgm: 1, kilogram: 1, kilograms: 1, kilos: 1, mt: 1000, mts: 1000, tne: 1000, tonne: 1000, tonnes: 1000,
  'metric ton': 1000, 'metric tons': 1000, lb: 0.45359237, lbs: 0.45359237, pound: 0.45359237, pounds: 0.45359237};
const CURRENCIES = new Set(['usd', 'inr', 'eur', 'cad', 'gbp', 'cny', 'mxn', 'aud', 'jpy']);
const UNNAMED = new Set(['', 'n a', 'na', 'nan', 'null', 'none', 'nil', 'not available', 'not declared', 'not disclosed',
  'unavailable', 'undisclosed', 'confidential', 'unknown', 'withheld', 'hidden']);
const MONTHS = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'];
const LEGAL = new Set(('ltd limited co company inc incorporated llc llp lp plc corp corporation gmbh ag sa srl spa bv nv ' +
  'pvt private pte pty ulc the and of for').split(' '));
const FORWARDER = new Set(['logistics', 'freight', 'forwarding', 'forwarder', 'forwarders', 'cargo', 'shipping', 'nvocc', 'consolidators']);
const YEAR = 365, SHIFT = 10, RELIANCE = 60, FEW = 5, ALIKE = 70, HIDDEN = '(name hidden)';
const LIMITS = ['Shipment records show port to port, not factory to warehouse, and a loading port can be a transfer port.',
  'They show what changed, not why. Confirm with the company before acting on it.',
  'Goods bought inside the country, and shipments the data service does not hold, are missing.'];

class Problem extends Error { constructor(message, kind, extra) { super(message); this.kind = kind; Object.assign(this, extra); } }

// ------------------------------------------------ small helpers
const has = (o, k) => Object.prototype.hasOwnProperty.call(o, k);
const sum = list => list.reduce((a, b) => a + b, 0);
const words = s => s.split(/\s+/).filter(Boolean);
function rounded(x, n = 0) {  // exact halves go to the even digit, as in Python
  const tie = Math.abs(x * 2 ** (n + 1)) % 2 === 1;
  if (!tie) return Number(x.toFixed(n));
  const s = x * 10 ** n, low = Math.floor(s);
  return (low % 2 === 0 ? low : low + 1) / 10 ** n;
}
const fixed = (x, n) => rounded(x, n).toFixed(n);
const commas = (x, n = 0) => rounded(x, n).toLocaleString('en-US', {minimumFractionDigits: n, maximumFractionDigits: n});
const pct = x => fixed(x, 0) + '%';
function median(list) {
  const s = [...list].sort((a, b) => a - b), m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}
class Count extends Map {
  add(k, n = 1) { this.set(k, (this.get(k) || 0) + n); return this; }
  of(k) { return this.get(k) || 0; }
  ranked() { return [...this].sort((a, b) => b[1] - a[1]); }
  top() { return this.ranked()[0][0]; }
}
function group(map, k, make) { if (!map.has(k)) map.set(k, make()); return map.get(k); }
const order = (a, b) => a < b ? -1 : a > b ? 1 : 0;

// dates are whole days since 1970
const DAY = 86400000;
function day(y, m, d) {
  const t = new Date(Date.UTC(2000, m - 1, d)); t.setUTCFullYear(y, m - 1, d);
  return y >= 1 && m >= 1 && m <= 12 && d >= 1 && t.getUTCMonth() === m - 1 && t.getUTCDate() === d ? t.getTime() / DAY : null;
}
const iso = d => new Date(d * DAY).toISOString().slice(0, 10);
const fromIso = s => day(...s.split('-').map(Number));
const today = () => { const n = new Date(); return day(n.getFullYear(), n.getMonth() + 1, n.getDate()); };

// ------------------------------------------------ names
const plain = s => String(s).normalize('NFKD').replace(/[^\x00-\x7f]/g, '').toLowerCase()
  .replace(/&/g, ' and ').replace(/'/g, '').replace(/[^a-z0-9]+/g, ' ').trim();
function nameTokens(name) { const t = words(plain(name)), kept = t.filter(w => !LEGAL.has(w)); return kept.length ? kept : t; }
const keyOf = name => nameTokens(name).join(' ') || name.toLowerCase();
function trigrams(tokens) {
  const s = `  ${tokens.join(' ')} `, out = new Set();
  for (let i = 0; i < s.length - 2; i++) out.add(s.slice(i, i + 3));
  return out;
}
function alike(a, b) {
  if (!plain(a) || !plain(b)) return 0;
  const A = words(a), B = words(b), ta = trigrams(A), tb = trigrams(B), sa = new Set(A), sb = new Set(B);
  let score = 2 * [...ta].filter(x => tb.has(x)).length / (ta.size + tb.size);
  const shorter = sb.size < sa.size ? sb : sa;
  if ([...sa].every(x => sb.has(x)) || [...sb].every(x => sa.has(x)))
    score = Math.max(score, shorter.size > 1 ? 0.9 : [...shorter][0].length > 5 ? 0.75 : 0);
  return rounded(100 * score);
}

// ------------------------------------------------ opening files
function csvRows(content) {
  const start = content.split(/\r\n|\r|\n/).slice(0, 30).join('\n');
  const mark = [',', ';', '\t', '|'].reduce((best, c) => start.split(c).length > start.split(best).length ? c : best, ',');
  const rows = []; let row = [], cell = '', quoted = false, begun = false;
  const endCell = () => { row.push(cell); cell = ''; begun = false; };
  const endRow = () => { if (begun || cell || row.length) { endCell(); rows.push(row); } else rows.push([]); row = []; };
  for (let i = 0; i < content.length; i++) {
    const c = content[i];
    if (quoted) {
      if (c !== '"') cell += c;
      else if (content[i + 1] === '"') { cell += c; i++; }
      else quoted = false;
    } else if (c === '"' && !begun) quoted = begun = true;
    else if (c === mark) endCell();
    else if (c === '\n' || c === '\r') { if (c === '\r' && content[i + 1] === '\n') i++; endRow(); }
    else { cell += c; begun = true; }
  }
  if (begun || cell || row.length) endRow();
  return rows;
}

function decode(bytes) {
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return new TextDecoder('utf-16le').decode(bytes);
  if (bytes[0] === 0xfe && bytes[1] === 0xff) return new TextDecoder('utf-16be').decode(bytes);
  try { return new TextDecoder('utf-8', {fatal: true}).decode(bytes); } catch { return new TextDecoder('windows-1252').decode(bytes); }
}

async function unzip(bytes) {
  const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), files = new Map();
  let end = bytes.length - 22;
  while (end >= 0 && v.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw new Error('not a zip');
  for (let n = v.getUint16(end + 10, true), at = v.getUint32(end + 16, true); n--;) {
    if (v.getUint32(at, true) !== 0x02014b50) throw new Error('bad zip');
    const method = v.getUint16(at + 10, true), size = v.getUint32(at + 20, true), nameLength = v.getUint16(at + 28, true);
    const local = v.getUint32(at + 42, true), name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength));
    files.set(name, async () => {
      const from = local + 30 + v.getUint16(local + 26, true) + v.getUint16(local + 28, true), data = bytes.subarray(from, from + size);
      if (!method) return new TextDecoder().decode(data);
      if (method !== 8) throw new Error('unknown compression');
      return new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text();
    });
    at += 46 + nameLength + v.getUint16(at + 30, true) + v.getUint16(at + 32, true);
  }
  return files;
}

async function xlsxSheets(bytes) {
  const files = await unzip(bytes), out = [];
  const xml = async name => {
    const doc = new DOMParser().parseFromString(await files.get(name)(), 'application/xml');
    if (doc.getElementsByTagName('parsererror').length) throw new Error('bad xml');
    return doc;
  };
  const text = e => [...e.children].map(p => p.localName === 't' ? p.textContent
    : p.localName === 'r' ? [...p.children].filter(t => t.localName === 't').map(t => t.textContent).join('') : '').join('');
  const shared = files.has('xl/sharedStrings.xml') ? [...(await xml('xl/sharedStrings.xml')).getElementsByTagNameNS('*', 'si')].map(text) : [];
  const old = files.has('xl/workbook.xml') && /date1904="(1|true)"/.test(await files.get('xl/workbook.xml')());
  for (const name of [...files.keys()].filter(n => /^xl\/worksheets\/[^/]+\.xml$/.test(n)).sort(order)) {
    const rows = [...(await xml(name)).getElementsByTagNameNS('*', 'row')].map(r => {
      const row = [];
      for (const c of r.children) {
        const letters = /^[A-Z]+/.exec(c.getAttribute('r') || ''), kind = c.getAttribute('t');
        const at = letters ? [...letters[0]].reduce((a, l) => a * 26 + l.charCodeAt(0) - 64, 0) - 1 : row.length;
        while (row.length < at) row.push('');
        let value = '';
        for (const p of c.children) {
          if (p.localName === 'is') value = text(p);
          else if (p.localName === 'v' && kind !== 'e') {
            value = p.textContent;
            if (kind === 's') { value = shared[Number(value)]; if (value === undefined) throw new Error('bad text link'); }
            else if ((!kind || kind === 'n') && value) value = Number(value);
          }
        }
        row.push(value);
      }
      return row;
    });
    out.push({rows, shift: old ? 1462 : 0});
  }
  return out;
}

async function openFile(name, bytes) {
  const kind = (/\.[^.]+$/.exec(name.toLowerCase()) || [''])[0];
  if (['.csv', '.txt', '.tsv'].includes(kind)) return [{rows: csvRows(decode(bytes)), shift: 0}];
  if (kind !== '.xlsx' && kind !== '.xlsm')
    throw new Problem(`Cannot read ${kind || 'this'} files. Open it in Excel and save it as .xlsx or .csv.`);
  if (typeof DecompressionStream === 'undefined')
    throw new Problem('This browser is too old to open Excel files. Update it, or save the file as .csv.');
  try { return await xlsxSheets(bytes); } catch {
    throw new Problem('This Excel file could not be opened. If it has a password, save a copy without one.');
  }
}

// ------------------------------------------------ cells
const isNumber = v => typeof v === 'number';
const text = v => isNumber(v) ? String(v) : v.replace(/\s+/g, ' ').trim();
function number(v) {
  if (isNumber(v)) return v > 0 ? v : null;
  const m = /\d[\d,]*(?:\.\d+)?|\.\d+/.exec(v);
  return m && !v.slice(0, m.index).includes('-') ? Number(m[0].replace(/,/g, '')) || null : null;
}
function party(v) {
  const name = text(v), k = plain(name);
  return (UNNAMED.has(k) && /^[\x00-\x7f]*$/.test(name)) || /^(to )?(the )?order( of|$)/.test(k) ? '' : name;
}
function countryName(v) {
  const s = text(v);
  return UNNAMED.has(plain(s)) ? '' : s.length < 4 ? s.toUpperCase()
    : words(s).map(w => w[0].toUpperCase() + w.slice(1).toLowerCase()).join(' ');
}
const NUMERIC = /^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})(?!\d)/;
function findDayFirst(values, asked) {
  const pairs = values.filter(v => !isNumber(v)).map(v => NUMERIC.exec(v)).filter(Boolean).map(m => [Number(m[1]), Number(m[2])]);
  const d = pairs.some(p => p[0] > 12), m = pairs.some(p => p[1] > 12);
  if (d && m) throw new Problem('The date column mixes day/month/year and month/day/year, so the dates cannot be trusted.', 'columns');
  if (d || m) return d;
  const unclear = pairs.find(p => p[0] !== p[1]);
  if (asked === null && unclear) throw new Problem('Dates like 03/04/2026 could be 3 April or March 4.', 'dates');
  return Boolean(asked);
}
function readDate(v, dayFirst, shift) {
  if (isNumber(v)) {
    const n = Math.trunc(v);
    if (v >= 19000101 && v <= 21001231) return day(Math.trunc(n / 10000), Math.trunc(n / 100) % 100, n % 100);
    return v > 20000 && v < 80000 ? n + shift - 25569 : null;
  }
  v = v.trim();
  let m = /^(\d{4})[/.\-]?(\d{1,2})[/.\-]?(\d{1,2})(?!\d)/.exec(v);
  if (m) return day(Number(m[1]), Number(m[2]), Number(m[3]));
  m = NUMERIC.exec(v);
  if (m) {
    const year = Number(m[3]) + (m[3].length === 2 ? 2000 : 0);
    return dayFirst ? day(year, Number(m[2]), Number(m[1])) : day(year, Number(m[1]), Number(m[2]));
  }
  const word = /[A-Za-z]{3}/.exec(v), numbers = v.match(/\d+/g) || [];
  const month = word ? MONTHS.indexOf(word[0].toLowerCase()) + 1 : 0;
  if (!month || numbers.length < 2) return null;
  const year = Number(numbers[1]);
  return day(year + (year < 100 ? 2000 : 0), month, Number(numbers[0]));
}

// ------------------------------------------------ the file
function pickColumns(header, chosen) {  // chosen: {field: column number, or -1 for "not in this file"}
  const names = header.map(h => plain(text(h)));
  const bare = names.map(n => words(n).filter(w => !has(KG, w) && !CURRENCIES.has(w)).join(' '));
  const found = {};
  for (const [f, i] of Object.entries(chosen)) if (i >= 0 && i < header.length) found[f] = i;
  for (const [field, aliases] of Object.entries(COLUMNS)) {
    if (has(chosen, field)) continue;
    for (const alias of aliases) {
      const taken = new Set(Object.values(found)), at = names.findIndex((n, i) => (alias === n || alias === bare[i]) && !taken.has(i));
      if (at >= 0) { found[field] = at; break; }
    }
  }
  return found;
}

function readShipments(name, sheets, chosen = {}, dayFirst = null) {
  let best = {found: {}, size: 0, rows: null, at: 0, shift: 0}, widest = null;
  for (const {rows, shift} of sheets) rows.slice(0, 30).forEach((header, at) => {
    const found = pickColumns(header, {}), size = Object.keys(found).length, filled = header.filter(h => text(h)).length;
    if (size > best.size) best = {found, size, rows, at, shift};
    if (filled && (!widest || filled > widest.filled)) widest = {rows, at, shift, filled};
  });
  if (!best.rows && widest) best = {...widest, found: {}};
  const {rows, at, shift} = best;
  if (!rows) throw new Problem('This file is empty.');
  const header = rows[at], found = pickColumns(header, chosen), headers = header.map(text);
  const lacking = ['date', 'supplier'].filter(f => !has(found, f));
  if (lacking.length) throw new Problem(`Could not tell which column holds the ${lacking.join(' and the ')}.`, 'columns', {headers, found});
  const body = rows.slice(at + 1).filter(r => r.some(c => c !== ''));
  const cell = (r, f) => has(found, f) && found[f] < r.length ? r[found[f]] : '';
  const dates = body.map(r => cell(r, 'date')), notes = [], left = new Count(), seen = new Set(), out = [];
  try { dayFirst = findDayFirst(dates, dayFirst); } catch (e) { Object.assign(e, {headers, found}); throw e; }
  if (dates.some(isNumber) && dates.some(d => !isNumber(d) && NUMERIC.test(d)))
    notes.push('Some dates are real Excel dates and others are text. Excel may have swapped day and month in some of them, so ' +
      'check a few against the original file.');
  const heading = f => has(found, f) ? plain(headers[found[f]]) : '';
  const weightName = heading('weight'), namedUnit = words(weightName).find(w => has(KG, w)) || null;
  const quantity = ['quantity', 'qty', 'std quantity'];
  if (!quantity.includes(weightName) && headers.some(h => quantity.includes(plain(h))) && !heading('weight_unit').includes('weight'))
    delete found.weight_unit;
  const units = new Set(has(found, 'weight_unit') ? body.map(r => plain(text(cell(r, 'weight_unit')))).filter(Boolean) : []);
  const unitsKnown = [...units].some(u => has(KG, u));
  if (!namedUnit && !unitsKnown && /^(quantity|qty|std)/.test(weightName)) delete found.weight;
  const currency = (words(heading('value')).find(w => CURRENCIES.has(w)) || '').toUpperCase();
  const last = today(), masters = new Set(body.map(r => plain(text(cell(r, 'master_bol')))).filter(m => !UNNAMED.has(m)));
  for (const r of body) {
    const when = readDate(cell(r, 'date'), dayFirst, shift);
    if (when === null || when > last) { left.add(when === null ? 'no readable date' : 'a date in the future'); continue; }
    let bol = plain(text(cell(r, 'bol')));
    if (UNNAMED.has(bol)) bol = '';
    const line = JSON.stringify(Object.keys(found).map(f => text(cell(r, f))));
    if (bol && seen.has(line)) { left.add('an exact repeat of another row'); continue; }
    seen.add(line);
    if (masters.has(bol) && plain(text(cell(r, 'master_bol'))) !== bol) { left.add('a master bill already covered by its house bills'); continue; }
    let weight = number(cell(r, 'weight'));
    const unit = plain(text(cell(r, 'weight_unit')));
    if (weight && unitsKnown) weight = has(KG, unit) ? weight * KG[unit] : null;
    else if (weight && namedUnit) weight *= KG[namedUnit];
    const digits = text(cell(r, 'hs_code')).split(/[,;|/]| - /)[0].replace(/\D/g, '');
    out.push({date: when, bol, importer: party(cell(r, 'importer')), supplier: party(cell(r, 'supplier')),
      country: countryName(cell(r, 'country')), hs: ((digits.length % 2 ? '0' : '') + digits).slice(0, 6), product: text(cell(r, 'product')),
      weight, value: number(cell(r, 'value')), currency: text(cell(r, 'currency')).toUpperCase() || currency,
      loading_port: text(cell(r, 'loading_port')), arrival_port: text(cell(r, 'arrival_port')), carrier: text(cell(r, 'carrier'))});
  }
  if (!out.length) throw new Problem('No shipment rows with a readable date were found.' +
    (left.of('a date in the future') ? ' Every date is in the future.' : ''), 'columns', {headers, found});
  if (left.of('no readable date') > 0.2 * body.length)
    throw new Problem(`${left.of('no readable date')} of ${body.length} rows have no readable date in the column '${headers[found.date]}'.`,
      'columns', {headers, found});
  for (const [why, n] of left) notes.push(`${n} row${n === 1 ? '' : 's'} left out: ${why}.`);
  return {rows: out, headers, found, info: {file: name, rows_read: body.length, notes, weight_unit: namedUnit || unitsKnown ? 'kg' : '',
    columns_used: Object.fromEntries(Object.entries(found).map(([f, i]) => [f, headers[i]]))}};
}

// ------------------------------------------------ analysis
function joinShipments(rows) {
  const found = new Map();
  for (const r of rows) {
    const buyer = keyOf(r.importer), seller = r.supplier ? keyOf(r.supplier) : HIDDEN;
    const key = JSON.stringify(r.bol ? [buyer, seller, r.bol] : [buyer, seller, r.date, r.loading_port, r.arrival_port]);
    group(found, key, () => ({...r, buyer, seller, lines: []})).lines.push(r);
  }
  return [...found.values()];
}

function listImporters(rows) {
  const found = new Map();
  for (const s of joinShipments(rows)) if (s.importer) {
    const x = group(found, s.buyer, () => ({names: new Count(), n: 0, last: s.date}));
    x.names.add(s.importer); x.n++; x.last = Math.max(x.last, s.date);
  }
  return [...found].sort((a, b) => b[1].n - a[1].n).map(([key, x]) => ({key, company: x.names.top(), shipments: x.n, last_shipment: iso(x.last)}));
}

function analyse(file, buyer) {  // buyer: an importer key from listImporters, or null when the file has no importer column
  const {rows, info} = file, notes = [...info.notes], asOf = rows.reduce((m, r) => Math.max(m, r.date), -Infinity);
  const first = rows.reduce((m, r) => Math.min(m, r.date), Infinity), picked = buyer === null ? '' : buyer;
  const everyone = joinShipments(rows), own = everyone.filter(s => s.buyer === picked), labels = new Count(), names = new Map();
  if (buyer !== null) for (const r of rows) if (r.importer) group(names, keyOf(r.importer), () => new Count()).add(r.importer);
  if (names.has(picked)) for (const [n, c] of names.get(picked)) labels.add(n, c);
  const oneCompany = new Set(everyone.map(s => s.buyer).filter(Boolean)).size < 2;
  const others = [...names.keys()].filter(k => k !== picked && alike(k, picked) >= ALIKE).map(k => names.get(k).top());
  if (others.length) notes.push('Similar importer names that were not included: ' + others.slice(0, 8).join('; ') + '.');

  // periods
  const span = asOf - first;
  let days, period, before;
  if (span >= 2 * YEAR - 30) [days, period, before] = [YEAR, 'latest 12 months', '12 months before'];
  else if (span >= 180) {
    days = Math.floor(span / 2);
    const months = Math.max(3, rounded(days / 30.4));
    [period, before] = [`latest ${months} months`, `${months} months before`];
    notes.push(`The file covers about ${rounded(span / 30.4)} months, so the two halves are compared. A change may only be the season. ` +
      'Use 24 months for a fair comparison.');
  } else {
    [days, period, before] = [Math.max(span + 1, 1), 'whole file', null];
    notes.push('The file covers under 6 months, so changes over time cannot be shown. Use 24 months.');
  }
  const cut = asOf - days, now = own.filter(s => s.date > cut);
  const then = before ? own.filter(s => s.date > cut - days && s.date <= cut) : [];
  const comparable = now.length >= FEW && then.length >= FEW, both = [...now, ...then];
  if (before && !comparable) notes.push(`Only ${now.length} shipments in the ${period} and ${then.length} in the ${before}: too few to judge changes.`);

  // what shares are based on
  const lines = both.flatMap(s => s.lines), filled = f => lines.length ? lines.filter(x => x[f]).length / lines.length : 0;
  const currencies = new Set(lines.filter(x => x.value).map(x => x.currency));
  const measure = filled('weight') >= 0.9 ? 'weight' : 'shipments', currency = currencies.size === 1 ? [...currencies][0] : '';
  const priced = filled('value') >= 0.5 && filled('weight') >= 0.5 && currencies.size === 1;
  const unit = measure === 'weight' ? info.weight_unit : 'shipments';
  if (measure === 'shipments' && filled('weight'))
    notes.push(`Only ${pct(100 * filled('weight'))} of rows have a usable weight, so shares count shipments instead.`);
  if (measure === 'weight' && !info.weight_unit)
    notes.push('The file does not say the weight unit. Shares are right only if every row uses the same one.');
  const sellers = new Map();
  for (const s of everyone) group(sellers, s.seller, () => new Count()).add(s.supplier || HIDDEN);
  const label = k => sellers.get(k).top();
  const amount = (s, part) => measure === 'shipments' ? 1 : sum((part || s.lines).map(x => x.weight || 0));
  const share = (a, total) => total ? rounded(100 * a / total, 1) : 0;
  function totals(list, by) {
    const out = new Count();
    for (const s of list) {
      const parts = new Map();
      for (const line of s.lines) group(parts, by(s, line), () => []).push(line);
      for (const [k, part] of parts) out.add(k, amount(s, part));
    }
    return out;
  }
  function compare(by, sortName = k => k) {
    const a = totals(now, by), b = totals(then, by);
    const allA = measure === 'shipments' ? now.length : sum([...a.values()]), allB = measure === 'shipments' ? then.length : sum([...b.values()]);
    return [...new Set([...a.keys(), ...b.keys()])].filter(k => a.of(k) > 0 || b.of(k) > 0)
      .map(k => ({k, now: share(a.of(k), allA), then: then.length ? share(b.of(k), allB) : null, a: a.of(k), b: b.of(k)}))
      .sort((x, y) => y.now - x.now || (y.then || 0) - (x.then || 0) || order(sortName(x.k), sortName(y.k)));
  }
  const productKey = line => line.hs || words(plain(line.product)).slice(0, 6).join(' ') || '?';

  // suppliers
  const suppliers = compare(s => s.seller).map(({k, now: share_now, then: share_before}) => {
    const mine = own.filter(s => s.seller === k), dates = [...new Set(mine.map(s => s.date))].sort((a, b) => a - b);
    const gaps = dates.slice(1).map((d, i) => d - dates[i]), usual = gaps.length ? rounded(median(gaps)) : null;
    const silent = asOf - dates[dates.length - 1], named = k !== HIDDEN;
    let status = null;
    if (named && comparable) {
      if (dates.length >= 3 && silent > Math.max(90, 2 * usual)) status = 'Stopped?';
      else if (dates[0] > cut) status = 'New';
      else if (Math.abs(share_now - share_before) >= SHIFT) status = share_now > share_before ? 'Growing' : 'Shrinking';
      else status = 'Steady';
    }
    const recent = now.filter(s => s.seller === k).flatMap(s => s.lines).filter(x => x.value && x.weight), weight = sum(recent.map(x => x.weight));
    const countries = new Count(); mine.forEach(s => countries.add(s.country));
    return {key: k, supplier: label(k), country: countries.top() || null, share_now, share_before,
      shipments_now: now.filter(s => s.seller === k).length, first_shipment: iso(dates[0]), last_shipment: iso(dates[dates.length - 1]),
      usual_days_between: usual, days_since_last: silent, status,
      value_per_weight_unit: priced && weight ? rounded(sum(recent.map(x => x.value)) / weight, 2) : null,
      may_be_a_forwarder: named && words(plain(label(k))).some(w => FORWARDER.has(w))};
  });
  for (const a of suppliers.filter(x => x.status === 'Stopped?')) for (const b of suppliers.filter(x => x.status === 'New'))
    if (alike(a.key, b.key) >= ALIKE) notes.push(`'${a.supplier}' and '${b.supplier}' have similar names. They may be one supplier, so check ` +
      'before calling this a change.');

  const countries = compare(s => s.country || '?').map(x => ({country: x.k, share_now: x.now, share_before: x.then, amount_now: rounded(x.a),
    amount_before: rounded(x.b)}));
  const routeKey = s => JSON.stringify([s.country || '?', s.loading_port || '?', s.arrival_port || '?']);
  const routes = compare(routeKey, k => `('${JSON.parse(k).join("', '")}')`).map(x => {
    const [from_country, loading_port, arrival_port] = JSON.parse(x.k), carriers = new Count();
    both.forEach(s => { if (s.carrier && routeKey(s) === x.k) carriers.add(s.carrier); });
    return {from_country, loading_port, arrival_port, share_now: x.now, share_before: x.then, main_carrier: carriers.size ? carriers.top() : null};
  });
  const described = new Map();
  own.forEach(s => s.lines.forEach(l => group(described, productKey(l), () => new Count()).add(l.product)));
  const products = compare((_, l) => productKey(l)).map(x => ({hs_code: /^\d+$/.test(x.k) ? x.k : null,
    product: [...described.get(x.k).top()].slice(0, 120).join('') || null, share_now: x.now, share_before: x.then, amount_now: rounded(x.a),
    amount_before: rounded(x.b), growth_percent: x.b && comparable ? rounded(100 * (x.a / x.b - 1)) : null}));

  // order rhythm
  let rhythm = null;
  const orderDays = [...new Set(now.map(s => s.date))].sort((a, b) => a - b);
  if (orderDays.length >= 6) {
    const usual = rounded(median(orderDays.slice(1).map((d, i) => d - orderDays[i]))), latest = orderDays[orderDays.length - 1];
    rhythm = {usual, last: latest, next: usual >= 7 ? latest + usual : null};
  }

  // other buyers and partners
  const mine = new Set(suppliers.filter(x => x.key !== HIDDEN && !x.may_be_a_forwarder).map(x => x.key)), known = new Set(suppliers.map(x => x.key));
  const goods = new Set(now.flatMap(s => s.lines.map(productKey))); goods.delete('?');
  const buyers = new Map(), partners = new Map();
  for (const s of everyone) {
    if (s.date <= cut || s.buyer === picked) continue;
    const same = [...new Set(s.lines.map(productKey))].filter(p => goods.has(p));
    if (s.buyer && (mine.has(s.seller) || same.length)) {
      const b = group(buyers, s.buyer, () => ({names: new Count(), shared: new Set(), same: new Set(), n: 0}));
      b.names.add(s.importer); b.n++; same.forEach(p => b.same.add(p)); if (mine.has(s.seller)) b.shared.add(s.seller);
    }
    if (same.length && s.seller !== HIDDEN && !known.has(s.seller)) {
      const p = group(partners, s.seller, () => ({country: s.country, same: new Set(), buyers: new Set(), n: 0}));
      same.forEach(x => p.same.add(x)); if (s.buyer) p.buyers.add(s.buyer); p.n++;
    }
  }
  const other_buyers = [...buyers.values()].sort((a, b) => b.shared.size - a.shared.size || b.n - a.n).slice(0, 15).map(b => ({
    company: b.names.top(), shared_suppliers: [...b.shared].map(label).sort(order), same_products: [...b.same].sort(order), shipments: b.n}));
  const possible_partners = [...partners].sort((a, b) => b[1].n - a[1].n).slice(0, 15).map(([k, p]) => ({
    supplier: label(k), country: p.country || null, same_products: [...p.same].sort(order), buyers_in_file: p.buyers.size, shipments: p.n}));

  // findings
  const findings = [], tell = (finding, evidence, action) => findings.push({finding, evidence, action});
  if (comparable) {
    const moves = countries.filter(c => c.country !== '?').map(c => ({...c, by: c.share_now - c.share_before}));
    if (moves.length) {
      const up = moves.reduce((m, c) => c.by > m.by ? c : m), down = moves.reduce((m, c) => c.by < m.by ? c : m);
      if (up.by >= SHIFT && down.by <= -SHIFT) tell(`Buying is moving from ${down.country} to ${up.country}`,
        `${down.country} went from ${pct(down.share_before)} to ${pct(down.share_now)}, and ${up.country} from ${pct(up.share_before)} to ${pct(up.share_now)}.`,
        `If you can supply from ${up.country}, contact them while they are still switching.`);
    }
    for (const x of suppliers) {
      const held = Math.max(x.share_before, x.share_now);
      if (x.status === 'Stopped?' && held >= SHIFT) tell(`${x.supplier} may have stopped supplying`,
        `Last shipment ${x.days_since_last} days ago. It used to ship about every ${x.usual_days_between} days and held ${pct(held)}.`,
        'Ask whether they still need those products, and offer to fill the gap.');
    }
    const fresh = suppliers.filter(x => x.status === 'New');
    if (fresh.length) tell(`They started with ${fresh.length} new supplier${fresh.length > 1 ? 's' : ''}`,
      fresh.slice(0, 4).map(x => `${x.supplier} (${x.country || 'country not given'}) since ${x.first_shipment}, now ${pct(x.share_now)}`).join('; ') + '.',
      'They are open to new suppliers, so an introduction now is well timed.');
  }
  const main = suppliers.find(x => x.key !== HIDDEN);
  if (main && now.length >= FEW && main.share_now >= RELIANCE) tell(`They rely on one supplier, ${main.supplier}`,
    `It supplied ${pct(main.share_now)} in the ${period}.`, 'Offer yourself as a backup supplier to lower their risk.');
  for (const p of products.filter(p => (p.growth_percent || 0) >= 25 && p.share_now >= SHIFT && (p.product || p.hs_code)).sort((a, b) => b.growth_percent - a.growth_percent).slice(0, 2))
    tell(`They are buying more ${[...(p.product || 'HS ' + p.hs_code).toLowerCase()].slice(0, 60).join('')}`,
      `Up ${p.growth_percent}% on the ${before}, now ${pct(p.share_now)} of imports.`, 'Lead with this product in your first message.');
  if (rhythm && rhythm.next !== null) {
    const late = rhythm.next < asOf;
    tell(`The next shipment ${late ? 'looks late' : 'can be estimated'}`, `They receive one about every ${rhythm.usual} days. The last was ` +
      `${iso(rhythm.last)}, so the next was due${late ? '' : ' about'} ${iso(rhythm.next)}.`, 'Orders are placed weeks before arrival, so contact them well ahead.');
  }

  // notes
  if (suppliers.some(x => x.may_be_a_forwarder)) notes.push("Suppliers marked 'freight company?' probably moved the goods but did not make them.");
  const hidden = suppliers.find(x => x.key === HIDDEN);
  if (hidden && hidden.share_now) notes.push(`${pct(hidden.share_now)} of imports in the ${period} have a hidden supplier name.` +
    (comparable && hidden.share_now - hidden.share_before >= SHIFT ? ' That share has grown, so a supplier that looks stopped may only be hidden now.' : ''));
  if (oneCompany) notes.push('The file holds one importer, so it cannot suggest other buyers or partners, or show that this company stopped importing altogether.');
  if (today() - asOf > 90) notes.push(`The newest data is from ${iso(asOf)}, so the picture may have changed since.`);
  if (!priced) notes.push('No price comparison: the file has no usable value and weight together. US sea shipment records usually leave out the price.');

  // timeline
  const step = days / 4, count = before ? 8 : 4, both_ = c => sum(countries.filter(x => x.country === c).map(x => x.amount_now + x.amount_before));
  const top = countries.map(c => c.country).filter(c => c !== '?').sort((a, b) => both_(b) - both_(a)).slice(0, 3);
  const series = countries.length > top.length ? [...top, 'Other'] : top;
  const timeline = Array.from({length: count}, (_, i) => ({ending: asOf - rounded(step * (count - 1 - i)), amounts: new Map(series.map(c => [c, 0]))}));
  for (const s of both) {
    const q = timeline[count - 1 - Math.min(count - 1, Math.trunc((asOf - s.date) / step))].amounts, c = top.includes(s.country) ? s.country : 'Other';
    q.set(c, (q.get(c) || 0) + amount(s));
  }
  return {company: labels.size ? labels.top() : 'Company in this file', report_date: asOf, period, compared_with: before, measure, unit,
    shipments_now: now.length, shipments_before: before ? then.length : null, total_now: rounded(sum(now.map(s => amount(s)))),
    total_before: before ? rounded(sum(then.map(s => amount(s)))) : null, findings, suppliers, countries, routes, products, other_buyers,
    possible_partners, columns_used: info.columns_used, rows_read: info.rows_read, file: info.file, notes: [...notes, ...LIMITS], timeline, currency,
    weight_unit: info.weight_unit};
}

// ------------------------------------------------ the report as a page
const escape_ = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;');
function niceDay(d) {
  const [y, m, n] = iso(d).split('-');
  return `${Number(n)} ${monthName(m)} ${y}`;
}
const monthName = m => MONTHS[m - 1][0].toUpperCase() + MONTHS[m - 1].slice(1);
const percent = v => v === null ? '–' : v > 0 && v < 1 ? 'under 1%' : pct(v);
function change(now, before) {
  if (before === null) return '–';
  const points = rounded(now) - rounded(before);
  return points ? `${points > 0 ? '▲' : '▼'} ${Math.abs(points)} pts` : 'no change';
}
function table(heads, rows) {
  return '<div class="scroll"><table><thead><tr>' + heads.map(([h, c]) => `<th class="${c}" scope="col">${escape_(h)}</th>`).join('') + '</tr></thead><tbody>' +
    rows.map(r => '<tr>' + r.map((v, i) => `<td class="${heads[i][1]}">${escape_(v)}</td>`).join('') + '</tr>').join('') + '</tbody></table></div>';
}
const section = (title, intro, body) => `<section><h2>${escape_(title)}</h2><p class="soft">${escape_(intro)}</p>${body}</section>`;
const capital = s => s[0].toUpperCase() + s.slice(1).toLowerCase();

function chart(timeline, amount, scale, axis, period, before) {
  const names = [...timeline[0].amounts.keys()], colour = {};
  names.forEach((n, i) => { colour[n] = n !== 'Other' && i < 3 ? `var(--series-${i + 1})` : 'var(--other)'; });
  const highest = Math.max(...timeline.map(q => sum([...q.amounts.values()]))) / scale || 1;
  const size = 10 ** Math.floor(Math.log10(highest / 4 || 1));
  let step = size * [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find(m => size * m * 4 >= highest);
  if (axis === 'shipments') step = Math.ceil(step);
  const left = 58, top = 26, height = 210, width = 720, slot = (width - left - 8) / timeline.length, base = top + height;
  const y = v => base - height * v / (4 * step), parts = [`<text x="${left - 8}" y="12" text-anchor="end">${escape_(axis)}</text>`];
  for (let i = 0; i < 5; i++) parts.push(`<line x1="${left}" x2="${width}" y1="${fixed(y(i * step), 1)}" y2="${fixed(y(i * step), 1)}" ` +
    `stroke="var(--${i ? 'grid' : 'axis'})"/><text x="${left - 8}" y="${fixed(y(i * step) + 4, 1)}" text-anchor="end">` +
    `${Number((i * step).toPrecision(10)).toLocaleString('en-US', {maximumFractionDigits: 10})}</text>`);
  timeline.forEach((q, i) => {
    const middle = left + slot * (i + 0.5), shown = [...q.amounts].filter(([, v]) => v), x = fixed(middle - 12, 1);
    let at = 0, drawn = '';
    shown.forEach(([n, v], j) => {
      const low = y(at) - (j ? 2 : 0), high = y(at + v / scale);
      at += v / scale;
      const tall = Math.max(low - high, 1), r = j === shown.length - 1 ? Math.min(4, tall) : 0;
      drawn += `<path d="M${x},${fixed(low, 1)}v${fixed(-(tall - r), 1)}q0,${fixed(-r, 1)} ${r},${fixed(-r, 1)}h${fixed(24 - 2 * r, 1)}` +
        `q${r},0 ${r},${fixed(r, 1)}v${fixed(tall - r, 1)}z" fill="${colour[n]}"/>`;
    });
    const head = (timeline.length === 8 && period === 'latest 12 months' ? '3 months to ' : 'Period to ') + niceDay(q.ending);
    const tip = escape_([head, ...(shown.length ? shown.map(([n, v]) => `${amount(v)}  ${n}`) : ['No shipments'])].join('\n'));
    const [yy, mm] = iso(q.ending).split('-');
    parts.push(`<g class="col" tabindex="0" role="img" aria-label="${tip}" data-tip="${tip}"><rect class="hit" x="${fixed(middle - slot / 2, 1)}" ` +
      `y="${top}" width="${fixed(slot, 1)}" height="${height}" opacity="0"/>${drawn}</g><text x="${fixed(middle, 1)}" y="${base + 18}" ` +
      `text-anchor="middle">${monthName(mm)} ${yy}</text>`);
  });
  if (before) {
    const half = left + slot * timeline.length / 2;
    parts.push(`<line x1="${fixed(half, 1)}" x2="${fixed(half, 1)}" y1="${top}" y2="${base + 42}" stroke="var(--axis)"/>`);
    for (const [x, w] of [[left + slot * timeline.length / 4, before], [half + slot * timeline.length / 4, period]])
      parts.push(`<text x="${fixed(x, 1)}" y="${base + 40}" text-anchor="middle">${escape_(capital(w))}</text>`);
  }
  return `<div class="legend">${names.map(n => `<span><i style="background:${colour[n]}"></i>${escape_(n)}</span>`).join('')}</div>` +
    `<div class="scroll"><svg viewBox="0 0 ${width} ${base + 50}" role="group" aria-label="Imports by supplier country over time">${parts.join('')}</svg></div>` +
    '<details><summary>Show the numbers</summary>' + table([['Period to', 'day'], ...names.map(n => [n, 'n'])],
      timeline.map(q => [niceDay(q.ending), ...[...q.amounts.values()].map(amount)])) + '</details>';
}

function reportBody(r, isSample) {
  const {measure, period, compared_with: before, suppliers} = r;
  const tonnes = measure === 'weight' && r.weight_unit === 'kg' && Math.max(...r.timeline.map(q => sum([...q.amounts.values()]))) >= 10000;
  const scale = tonnes ? 1000 : 1, unit = tonnes ? 'tonnes' : r.unit || measure;
  const amount = v => `${commas(v / scale, v / scale >= 10 || !v || measure === 'shipments' ? 0 : 1)} ${unit}`;
  const unknown = v => v === '?' || v === null ? 'not given' : v, when = s => niceDay(fromIso(s));
  const tiles = [['Shipments', commas(r.shipments_now), before ? `${commas(r.shipments_before)} in the ${before}` : '']];
  if (measure !== 'shipments') tiles.push(['Total ' + measure, amount(r.total_now), before ? `${amount(r.total_before)} in the ${before}` : '']);
  tiles.push(['Named suppliers', String(suppliers.filter(s => s.shipments_now && s.supplier !== HIDDEN).length), `in the ${period}`]);
  if (suppliers.length) tiles.push(["Largest supplier's share", percent(suppliers[0].share_now), suppliers[0].supplier]);
  const out = [isSample ? '<span class="sample">Made-up sample data</span>' : '', `<h1>${escape_(r.company)}</h1>`,
    `<p class="soft">Supply chain report to ${niceDay(r.report_date)}. Shows the ${escape_(period)}${before ? `, compared with the ${escape_(before)}` : ''}.</p>`,
    '<div class="tiles">' + tiles.map(([a, b, c]) => `<div><span class="soft">${escape_(a)}</span><b>${escape_(b)}</b><span class="soft">${escape_(c)}</span></div>`).join('') + '</div>'];
  out.push(r.findings.length ? '<section><h2>What stands out</h2><ol class="found">' + r.findings.map(f => `<li><b>${escape_(f.finding)}</b>${escape_(f.evidence)}` +
    `<p class="do soft">What you could do: ${escape_(f.action)}</p></li>`).join('') + '</ol></section>'
    : section('What stands out', 'No clear change or sales opening was found in this data.', ''));
  const share = `Share of ${measure}` + (measure === 'shipments' ? ' (number of shipments)' : '');
  const pair = [[capital(period), 'n'], ...(before ? [[capital(before), 'n'], ['Change', 'n']] : [])];
  const both = x => [percent(x.share_now), ...(before ? [percent(x.share_before), change(x.share_now, x.share_before)] : [])];
  out.push(section('Where they buy from', `Imports by supplier country, in ${unit}.`, chart(r.timeline, amount, scale, unit, period, before) + '<br>' +
    table([['Country', ''], ...pair], r.countries.map(c => [unknown(c.country), ...both(c)]))));
  const priced = suppliers.some(s => s.value_per_weight_unit);
  const heads = [['Supplier', ''], ['Country', ''], ...pair, ['First seen', 'day'], ['Last shipment', 'day'], ['Usual gap', 'n'], ...(before ? [['Status', '']] : []),
    ...(priced ? [[`${r.currency} per ${r.weight_unit || 'unit of weight'}`, 'n']] : [])];
  out.push(section('Their suppliers', `${share}. First seen means first in this file.` + (suppliers.length > 40 ? ` The ${suppliers.length - 40} smallest are not shown.` : ''),
    table(heads, suppliers.slice(0, 40).map(s => [s.supplier + (s.may_be_a_forwarder ? ' (freight company?)' : ''), unknown(s.country), ...both(s), when(s.first_shipment),
      when(s.last_shipment), s.usual_days_between ? `${s.usual_days_between} days` : '–', ...(before ? [s.status || '–'] : []),
      ...(priced ? [s.value_per_weight_unit ? commas(s.value_per_weight_unit, 2) : '–'] : [])]))));
  const used = r.columns_used;
  if (has(used, 'loading_port') || has(used, 'arrival_port')) out.push(section('The route', `${share}, by route.`, table([['From', ''], ['Loading port', ''], ['Arrival port', ''],
    ['Main shipping line', ''], ...pair], r.routes.slice(0, 15).map(x => [unknown(x.from_country), unknown(x.loading_port), unknown(x.arrival_port), x.main_carrier || '–', ...both(x)]))));
  if (has(used, 'product') || has(used, 'hs_code')) out.push(section('What they buy', share + '.', table([['Product', ''], ['HS code', ''], ...pair, ['Amount', 'n']],
    r.products.slice(0, 15).map(x => [unknown(x.product), x.hs_code || '–', ...both(x), amount(x.amount_now)]))));
  if (r.other_buyers.length) out.push(section('Other companies to contact', `Other importers in this file who use the same suppliers or buy the same products, in the ${period}.`,
    table([['Company', ''], ['Suppliers in common', ''], ['Same products (HS)', ''], ['Shipments', 'n']],
      r.other_buyers.map(x => [x.company, x.shared_suppliers.join(', ') || '–', x.same_products.join(', ') || '–', x.shipments]))));
  if (r.possible_partners.length) out.push(section('Possible partners', 'Suppliers of the same products that this company has not bought from in this file.',
    table([['Supplier', ''], ['Country', ''], ['Same products (HS)', ''], ['Buyers in file', 'n'], ['Shipments', 'n']],
      r.possible_partners.map(x => [x.supplier, unknown(x.country), x.same_products.join(', '), x.buyers_in_file, x.shipments]))));
  out.push(`<section><h2>Before you rely on this</h2><ul>${r.notes.map(n => `<li>${escape_(n)}</li>`).join('')}</ul><details><summary>Which columns were used from ` +
    `${escape_(r.file)} (${commas(r.rows_read)} rows)</summary>${table([['Used for', ''], ['Column in your file', '']],
      Object.entries(used).map(([f, h]) => [f.replace(/_/g, ' ').replace(/bol/g, 'bill of lading'), h]))}</details></section>`);
  return out.join('');
}

const reportPage = (r, isSample) => '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
  `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">` +
  `<title>${escape_(r.company)} supply chain report</title><style>${STYLE}</style></head><body><main>${reportBody(r, isSample)}</main>` +
  `<div id="tip" role="status"></div><script>${TIPS}</` + 'script></body></html>';
