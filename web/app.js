// The page around report.js: choose a file, then a company, then read, save or print the report.
'use strict';
const $ = id => document.getElementById(id);
const FIELDS = {date: 'Arrival date (required)', supplier: 'Supplier (required)', importer: 'Importer or buyer', country: 'Supplier country', product: 'Product description',
  hs_code: 'HS code', weight: 'Weight', value: 'Value', loading_port: 'Loading port', arrival_port: 'Arrival port', carrier: 'Shipping line', bol: 'Bill of lading number'};
const state = {name: '', sheets: null, chosen: {}, dayFirst: null, file: null, importers: [], result: null, sample: false};
const show = (...ids) => { for (const id of ['start', 'busy', 'problem', 'dates', 'columns', 'choose', 'actions']) $(id).hidden = !ids.includes(id); };

function clearReport() { $('report').replaceChildren(); state.result = null; document.title = 'Company supply chain report'; }

function fillColumns(headers, found) {
  $('fields').replaceChildren(...Object.entries(FIELDS).map(([field, title]) => {
    const label = document.createElement('label'), select = document.createElement('select');
    select.dataset.field = field;
    select.append(new Option('Not in this file', -1), ...headers.map((h, i) => new Option(h || `(column ${i + 1}, no name)`, i)));
    select.value = has(found, field) ? found[field] : -1;
    label.append(title, select);
    return label;
  }));
}

function fail(e) {
  clearReport();
  if (!(e instanceof Problem)) { console.error(e); e = new Problem('Something in this file could not be read. Try saving it as .csv from Excel.'); }
  $('message').textContent = e.message;
  const ids = ['start', 'problem'];
  if (e.kind === 'dates') ids.push('dates');
  if (e.headers && e.kind !== 'dates') { fillColumns(e.headers, e.found); ids.push('columns'); }
  show(...ids);
}

function analyseFile() {
  clearReport();
  try {
    state.file = readShipments(state.name, state.sheets, state.chosen, state.dayFirst);
    fillColumns(state.file.headers, state.file.found);
    if (!has(state.file.found, 'importer')) return openReport(null);
    state.importers = listImporters(state.file.rows);
    if (!state.importers.length) throw new Problem('The importer names in this file are empty or hidden.', 'columns', state.file);
    $('summary').textContent = `${state.file.info.rows_read.toLocaleString('en-US')} rows read from ${state.name}. ` +
      `${state.importers.length.toLocaleString('en-US')} ${state.importers.length === 1 ? 'importer' : 'importers'} found.`;
    $('search').value = '';
    listCompanies();
    show('start', 'choose');
    $('choose').scrollIntoView({block: 'nearest'});
  } catch (e) { fail(e); }
}

function listCompanies() {
  const wanted = words(plain($('search').value)), found = state.importers.filter(x => { const n = plain(x.company) + ' ' + plain(x.key); return wanted.every(w => n.includes(w)); });
  $('list').replaceChildren(...found.slice(0, 100).map(x => {
    const item = document.createElement('li'), button = document.createElement('button'), name = document.createElement('span'), count = document.createElement('span');
    button.type = 'button'; name.textContent = x.company; count.className = 'soft';
    count.textContent = `${x.shipments.toLocaleString('en-US')} ${x.shipments === 1 ? 'shipment' : 'shipments'}`;
    button.append(name, count);
    button.addEventListener('click', () => { try { openReport(x.key); } catch (e) { fail(e); } });
    item.append(button);
    return item;
  }));
  $('more').textContent = !found.length ? 'No company matches that name.' : found.length > 100 ? `Showing 100 of ${found.length.toLocaleString('en-US')}. Type a name to narrow the list.` : '';
}

function openReport(key) {
  state.result = analyse(state.file, key);
  $('report').innerHTML = reportBody(state.result, state.sample);  // every value from the file is escaped in report.js
  document.title = `${state.result.company} supply chain report`;
  addTips($('report'));
  show('actions');
  $('back').hidden = key === null;
  scrollTo(0, 0);
}

function addTips(root) {
  const tip = $('tip');
  for (const c of root.querySelectorAll('.col')) {
    const at = (x, y) => {
      tip.textContent = c.dataset.tip; tip.style.display = 'block';
      tip.style.left = Math.max(8, Math.min(x + 14, innerWidth - tip.offsetWidth - 8)) + 'px';
      tip.style.top = Math.max(8, Math.min(y + 14, innerHeight - tip.offsetHeight - 8)) + 'px';
    };
    c.addEventListener('pointermove', e => at(e.clientX, e.clientY));
    c.addEventListener('focus', () => { const r = c.getBoundingClientRect(); at(r.right, r.top); });
    for (const end of ['pointerleave', 'blur']) c.addEventListener(end, () => { tip.style.display = 'none'; });
  }
}

async function load(name, bytes, sample = false) {
  Object.assign(state, {name, sample, chosen: {}, dayFirst: null, file: null});
  clearReport();
  show('start', 'busy');
  await new Promise(done => setTimeout(done, 30));  // lets "Reading the file" appear first
  try { state.sheets = await openFile(name, bytes); } catch (e) { return fail(e); }
  analyseFile();
}
async function take(file) {
  if (!file) return;
  try { await load(file.name, new Uint8Array(await file.arrayBuffer())); } catch (e) { fail(e); }
}

$('file').addEventListener('change', e => { take(e.target.files[0]); e.target.value = ''; });
addEventListener('dragover', e => { e.preventDefault(); $('drop').classList.add('over'); });
addEventListener('dragleave', () => $('drop').classList.remove('over'));
addEventListener('drop', e => { e.preventDefault(); $('drop').classList.remove('over'); take(e.dataTransfer.files[0]); });
$('sample').addEventListener('click', () => load('shipments_sample.csv', new TextEncoder().encode($('sample-data').textContent), true));
$('search').addEventListener('input', listCompanies);
$('fix').addEventListener('click', () => { show('start', 'columns'); $('columns').scrollIntoView({block: 'nearest'}); });
$('apply').addEventListener('click', () => {
  state.chosen = Object.fromEntries([...$('fields').querySelectorAll('select')].map(s => [s.dataset.field, Number(s.value)]));
  analyseFile();
});
$('dates').addEventListener('click', e => { if (e.target.dataset.first) { state.dayFirst = e.target.dataset.first === '1'; analyseFile(); } });
$('back').addEventListener('click', () => { clearReport(); show('start', 'choose'); });
$('again').addEventListener('click', () => { clearReport(); show('start'); });
$('print').addEventListener('click', () => print());
$('save').addEventListener('click', () => {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([reportPage(state.result, state.sample)], {type: 'text/html'}));
  link.download = `${plain(state.result.company).replace(/ /g, '-').slice(0, 60) || 'company'}-${iso(state.result.report_date)}.html`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
});
