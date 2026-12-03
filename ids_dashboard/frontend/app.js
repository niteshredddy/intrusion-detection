/* IDS-MTran dashboard – plain JS, no build step. */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const ATK_COLORS = ['#f85149', '#f0883e', '#bc8cff', '#58a6ff', '#d29922', '#39c5cf', '#db61a2', '#ffa657', '#a5d6ff', '#e3b341', '#ff7b72', '#7d8cff'];
const isNormal = n => /^(normal|benign)$/i.test(String(n));
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const pct = (v, d = 1) => (v == null ? '–' : (v * 100).toFixed(d) + '%');
const fmt = v => (v == null ? '–' : Number(v).toLocaleString());

let models = [], cur = null, es = null, running = false, burstTimer = null;
let st = fresh(), charts = {}, lastRows = [];
function fresh() { return {n: 0, normal: 0, threats: 0, correct: 0, labelled: 0, conf: 0, byType: {}, recent: [], bucket: {n: 0, t: 0}, line: []}; }

function colorFor(name) {
  if (isNormal(name)) return '#3fb950';
  const atk = (cur ? cur.classes : []).filter(c => !isNormal(c));
  const i = atk.indexOf(name);
  return ATK_COLORS[(i < 0 ? 0 : i) % ATK_COLORS.length];
}
const badge = n => `<span class="badge" style="background:${colorFor(n)}22;color:${colorFor(n)};border:1px solid ${colorFor(n)}66">${esc(n)}</span>`;
const flowText = p => esc(Object.entries(p || {}).map(([k, v]) => `${k}=${v}`).join('  '));
const confBar = c => `<span class="confbar"><i style="width:${(c * 100).toFixed(0)}%"></i></span>${(c * 100).toFixed(1)}%`;

/* ---------------- bootstrap ---------------- */
async function init() {
  try { models = await (await fetch('/api/models')).json(); }
  catch (e) { showMsg('#liveMsg', 'Cannot reach the API. Start it with: uvicorn backend.app:app --port 8000'); return; }
  const sel = $('#modelSel');
  const prim = models.filter(m => m.primary), other = models.filter(m => !m.primary);
  const opt = m => `<option value="${esc(m.id)}">${esc(m.dataset)} · ${esc(m.task)} · ${esc(m.model)}${m.split === 'official' ? ' · official split' : ''}</option>`;
  sel.innerHTML = (prim.length ? `<optgroup label="IDS-MTran">${prim.map(opt).join('')}</optgroup>` : '') +
                  (other.length ? `<optgroup label="Baselines / ablations">${other.map(opt).join('')}</optgroup>` : '');
  if (models.some(m => m.mock)) $('#mockBanner').classList.remove('hidden');
  sel.onchange = () => setModel(sel.value);
  setModel(sel.value);
  initCharts();
  setInterval(tick, 1000);
  setInterval(render, 400);
  setInterval(() => {
    if (!$('#tab-incidents').classList.contains('hidden') && $('#incAuto').checked) loadIncidents();
  }, 2000);
}
function setModel(id) {
  cur = models.find(m => m.id === id);
  $('#modelInfo').textContent = cur.mock ? 'mock' : `${cur.classes.length} classes · ${pct(cur.accuracy, 2)} acc`;
  stop(); st = fresh(); render(); $('#feed tbody').innerHTML = '';
  if (cur && !cur.has_demo) showMsg('#liveMsg', `No demo data for ${cur.dataset}. Create it with scripts/make_demo_samples.py (see README) to enable the live demo.`);
  else hideMsg('#liveMsg');
  if ($('#tab-results').classList.contains('hidden') === false) loadResults();
}
function showMsg(sel, t) { const e = $(sel); e.textContent = t; e.classList.remove('hidden'); }
function hideMsg(sel) { $(sel).classList.add('hidden'); }

/* ---------------- tabs ---------------- */
$$('.tab').forEach(b => b.onclick = () => {
  $$('.tab').forEach(x => x.classList.toggle('active', x === b));
  $$('.tabpane').forEach(p => p.classList.toggle('hidden', p.id !== 'tab-' + b.dataset.tab));
  if (b.dataset.tab === 'results') loadResults();
  if (b.dataset.tab === 'incidents') loadIncidents();
});

/* ---------------- charts ---------------- */
function initCharts() {
  if (typeof Chart === 'undefined') return;
  Chart.defaults.color = '#8b949e'; Chart.defaults.borderColor = '#30363d';
  charts.type = new Chart($('#chType'), {type: 'bar', data: {labels: [], datasets: [{data: [], backgroundColor: []}]},
    options: {indexAxis: 'y', maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}}, scales: {x: {beginAtZero: true, ticks: {precision: 0}}}}});
  charts.line = new Chart($('#chLine'), {type: 'line', data: {labels: [], datasets: [{data: [], borderColor: '#f85149', backgroundColor: 'rgba(248,81,73,.15)', fill: true, tension: .3, pointRadius: 0}]},
    options: {maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}}, scales: {y: {min: 0, max: 100, title: {display: true, text: '% flagged'}}, x: {display: false}}}});
}

/* ---------------- live demo ---------------- */
function start() {
  if (!cur || !cur.has_demo) return;
  stop(true);
  const rate = +$('#rate').value, share = (burstTimer ? 90 : +$('#share').value) / 100;
  es = new EventSource(`/api/demo/stream?model=${encodeURIComponent(cur.id)}&rate=${rate}&attack_share=${share}`);
  es.onmessage = e => onEvent(JSON.parse(e.data));
  es.onerror = () => { stop(); showMsg('#liveMsg', 'Stream stopped. Check that the API is running and demo data exists for this dataset.'); };
  running = true; hideMsg('#liveMsg'); $('#btnStart').textContent = '❚❚ Pause';
}
function stop(keepLabel) {
  if (es) { es.close(); es = null; }
  if (!keepLabel && burstTimer) { clearTimeout(burstTimer); burstTimer = null; }
  running = false;
  if (!keepLabel) $('#btnStart').textContent = '▶ Start';
}
$('#btnStart').onclick = () => (running ? stop() : start());
$('#btnReset').onclick = () => { stop(); st = fresh(); $('#feed tbody').innerHTML = ''; render(); };
$('#rate').oninput = e => { $('#rateVal').textContent = e.target.value; if (running) start(); };
$('#share').oninput = e => { $('#shareVal').textContent = e.target.value; if (running && !burstTimer) start(); };
$('#btnBurst').onclick = () => {
  if (!cur || !cur.has_demo) return;
  clearTimeout(burstTimer); burstTimer = setTimeout(() => { burstTimer = null; if (running) start(); }, 10000);
  start();
};

function onEvent(ev) {
  st.n++; st.conf += ev.conf; st.bucket.n++;
  if (ev.attack) { st.threats++; st.bucket.t++; st.byType[ev.pred] = (st.byType[ev.pred] || 0) + 1; } else st.normal++;
  if (ev.true != null) { st.labelled++; if (ev.correct) st.correct++; }
  st.recent.push(ev.attack ? 1 : 0); if (st.recent.length > 20) st.recent.shift();
  addRow(ev);
}
function addRow(ev) {
  const tb = $('#feed tbody');
  const tr = document.createElement('tr');
  tr.className = (ev.attack ? 'threat ' : '') + 'fresh';
  const t = new Date(ev.ts * 1000).toLocaleTimeString();
  const truth = ev.true == null ? '–' : (ev.detail && ev.detail !== ev.true ? `${esc(ev.true)} <small>(${esc(ev.detail)})</small>` : esc(ev.true));
  const mark = ev.true == null ? '–' : (ev.correct ? '<span class="ok-mark">✓</span>' : '<span class="bad-mark" title="mismatch with ground truth">✗</span>');
  tr.innerHTML = `<td>${t}</td><td><span class="flow" title="${flowText(ev.preview)}">${flowText(ev.preview)}</span></td><td>${badge(ev.pred)}</td><td>${confBar(ev.conf)}</td><td>${truth}</td><td>${mark}</td>`;
  tb.prepend(tr);
  while (tb.rows.length > 14) tb.deleteRow(-1);
}
function tick() {                       // 1-second buckets for the threat-rate line
  if (!running && st.bucket.n === 0) return;
  st.line.push(st.bucket.n ? Math.round(100 * st.bucket.t / st.bucket.n) : 0);
  if (st.line.length > 60) st.line.shift();
  st.bucket = {n: 0, t: 0};
}
function render() {
  $('#kProc').textContent = fmt(st.n); $('#kNorm').textContent = fmt(st.normal); $('#kThr').textContent = fmt(st.threats);
  $('#kAcc').textContent = st.labelled ? pct(st.correct / st.labelled) : '–';
  $('#kConf').textContent = st.n ? pct(st.conf / st.n) : '–';
  const box = $('#status'), r = st.recent.length ? st.recent.reduce((a, b) => a + b, 0) / st.recent.length : 0;
  let cls = 'ok', title = 'NORMAL', sub = 'Traffic looks benign';
  if (!st.n) { cls = 'idle'; title = running ? 'LISTENING…' : 'IDLE'; sub = running ? 'Waiting for traffic' : 'Press Start to replay traffic from the test set'; }
  else if (r >= 0.35) { cls = 'bad'; title = 'UNDER ATTACK'; sub = `${Math.round(r * 100)}% of the last ${st.recent.length} flows flagged as malicious`; }
  else if (r > 0) { cls = 'warn'; title = 'ELEVATED'; sub = `${Math.round(r * 100)}% of recent flows flagged — monitoring`; }
  box.className = 'status ' + cls; $('#statusTitle').textContent = title; $('#statusSub').textContent = sub;
  if (charts.type) {
    const ent = Object.entries(st.byType).sort((a, b) => b[1] - a[1]);
    charts.type.data.labels = ent.map(e => e[0]);
    charts.type.data.datasets[0].data = ent.map(e => e[1]);
    charts.type.data.datasets[0].backgroundColor = ent.map(e => colorFor(e[0]));
    charts.type.update('none');
    charts.line.data.labels = st.line.map((_, i) => i);
    charts.line.data.datasets[0].data = st.line;
    charts.line.update('none');
  }
}

/* ---------------- analyze CSV ---------------- */
$('#btnAnalyze').onclick = async () => {
  const f = $('#file').files[0];
  if (!f) { showMsg('#anMsg', 'Choose a CSV file first.'); return; }
  hideMsg('#anMsg'); $('#btnAnalyze').disabled = true; $('#btnAnalyze').textContent = 'Analyzing…';
  const fd = new FormData(); fd.append('model', cur.id); fd.append('file', f);
  try {
    const r = await fetch('/api/predict/batch', {method: 'POST', body: fd});
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.statusText);
    showAnalysis(j);
  } catch (e) { showMsg('#anMsg', 'Error: ' + e.message); $('#anOut').classList.add('hidden'); }
  $('#btnAnalyze').disabled = false; $('#btnAnalyze').textContent = 'Analyze';
};
function showAnalysis(j) {
  lastRows = j.rows;
  $('#anOut').classList.remove('hidden'); $('#btnDl').classList.remove('hidden');
  $('#aN').textContent = fmt(j.n); $('#aT').textContent = fmt(j.attacks); $('#aR').textContent = pct(j.attack_rate);
  $('#aC').textContent = pct(j.mean_confidence); $('#aA').textContent = j.accuracy == null ? '–' : pct(j.accuracy);
  const ent = Object.entries(j.counts).sort((a, b) => b[1] - a[1]);
  if (charts.an) charts.an.destroy();
  if (typeof Chart !== 'undefined') charts.an = new Chart($('#chAn'), {type: 'bar', data: {labels: ent.map(e => e[0]), datasets: [{data: ent.map(e => e[1]), backgroundColor: ent.map(e => colorFor(e[0]))}]},
    options: {maintainAspectRatio: false, plugins: {legend: {display: false}}, scales: {y: {type: 'logarithmic', min: 0.5}}}});
  const tb = $('#anTable tbody'); tb.innerHTML = '';
  const flagged = j.rows.filter(r => r.attack).slice(0, 200);
  if (!flagged.length) {
    tb.innerHTML = '<tr><td colspan="4" class="muted">No threats detected in the analyzed rows.</td></tr>';
  } else {
    flagged.forEach(r => {
      tb.insertAdjacentHTML('beforeend', `<tr class="threat"><td>${r.i}</td><td><span class="flow">${flowText(r.preview)}</span></td><td>${badge(r.pred)}</td><td>${confBar(r.conf)}</td></tr>`);
    });
  }
  if (j.truncated) showMsg('#anMsg', 'Showing the first 5,000 rows in the table; counts above cover every analyzed row.');
}
const csvCell = v => { const s = String(v ?? ''); return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
$('#btnDl').onclick = () => {
  const lines = ['row,prediction,confidence,is_attack,true_label'].concat(lastRows.map(r => [r.i, r.pred, r.conf.toFixed(4), r.attack, r.true ?? ''].map(csvCell).join(',')));
  const url = URL.createObjectURL(new Blob([lines.join('\n')], {type: 'text/csv'}));
  const a = document.createElement('a'); a.href = url; a.download = 'ids_predictions.csv'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

/* ---------------- results ---------------- */
async function loadResults() {
  if (!cur) return;
  hideMsg('#resMsg');
  $('#resMock').classList.toggle('hidden', !cur.mock);
  try {
    const [mr, cr] = await Promise.all([
      fetch(`/api/models/${encodeURIComponent(cur.id)}/metrics`),
      fetch(`/api/compare?dataset=${encodeURIComponent(cur.dataset)}&task=${encodeURIComponent(cur.task)}&split=${encodeURIComponent(cur.split)}`)]);
    if (!mr.ok || !cr.ok) throw new Error('Failed to load model metrics');
    const [m, cmp] = await Promise.all([mr.json(), cr.json()]);
    const s = m.summary;
    $('#resKpis').innerHTML = [['Accuracy', pct(s.accuracy, 2)], ['Precision', pct(s.precision, 2)], ['Recall', pct(s.recall, 2)], ['F1-score', pct(s.f1, 2)],
      ['Inference speed', s.fps ? s.fps.toFixed(1) + ' FPS' : '–'], ['Parameters', fmt(s.params)]].map(([k, v]) => `<div class="kpi"><small>${k}</small><b>${v}</b></div>`).join('');
    $('#cmpTitle').textContent = `Model comparison — ${cur.dataset}, ${cur.task}-class, ${cur.split} split`;
    $('#cmp tbody').innerHTML = cmp.map(r => `<tr${r.id === cur.id ? ' style="background:#1f6feb22"' : ''}><td>${esc(r.model)}</td><td>${pct(r.accuracy, 2)}</td><td>${pct(r.precision, 2)}</td><td>${pct(r.recall, 2)}</td><td>${pct(r.f1, 2)}</td><td>${r.fps ? r.fps.toFixed(1) : '–'}</td><td>${fmt(r.params)}</td></tr>`).join('');
    $('#resImgs').classList.toggle('hidden', !!cur.mock);
    if (!cur.mock) {
      const base = `/api/models/${encodeURIComponent(cur.id)}/files/`;
      for (const [imgSel, cardSel, file] of [['#imgCm', '#cardCm', 'confusion_matrix.png'], ['#imgLoss', '#cardLoss', 'loss_curve.png']]) {
        const img = $(imgSel), card = $(cardSel);
        card.classList.remove('hidden');
        img.onerror = () => card.classList.add('hidden');
        img.src = base + file;
      }
    } else {
      $('#imgCm').removeAttribute('src');
      $('#imgLoss').removeAttribute('src');
    }
    const pc = m.metrics.per_class || {};
    const pcRows = m.classes.filter(c => pc[c]).map(c => `<tr><td>${badge(c)}</td><td>${pct(pc[c].precision, 2)}</td><td>${pct(pc[c].recall, 2)}</td><td>${pct(pc[c]['f1-score'], 2)}</td><td>${fmt(pc[c].support)}</td></tr>`).join('');
    $('#cardPc').classList.toggle('hidden', !pcRows);
    $('#pcTable tbody').innerHTML = pcRows;
  } catch (e) {
    showMsg('#resMsg', 'Error loading results: ' + e.message);
  }
}

/* ---------------- incidents ---------------- */
async function loadIncidents() {
  hideMsg('#incMsg');
  const w = $('#incWindow') ? $('#incWindow').value : 60;
  try {
    const r = await fetch(`/api/incidents?window_sec=${encodeURIComponent(w)}`);
    if (!r.ok) throw new Error(r.statusText);
    const d = await r.json();
    $('#iTotal').textContent = fmt(d.stored_flows);
    $('#iNorm').textContent = fmt(d.normal_flows);
    $('#iAtk').textContent = fmt(d.attack_flows);
    $('#iCount').textContent = fmt(d.incident_count);
    const tb = $('#incTable tbody');
    if (!d.incidents.length) {
      tb.innerHTML = '<tr><td colspan="7" class="muted">No incidents yet. Ingest flows via <code>POST /api/ingest</code> or run the lab flow forwarder.</td></tr>';
    } else {
      tb.innerHTML = d.incidents.map(inc => {
        const t = new Date(inc.start_ts * 1000).toLocaleTimeString();
        const dur = inc.duration_s >= 1 || inc.duration_s === 0 ? `${Math.round(inc.duration_s)} s` : `${inc.duration_s.toFixed(1)} s`;
        const mockTag = inc.mock ? ' <span class="pill">MOCK</span>' : '';
        return `<tr class="threat"><td>${badge(inc.attack_type)}${mockTag}</td><td><code>${esc(inc.src_ip)}</code></td><td>${t}</td><td><b>${fmt(inc.count)}</b></td><td>${dur}</td><td>${confBar(inc.confidence)}</td><td>${esc(inc.summary)}</td></tr>`;
      }).join('');
    }
    const ftb = $('#incFlows tbody');
    if (!d.recent_flows.length) {
      ftb.innerHTML = '<tr><td colspan="4" class="muted">No flows ingested yet.</td></tr>';
    } else {
      ftb.innerHTML = d.recent_flows.map(f => {
        const t = new Date(f.ts * 1000).toLocaleTimeString();
        const ep = f.dst_ip ? `${esc(f.src_ip)} → ${esc(f.dst_ip)}${f.dst_port ? ':' + esc(f.dst_port) : ''}` : esc(f.src_ip);
        return `<tr class="${f.attack ? 'threat' : ''}"><td>${t}</td><td><code>${ep}</code></td><td>${badge(f.pred)}</td><td>${confBar(f.conf)}</td></tr>`;
      }).join('');
    }
  } catch (e) {
    showMsg('#incMsg', 'Error loading incidents: ' + e.message);
  }
}
$('#incWindow').onchange = loadIncidents;
$('#btnIncRefresh').onclick = loadIncidents;
$('#btnIncClear').onclick = async () => {
  await fetch('/api/ingest/clear', {method: 'POST'});
  loadIncidents();
};

init();
