/* IDS-MTran dashboard – plain JS, no build step. */
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const ATK_COLORS = ['#f85149', '#f0883e', '#bc8cff', '#58a6ff', '#d29922', '#39c5cf', '#db61a2', '#ffa657', '#a5d6ff', '#e3b341', '#ff7b72', '#7d8cff', '#f778ba'];
const isNormal = n => /^(normal|benign)$/i.test(String(n));
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
const pct = (v, d = 1) => (v == null ? '–' : (v * 100).toFixed(d) + '%');
const fmt = v => (v == null ? '–' : Number(v).toLocaleString());

let models = [], cur = null, es = null, running = false, burstTimer = null;
let st = fresh(), charts = {}, lastRows = [];
function fresh() { return {n: 0, normal: 0, threats: 0, correct: 0, labelled: 0, conf: 0, byType: {}, recent: [], bucket: {n: 0, t: 0}, line: []}; }

function colorFor(name, classList) {
  if (isNormal(name)) return '#3fb950';
  const list = classList || (cur ? cur.classes : []);
  const atk = list.filter(c => !isNormal(c));
  let i = atk.indexOf(name);
  if (i < 0) {
    let h = 0;
    for (const ch of String(name)) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    i = h;
  }
  return ATK_COLORS[i % ATK_COLORS.length];
}
const badge = (n, cls) => `<span class="badge" style="background:${colorFor(n, cls)}22;color:${colorFor(n, cls)};border:1px solid ${colorFor(n, cls)}66">${esc(n)}</span>`;
const flowText = p => esc(Object.entries(p || {}).map(([k, v]) => `${k}=${v}`).join('  '));
const confBar = c => `<span class="confbar"><i style="width:${(c * 100).toFixed(0)}%"></i></span>${(c * 100).toFixed(1)}%`;

/* ---------------- bootstrap ---------------- */
async function init() {
  try {
    const [mRes, hRes] = await Promise.all([fetch('/api/models'), fetch('/api/health')]);
    models = await mRes.json();
    const health = await hRes.json();
    if (health.public_demo) {
      // In cloud/public deployments, switch landing view to Live Demo Replay (lab stays local-only).
      $$('.tab').forEach(x => x.classList.toggle('active', x.dataset.tab === 'live'));
      $$('.tabpane').forEach(p => p.classList.toggle('hidden', p.id !== 'tab-live'));
    }
  }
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
  await Promise.all([loadLabStatus(), loadIncidents()]);
  setInterval(tick, 1000);
  setInterval(render, 400);
  setInterval(() => {
    loadLabStatus();
    if (!$('#tab-incidents').classList.contains('hidden') && $('#incAuto').checked) loadIncidents();
  }, 2000);
}

function setModel(id) {
  cur = models.find(m => m.id === id);
  if (!cur) return;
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
  if (b.dataset.tab === 'incidents') { loadLabStatus(); loadIncidents(); }
});

/* ---------------- charts ---------------- */
function initCharts() {
  if (typeof Chart === 'undefined') return;
  Chart.defaults.color = '#8b949e'; Chart.defaults.borderColor = '#30363d';
  charts.type = new Chart($('#chType'), {type: 'bar', data: {labels: [], datasets: [{data: [], backgroundColor: []}]},
    options: {indexAxis: 'y', maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}}, scales: {x: {beginAtZero: true, ticks: {precision: 0}}}}});
  charts.line = new Chart($('#chLine'), {type: 'line', data: {labels: [], datasets: [{data: [], borderColor: '#f85149', backgroundColor: 'rgba(248,81,73,.15)', fill: true, tension: .3, pointRadius: 0}]},
    options: {maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}}, scales: {y: {min: 0, max: 100, title: {display: true, text: '% flagged'}}, x: {display: false}}}});
  charts.incType = new Chart($('#chIncType'), {type: 'bar', data: {labels: [], datasets: [{data: [], backgroundColor: []}]},
    options: {indexAxis: 'y', maintainAspectRatio: false, animation: false, plugins: {legend: {display: false}}, scales: {x: {beginAtZero: true, ticks: {precision: 0}}}}});
  charts.incLine = new Chart($('#chIncLine'), {
    type: 'line',
    data: {
      labels: [],
      datasets: [
        {label: 'Normal', data: [], borderColor: '#3fb950', backgroundColor: 'rgba(63,185,80,.12)', fill: true, tension: .25, pointRadius: 2},
        {label: 'Attack', data: [], borderColor: '#f85149', backgroundColor: 'rgba(248,81,73,.18)', fill: true, tension: .25, pointRadius: 2}
      ]
    },
    options: {maintainAspectRatio: false, animation: false, scales: {y: {beginAtZero: true, ticks: {precision: 0}}}}
  });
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
function tick() {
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

/* ---------------- shop lab & incidents ---------------- */
async function loadLabStatus() {
  try {
    const r = await fetch('/api/lab/status');
    if (!r.ok) return;
    const d = await r.json();
    const pill = $('#shopPill'), link = $('#shopLink'), btn = $('#shopBrowseBtn');
    if (d.public_demo) {
      pill.className = 'pill';
      pill.textContent = '☁ Public Cloud Mode (Lab Local-Only)';
      link.classList.add('hidden'); btn.classList.add('hidden');
      $('#pipeShopTitle').textContent = '🏸 ShuttleCourt Shop (Local Docker Only)';
      $('#shopCatalog').innerHTML = '<span class="muted">The isolated Docker shop &amp; attack tools are disabled in public cloud deployments for safety. Use <b>Live Demo (Replay)</b>, <b>Analyze CSV</b>, and <b>Model Results</b>.</span>';
      $$('.lab-act').forEach(b => b.disabled = true);
      $('#labActStatus').textContent = 'Disabled in public cloud mode (IDS_PUBLIC_DEMO=1).';
      return;
    }
    if (d.shop.online) {
      pill.className = 'pill ok';
      pill.textContent = `🏸 Shop Online (${d.shop.products.length} items · internal lab)`;
      if (d.shop.url) {
        link.href = d.shop.url; link.classList.remove('hidden');
        btn.href = d.shop.url; btn.classList.remove('hidden');
      } else {
        link.classList.add('hidden');
        btn.classList.add('hidden');
      }
      $('#pipeShopTitle').textContent = '🏸 ShuttleCourt Shop (Online)';
      $('#shopCatalog').innerHTML = d.shop.products.map(p =>
        `<div class="shop-item"><div class="cat">${esc(p.category)}</div><div class="name">${esc(p.name)}</div><div class="pr">$${Number(p.price).toFixed(2)} <small>· ${p.stock} left</small></div></div>`
      ).join('') || '<span class="muted">No products returned.</span>';
    } else {
      pill.className = 'pill off';
      pill.textContent = '🏸 Shop Offline';
      link.classList.add('hidden');
      btn.classList.add('hidden');
      $('#pipeShopTitle').textContent = '🏸 ShuttleCourt Shop (Offline)';
      $('#shopCatalog').innerHTML = '<span class="muted">Start the Docker lab (<code>cd badminton_shop; docker compose up -d</code>) to connect the storefront and live packet capture.</span>';
    }
    const cap = d.capture;
    $('#pipeCapSub').textContent = cap.files_ingested
      ? `${cap.files_ingested} file(s) ingested${cap.pending_files ? `, ${cap.pending_files} queued` : ''}`
      : (cap.pending_files ? `${cap.pending_files} pending` : 'watching captured_flows/');

    const act = d.attacker;
    $$('.lab-act').forEach(b => b.disabled = !!act.running || !d.shop.online);
    if (act.running) {
      $('#labActStatus').textContent = `Running '${act.action}' inside badminton_lab_net against ${act.target}…`;
    } else if (act.action) {
      const doneAt = act.finished_at ? new Date(act.finished_at * 1000).toLocaleTimeString() : '';
      $('#labActStatus').textContent = `Last lab run: '${act.action}' vs ${act.target} (exit ${act.last_rc}${doneAt ? ' at ' + doneAt : ''})`;
    } else {
      $('#labActStatus').textContent = d.shop.online
        ? 'Lab ready. Click a button above to generate benign traffic or run an isolated attack inside 172.28.0.0/24.'
        : 'Waiting for badminton_shop Docker container (172.28.0.10:8080).';
    }
  } catch (_e) { /* ignore transient poll errors */ }
}

async function loadIncidents() {
  hideMsg('#incMsg');
  const w = $('#incWindow') ? $('#incWindow').value : 60;
  try {
    const r = await fetch(`/api/incidents?window_sec=${encodeURIComponent(w)}`);
    if (!r.ok) throw new Error(r.statusText);
    const d = await r.json();
    const im = d.ingest_model || {};
    const atkCls = im.attack_classes || [];

    $('#ingestModelPill').textContent = `Ingest model: ${im.id || 'none'}${im.mock ? ' (MOCK)' : ''}`;
    $('#pipeIngestSub').textContent = `${fmt(d.stored_flows)} flow(s) classified`;

    const warn = $('#incWarn');
    if (d.last_error) {
      warn.textContent = d.last_error;
      warn.classList.remove('hidden');
    } else if (im.dataset && im.dataset !== 'nf_cse_cic_ids2018' && im.dataset !== 'nf_all' && !im.mock) {
      warn.textContent = `Active ingest model is '${im.id}' (${im.dataset}). Live shop capture produces NF-CSE-CIC-IDS2018-v2 flows; copy an nf_cse_cic_ids2018 bundle into ids_dashboard/models/ for live shop classification.`;
      warn.classList.remove('hidden');
    } else {
      warn.classList.add('hidden');
    }

    // Status banner
    const box = $('#incStatus'), sTitle = $('#incStatusTitle'), sSub = $('#incStatusSub');
    if (!d.stored_flows) {
      box.className = 'status idle'; sTitle.textContent = 'MONITORING BADMINTON SHOP';
      sSub.textContent = 'No flows ingested yet — browse the shop or trigger a lab scenario above.';
    } else if (d.incident_count > 0) {
      const latest = d.incidents[0];
      box.className = 'status bad';
      sTitle.textContent = `UNDER ATTACK · ${latest.attack_type}`;
      sSub.textContent = `${d.incident_count} grouped incident(s) · latest: ${latest.summary}`;
    } else {
      box.className = 'status ok'; sTitle.textContent = 'NORMAL SHOP TRAFFIC';
      sSub.textContent = `${fmt(d.normal_flows)} benign flow(s) observed — no attacks detected.`;
    }

    // Detectable attack-types strip
    const byType = d.by_type || {};
    const allTypes = [...new Set([...atkCls, ...Object.keys(byType)])];
    $('#atkStrip').innerHTML = allTypes.length
      ? allTypes.map(t => {
          const cnt = byType[t] || 0;
          const col = colorFor(t, im.classes);
          const style = cnt > 0 ? `style="border-color:${col};background:${col}22"` : '';
          return `<span class="atk-chip ${cnt > 0 ? 'active' : ''}" ${style}><span style="color:${col}">●</span>${esc(t)}<b>${fmt(cnt)}</b></span>`;
        }).join('')
      : '<span class="muted">No attack classes reported by active model.</span>';

    $('#iTotal').textContent = fmt(d.stored_flows);
    $('#iNorm').textContent = fmt(d.normal_flows);
    $('#iAtk').textContent = fmt(d.attack_flows);
    $('#iCount').textContent = fmt(d.incident_count);
    $('#iTop').textContent = d.top_attack || 'None';
    $('#iConf').textContent = d.avg_confidence == null ? '–' : pct(d.avg_confidence);

    if (charts.incType) {
      const ent = Object.entries(byType).sort((a, b) => b[1] - a[1]);
      charts.incType.data.labels = ent.length ? ent.map(e => e[0]) : ['No attacks detected'];
      charts.incType.data.datasets[0].data = ent.length ? ent.map(e => e[1]) : [0];
      charts.incType.data.datasets[0].backgroundColor = ent.length ? ent.map(e => colorFor(e[0], im.classes)) : ['#30363d'];
      charts.incType.update('none');
    }
    if (charts.incLine) {
      const tl = d.timeline || [];
      charts.incLine.data.labels = tl.map(pt => new Date(pt.ts * 1000).toLocaleTimeString());
      charts.incLine.data.datasets[0].data = tl.map(pt => pt.normal);
      charts.incLine.data.datasets[1].data = tl.map(pt => pt.attack);
      charts.incLine.update('none');
    }

    const cards = $('#incCards');
    cards.innerHTML = d.incidents.slice(0, 6).map(inc => {
      const t = new Date(inc.start_ts * 1000).toLocaleTimeString();
      const dur = inc.duration_s >= 1 || inc.duration_s === 0 ? `${Math.round(inc.duration_s)} s` : `${inc.duration_s.toFixed(1)} s`;
      const col = colorFor(inc.attack_type, im.classes);
      return `<div class="inc-card" style="border-left-color:${col}">
        <div class="inc-card-top">${badge(inc.attack_type, im.classes)}${inc.mock ? '<span class="pill">MOCK</span>' : ''}<span>${confBar(inc.confidence)}</span></div>
        <div style="font-size:13px">${esc(inc.summary)}</div>
        <div class="inc-card-meta"><span>Source: <code>${esc(inc.src_ip)}</code></span><span>Started: ${t}</span><span>${fmt(inc.count)} flows / ${dur}</span></div>
      </div>`;
    }).join('');

    const tb = $('#incTable tbody');
    if (!d.incidents.length) {
      tb.innerHTML = '<tr><td colspan="7" class="muted">No incidents yet. Browse the badminton shop or run a lab scenario above.</td></tr>';
    } else {
      tb.innerHTML = d.incidents.map(inc => {
        const t = new Date(inc.start_ts * 1000).toLocaleTimeString();
        const dur = inc.duration_s >= 1 || inc.duration_s === 0 ? `${Math.round(inc.duration_s)} s` : `${inc.duration_s.toFixed(1)} s`;
        const mockTag = inc.mock ? ' <span class="pill">MOCK</span>' : '';
        return `<tr class="threat"><td>${badge(inc.attack_type, im.classes)}${mockTag}</td><td><code>${esc(inc.src_ip)}</code></td><td>${t}</td><td><b>${fmt(inc.count)}</b></td><td>${dur}</td><td>${confBar(inc.confidence)}</td><td>${esc(inc.summary)}</td></tr>`;
      }).join('');
    }

    const ftb = $('#incFlows tbody');
    if (!d.recent_flows.length) {
      ftb.innerHTML = '<tr><td colspan="5" class="muted">No flows ingested yet.</td></tr>';
    } else {
      ftb.innerHTML = d.recent_flows.map(f => {
        const t = new Date(f.ts * 1000).toLocaleTimeString();
        const ep = f.dst_ip ? `${esc(f.src_ip)} → ${esc(f.dst_ip)}${f.dst_port ? ':' + esc(f.dst_port) : ''}` : esc(f.src_ip);
        const bytesTxt = (f.in_bytes != null || f.out_bytes != null) ? `${fmt(f.in_bytes ?? 0)} / ${fmt(f.out_bytes ?? 0)}` : '–';
        return `<tr class="${f.attack ? 'threat' : ''}"><td>${t}</td><td><code>${ep}</code></td><td>${bytesTxt}</td><td>${badge(f.pred, im.classes)}</td><td>${confBar(f.conf)}</td></tr>`;
      }).join('');
    }
  } catch (e) {
    showMsg('#incMsg', 'Error loading incidents: ' + e.message);
  }
}

$$('.lab-act').forEach(btn => btn.onclick = async () => {
  const mode = btn.dataset.mode;
  hideMsg('#incMsg');
  try {
    const r = await fetch('/api/lab/action', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({action: mode})});
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.statusText);
    loadLabStatus();
  } catch (e) {
    showMsg('#incMsg', 'Lab action failed: ' + e.message);
  }
});

$('#incWindow').onchange = loadIncidents;
$('#btnIncRefresh').onclick = () => { loadLabStatus(); loadIncidents(); };
$('#btnIncClear').onclick = async () => {
  await fetch('/api/ingest/clear', {method: 'POST'});
  loadIncidents();
};

init();
