// "Ajanlar" view: agents that registered with the master and what their models can do.
import { api, formatDateTime, formatNumber, h, loading } from './util.js';

const CAPABILITY_LABELS = {
  completion: 'Metin üretimi',
  vision: 'Görsel',
  thinking: 'Düşünme',
  tools: 'Araç kullanımı',
  audio: 'Ses',
  insert: 'Kod ekleme',
  embedding: 'Embedding',
};

const DIMENSION_LABELS = {
  coding: 'Kodlama',
  reasoning: 'Muhakeme',
  context: 'Bağlam',
  structured_output: 'Yapılandırılmış Çıktı',
  speed: 'Hız',
};

function statusBadge(agent) {
  const online = agent.online;
  const busy = agent.heartbeat_status === 'busy';
  if (!online) return h('span', { class: 'badge offline agent-status-badge' }, 'Çevrimdışı');
  if (busy) return h('span', { class: 'badge busy agent-status-badge' }, 'Meşgul');
  return h('span', { class: 'badge ok agent-status-badge' }, 'Çevrimiçi');
}

function modeBadge(agent) {
  return agent.mode === 'staging'
    ? h('span', { class: 'badge warn', title: 'Üyenin bilgisayarı bağlanana kadar master bilgisayarında çalışan kopya' },
      "Staging · İshak'ın bilgisayarı")
    : h('span', { class: 'badge ok' }, 'Üyenin bilgisayarı');
}

function runtimeLabel(agent) {
  if (agent.runtime === 'docker') return 'Docker konteyneri (RAM, CPU ve işletim sistemi Docker sanal makinesine aittir)';
  if (agent.runtime === 'native') return 'Doğrudan bilgisayarda';
  return null;
}

function scoreBar(label, score, items) {
  const pct = Math.max(0, Math.min(100, score));
  const passed = items ? items.filter((i) => i.passed).length : null;
  const title = items ? items.map((i) => `${i.passed ? '✓' : '✗'} ${i.id}: ${i.why}`).join('\n') : '';
  return h('div', { class: 'score-bar-row', title },
    h('span', { class: 'score-bar-label' }, items && items.length > 1 ? `${label} (${passed}/${items.length})` : label),
    h('div', { class: 'score-bar-container' },
      h('div', { class: 'score-bar-fill', style: { width: `${pct}%` } })),
    h('span', { class: 'score-bar-value' }, `${Math.round(pct)}`));
}

function examItems(history, dim) {
  const row = (history || []).find((r) => r.dimension === dim);
  try { return row && row.details ? JSON.parse(row.details).items || null : null; } catch { return null; }
}

function scoreBars(data) {
  const scores = data.latest || {};
  if (Object.keys(scores).length === 0) {
    return h('p', { class: 'small', style: { marginTop: '10px' } }, 'Henüz yetenek puanı yok: "Yeniden Değerlendir" ile gerçek testlerden oluşan sınavı başlat.');
  }
  const dims = ['coding', 'reasoning', 'context', 'structured_output', 'speed'];
  return h('div', { class: 'score-bars', style: { marginTop: '10px' } },
    h('div', { class: 'score-bars-title', title: 'Kodlama: kod yalıtılmış kutuda testlerle çalıştırılır · Muhakeme: kesin cevaplı sorular · Bağlam: uzun metinde gizli bilgi · Yapılandırılmış çıktı: JSON alan, tür ve değer denetimi · Hız: ölçülen token/sn' }, 'Yetenek Puanları (gerçek testler; ayrıntı için çubuğun üzerine gel)'),
    ...dims.filter(d => scores[d] != null).map(d =>
      scoreBar(DIMENSION_LABELS[d] || d, scores[d].score, examItems(data.history, d))));
}

const EXAM_POLL_MS = 5000;
const examStatus = h('span', { class: 'small', style: { alignSelf: 'center' } });

async function startExam(body, button) {
  button.disabled = true;
  try {
    await api('/api/eval/exam', { method: 'POST', body: JSON.stringify(body), headers: { 'Content-Type': 'application/json' } });
    watchExam();
  } catch (err) {
    examStatus.textContent = 'Hata: ' + err.message;
    button.disabled = false;
  }
}

async function watchExam() {
  let state;
  try { state = await api('/api/eval/exam'); } catch { return; }
  if (state.running) {
    examStatus.textContent = `Sınav sürüyor: ${state.now || '…'} · biten ${state.done.length}/${state.queue.length}`;
    setTimeout(watchExam, EXAM_POLL_MS);
    return;
  }
  if (state.done.length || state.failed.length) {
    examStatus.textContent = `Sınav bitti: ${state.done.length} model puanlandı${state.failed.length ? `, ${state.failed.length} model sınava giremedi (${state.failed.map((f) => f.model).join(', ')})` : ''}. Sayfayı yenile.`;
  }
}

async function fetchScores(agentId) {
  try {
    return await api(`/api/agents/${agentId}/scores`);
  } catch {
    return {};
  }
}

async function agentCard(agent) {
  const latestScores = await fetchScores(agent.agent_id);

  // These elements are updated in-place by the live-poll loop
  const statusEl = statusBadge(agent);
  const lastSeenDd = h('dd', { class: 'agent-lastseen' }, formatDateTime(agent.last_seen_at));

  const staticRows = [
    ['Çalışma ortamı', runtimeLabel(agent)],
    ['Model ailesi', agent.model_family],
    ['Parametre', agent.parameter_size],
    ['Quantization', agent.quantization],
    ['Bağlam penceresi', agent.context_length ? `${formatNumber(agent.context_length)} token` : null],
    ['RAM', agent.ram_gb != null ? `${agent.ram_gb} GB` : null],
    ['CPU', agent.cpu_count ? `${agent.cpu_count} çekirdek` : null],
    ['İşletim sistemi', agent.os],
    ['Bilgisayar adı', agent.hostname],
    ['İlk kayıt', formatDateTime(agent.registered_at)],
  ];

  const barsEl = scoreBars(latestScores);

  const evalBtn = h('button', {
    class: 'btn',
    type: 'button',
    disabled: !agent.online,
    title: agent.online ? 'Bu ajan için değerlendirme başlat' : 'Ajan çevrimdışı — değerlendirme için çevrimiçi olmalı',
    style: { marginTop: '8px', fontSize: '12px' },
    onclick: (e) => startExam({ agent_id: agent.agent_id }, e.currentTarget),
  }, 'Yeniden Değerlendir');

  const dl = h('dl', { class: 'kv' },
    ...staticRows.map(([k, v]) => [h('dt', null, k), h('dd', null, v ?? '—')]),
    h('dt', null, 'Son görülme'), lastSeenDd,
  );

  return h('div', { class: 'agent-card', 'data-agent-id': agent.agent_id },
    h('div', { class: 'who' }, agent.member_name),
    h('div', { class: 'sub' }, h('span', { class: 'mono' }, agent.agent_id), ' · ', h('span', { class: 'mono' }, agent.model)),
    h('div', { style: { display: 'flex', gap: '6px', flexWrap: 'wrap', marginBottom: '4px' } },
      statusEl,
      modeBadge(agent)),
    h('div', { style: { marginTop: '8px' } },
      agent.capabilities.map((c) => h('span', { class: 'chip' }, CAPABILITY_LABELS[c] || c))),
    barsEl,
    dl,
    evalBtn);
}

function startAgentsLivePoll(root, ctx, liveIndicator) {
  if (!ctx) return;
  ctx.poll(async () => {
    const fresh = await api('/api/agents');
    for (const a of fresh) {
      const card = root.querySelector(`[data-agent-id="${a.agent_id}"]`);
      if (!card) continue;
      const badgeEl = card.querySelector('.agent-status-badge');
      if (badgeEl) {
        const online = a.online;
        const busy = a.heartbeat_status === 'busy';
        badgeEl.className = 'badge ' + (online ? (busy ? 'busy' : 'ok') : 'offline') + ' agent-status-badge';
        badgeEl.textContent = online ? (busy ? 'Meşgul' : 'Çevrimiçi') : 'Çevrimdışı';
      }
      const lastSeenEl = card.querySelector('.agent-lastseen');
      if (lastSeenEl) lastSeenEl.textContent = formatDateTime(a.last_seen_at);
    }
    liveIndicator.style.opacity = '0.4';
    setTimeout(() => { liveIndicator.style.opacity = '1'; }, 300);
  }, 10_000);
}

function buildTeamCard(state) {
  const team = state.team || [];
  if (!team.length) return null;
  const scores = state.scores || {};
  const rows = team.map((m) => h('tr', null,
    h('td', null, m.title), h('td', null, h('span', { class: 'mono' }, m.model)),
    h('td', null, m.fit != null ? `${Math.round(m.fit)} / 100` : 'sınava girmedi'),
    h('td', { class: 'small muted' }, scores[m.model] ? `kodlama ${scores[m.model].coding} · muhakeme ${scores[m.model].reasoning} · bağlam ${scores[m.model].context} · JSON ${scores[m.model].structured_output}` : '—')));
  return h('div', { class: 'card' },
    h('h2', null, 'Yapay zeka ekibi (dağıtık roller)'),
    h('p', { class: 'muted small' }, 'Her rolü, o role en uygun puanı alan kurulu model üstlenir; puan, rolün ağırlıklarıyla (ör. arka uç için kodlama %60) gerçek sınav sonuçlarından hesaplanır. Sınava girmemiş modellerde rolün öncelik sırası kullanılır.'),
    h('table', { class: 'table' }, h('thead', null, h('tr', null, h('th', null, 'Rol'), h('th', null, 'Model'), h('th', null, 'Role uygunluk'), h('th', null, 'Sınav puanları'))), h('tbody', null, rows)));
}

function buildResultComparison() {
  // PB-53: models compared on the tasks they really did (same data as the dashboard and the CSV), next to their exam scores.
  const box = h('div', { class: 'card' }, h('h2', null, 'Model karşılaştırması — gerçek görev sonuçları'),
    h('p', { class: 'muted small' }, 'Her satır bir modelin platformda gerçekten yaptığı görevlerdir: başarılı / başarısız, başarı oranı, modelin kendi üretim süresi ve Ollama\'nın ölçtüğü hız. Ölçülmeyen değer "ölçülmedi" yazar.'));
  const none = (v) => v === null || v === undefined;
  api('/api/perf/stats').then((perf) => {
    const byModel = new Map();
    for (const r of perf.matrix || []) {
      const key = r.model || '(model bilinmiyor)';
      const m = byModel.get(key) || { done: 0, failed: 0, retried: 0, gen: [], tps: [], types: new Set() };
      m.done += r.done; m.failed += r.failed; m.retried += r.retried; m.types.add(r.task_type);
      if (!none(r.avg_generation_ms)) m.gen.push(r.avg_generation_ms);
      if (!none(r.avg_tokens_per_second)) m.tps.push(r.avg_tokens_per_second);
      byModel.set(key, m);
    }
    const avg = (xs) => (xs.length ? xs.reduce((a, b) => a + b, 0) / xs.length : null);
    const rows = [...byModel.entries()].sort((a, b) => b[1].done - a[1].done).map(([model, m]) => {
      const ended = m.done + m.failed;
      const gen = avg(m.gen);
      const tps = avg(m.tps);
      return h('tr', null, h('td', null, h('span', { class: 'mono' }, model)), h('td', null, `${m.done} / ${m.failed}`), h('td', null, String(m.retried)),
        h('td', null, ended ? `%${Math.round((m.done / ended) * 100)}` : '—'), h('td', null, none(gen) ? 'ölçülmedi' : `${(gen / 1000).toFixed(1)} sn`),
        h('td', null, none(tps) ? 'ölçülmedi' : `${tps.toFixed(1)}`), h('td', { class: 'small muted' }, [...m.types].join(', ')));
    });
    box.append(rows.length ? h('table', { class: 'table' }, h('thead', null, h('tr', null, ...['Model', 'Başarılı / başarısız', 'Yeniden denenen', 'Başarı', 'Üretim süresi ort.', 'Token/sn', 'Görev tipleri'].map((x) => h('th', null, x)))), h('tbody', null, ...rows))
      : h('p', { class: 'muted' }, 'Henüz bir ajanın bitirdiği görev yok; karşılaştırma görevler yapıldıkça dolar.'));
  }).catch((err) => box.append(h('p', { class: 'error' }, err.message || String(err))));
  return box;
}

function buildMasterCard(status) {
  return h('div', { class: 'card' },
    h('h2', null, 'Master ajan'),
    h('dl', { class: 'kv' },
      h('dt', null, 'Model'), h('dd', null, h('span', { class: 'mono' }, status.model)),
      h('dt', null, 'Ollama'), h('dd', null, status.reachable
        ? h('span', { class: 'badge ok' }, 'erişilebilir') : h('span', { class: 'badge danger' }, 'erişilemiyor')),
      h('dt', null, 'Model yüklü'), h('dd', null, status.model_available
        ? h('span', { class: 'badge ok' }, 'evet') : h('span', { class: 'badge danger' }, 'hayır'))),
    h('p', { class: 'muted small', style: { marginBottom: 0 } },
      'Master, gereksinim dokümanlarını kendi bilgisayarındaki bu modelle analiz eder.'));
}

export async function renderAgents(root, ctx) {
  root.replaceChildren(h('div', { class: 'page-inner' }, loading()));
  let agents;
  let status;
  let exam;
  try {
    [agents, status, exam] = await Promise.all([api('/api/agents'), api('/api/master/status'), api('/api/eval/exam').catch(() => ({}))]);
  } catch (err) {
    if (ctx && !ctx.isCurrent()) return;
    root.replaceChildren(h('div', { class: 'page-inner' }, h('div', { class: 'card error' }, err.message)));
    return;
  }
  if (ctx && !ctx.isCurrent()) return;

  const hasOnlineAgent = agents.some((a) => a.online);
  const evalAllBtn = h('button', {
    class: 'btn btn-primary',
    type: 'button',
    disabled: !hasOnlineAgent,
    title: hasOnlineAgent ? 'Çevrimiçi tüm ajanları değerlendir' : 'Çevrimiçi ajan bulunmadığı için değerlendirme devre dışı',
    onclick: (e) => startExam({}, e.currentTarget),
  }, 'Tümünü Değerlendir');
  watchExam();

  const liveIndicator = h('span', { class: 'badge ok', style: { fontSize: '11px', padding: '2px 7px', alignSelf: 'center' } }, '● Canlı');
  const head = h('div', { class: 'page-head' },
    h('div', null,
      h('h1', { class: 'page-title' }, 'Ajanlar'),
      h('p', { class: 'page-lead' }, 'Her ekip üyesinin bilgisayarında çalışan ajan, açılışta master\'a kaydolur ve yeteneklerini bildirir.')),
    h('div', { style: { display: 'flex', gap: '8px', alignItems: 'center' } },
      examStatus, evalAllBtn, h('button', { class: 'btn', onclick: () => renderAgents(root, ctx) }, '↻ Yenile'), liveIndicator));

  const cardContainer = h('div', { class: 'agent-grid' });
  const listSection = agents.length ? cardContainer : h('div', { class: 'card empty-state' },
    h('h3', null, 'Henüz bağlı ajan yok'),
    h('p', { class: 'muted' }, 'Ekip üyelerinin bilgisayarları açıldığında ajanlar burada görünür.'),
    h('p', { class: 'muted' }, 'Kurulum: ', h('code', null, 'agent-node/README.md')));

  root.replaceChildren(h('div', { class: 'page-inner' }, head, buildMasterCard(status), buildTeamCard(exam), buildResultComparison(),
    h('h2', { style: { fontSize: '16px', margin: '6px 0 12px' } }, `Kayıtlı ajanlar (${agents.length})`), listSection));
  for (const agent of agents) {
    const card = await agentCard(agent);
    if (ctx && !ctx.isCurrent()) return;
    cardContainer.appendChild(card);
  }
  if (ctx && !ctx.isCurrent()) return;
  startAgentsLivePoll(root, ctx, liveIndicator);
}
