// The application built from a project: started automatically once the analysis is done, shown inside the project page.
import { api, h, reachable } from './util.js';

const POLL_MS = 3000; // how often the build is asked how far it got
const panels = new Map(); // one panel per project, kept across redraws of the page so the build and the preview are not restarted

const previews = new Map(); // one frame per address, kept across the progress redraws so it does not reload every few seconds

function preview(url) {
  if (!url) return null;
  if (!previews.has(url)) {
    const frame = h('iframe', { src: reachable(url), title: 'Hazırlanan uygulamanın ön izlemesi', style: { width: '100%', height: '520px', border: '1px dashed var(--border, #ccc)', borderRadius: '8px', background: '#fff' } });
    previews.set(url, h('div', null,
      h('p', { class: 'small' }, 'Ön izleme: uygulama çalışıyor; sayfalar yazılıp denendikçe güncellenir. ',
        h('button', { class: 'btn', type: 'button', onclick: () => { frame.src = frame.src; } }, 'Ön izlemeyi yenile')),
      frame));
  }
  return previews.get(url);
}

function reviseForm(projectId, follow) {
  const text = h('textarea', { rows: 3, placeholder: 'Örn: Liste sayfasına arama kutusu ekle; fiyat alanı negatif olamasın; tablo başlıkları Türkçe olsun.', style: { width: '100%' } });
  const part = h('select', null, h('option', { value: 'both' }, 'Sayfalar ve arka uç'), h('option', { value: 'pages' }, 'Yalnız sayfalar'), h('option', { value: 'backend' }, 'Yalnız arka uç'));
  const said = h('p', { class: 'small' });
  const send = async (event) => {
    event.preventDefault();
    if (!text.value.trim()) { said.textContent = 'Ne değişmesi gerektiğini yaz.'; return; }
    try { follow(await api(`/api/projects/${projectId}/revise`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text: text.value, part: part.value }) })); }
    catch (err) { said.textContent = err.message || String(err); }
  };
  const conform = async () => {
    try { follow(await api(`/api/projects/${projectId}/conform`, { method: 'POST' })); }
    catch (err) { said.textContent = err.message || String(err); }
  };
  return h('form', { class: 'card', style: { marginTop: '12px' }, onsubmit: send },
    h('h3', null, 'Düzelt / revize et'),
    h('p', { class: 'small' }, 'Uygulamada değişmesini ya da düzeltilmesini istediğin şeyleri yaz; ilgili ekip üyesi (arayüz ya da arka uç modeli) uygular, uygulama yeniden denenip açılır.'),
    text, h('div', { style: { display: 'flex', gap: '8px', marginTop: '8px', alignItems: 'center' } }, part, h('button', { class: 'btn btn-primary', type: 'submit' }, 'Düzelt'), h('button', { class: 'btn', type: 'button', title: 'Belgedeki durum kodları, yanıt alanları ve hata mesajlarına fonksiyon fonksiyon uydurur (uzun sürer)', onclick: conform }, 'Belgeye uydur')), said);
}

function finished(body, job, start, follow) {
  if (job.error) {
    body.replaceChildren(h('p', { class: 'error' }, `Uygulama oluşturulamadı: ${job.error}`), h('button', { class: 'btn', type: 'button', onclick: () => start(true) }, 'Yeniden dene'),
      job.url ? null : reviseForm(body.dataset.project, follow));
    return;
  }
  const notes = (job.notes || []).map((note) => h('li', null, note));
  body.replaceChildren(
    h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '10px' } },
      h('a', { class: 'btn btn-primary', href: reachable(job.url), target: '_blank', rel: 'noopener', style: { textDecoration: 'none' } }, 'Uygulamayı yeni sekmede aç'),
      h('button', { class: 'btn', type: 'button', onclick: () => start(true) }, 'Yeniden oluştur'),
      h('button', { class: 'btn', type: 'button', onclick: (event) => toGithub(event.currentTarget, body.dataset.project) }, "GitHub'a gönder")),
    notes.length ? h('ul', { class: 'small' }, notes) : null,
    testRuns(body.dataset.project),
    repoHistory(body.dataset.project),
    h('iframe', { src: reachable(job.url), title: 'Oluşturulan uygulama', style: { width: '100%', height: '620px', border: '1px solid var(--border, #ddd)', borderRadius: '8px', background: '#fff' } }),
    reviseForm(body.dataset.project, follow));
}

function repoHistory(projectId) {
  // PB-32: the shared project repository; every accepted task result is a commit under the agent's name.
  const box = h('details', { class: 'small' }, h('summary', null, 'Ortak proje deposu (git geçmişi)'));
  api(`/api/projects/${projectId}/repo`).then((repo) => {
    box.append(h('p', { class: 'muted' }, `Depo: ${repo.path}`), repo.commits.length ? h('ul', null, ...repo.commits.map((c) =>
      h('li', null, h('span', { class: 'mono' }, c.id), ` ${c.agent} — ${c.message} (${c.files.join(', ')})`)))
      : h('p', { class: 'muted' }, 'Henüz commit yok.'));
  }).catch((err) => box.append(h('p', { class: 'error' }, err.message || String(err))));
  return box;
}

function testRuns(projectId) {
  // Every real run of the agents' own tests in the sandbox: round, exit code, counts (audit finding 3).
  const box = h('details', { class: 'small' }, h('summary', null, 'Ajan testlerinin çalıştırma kayıtları'));
  api(`/api/projects/${projectId}/checks`).then((runs) => {
    box.append(runs.length ? h('ul', null, ...runs.map((r) => h('li', null,
      r.exit_code === null ? `Tur ${r.round}: çalıştırılmadı — ${r.summary}` : `Tur ${r.round}: ${r.passed} geçti, ${r.failed} kaldı, çıkış kodu ${r.exit_code}`)))
      : h('p', { class: 'muted' }, 'Henüz çalıştırma kaydı yok.'));
  }).catch((err) => box.append(h('p', { class: 'error' }, err.message || String(err))));
  return box;
}

async function toGithub(button, projectId) {
  const said = button.parentElement.parentElement.querySelector('.github-said') || h('pre', { class: 'small github-said', style: { whiteSpace: 'pre-wrap' } });
  button.parentElement.after(said);
  button.disabled = true;
  said.textContent = 'Gönderiliyor…';
  try { said.textContent = (await api(`/api/projects/${projectId}/github`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ create: 'private' }) })).message; }
  catch (err) { said.textContent = err.message || String(err); }
  finally { button.disabled = false; }
}

export function appPanel(projectId) {
  if (panels.has(projectId)) return panels.get(projectId);
  const body = h('div', { dataset: { project: String(projectId) } }, h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, 'Hazırlanıyor…')));
  const panel = h('div', { class: 'card' }, h('h2', null, 'Uygulama'),
    h('p', { class: 'small' }, 'Ajanların çıktıları birleştirilir, entegrasyon ajanı şartnamedeki eksik uç noktaları ve sayfaları yazar, uygulama yalıtılmış kutuda çalıştırılıp denenir.'), body);
  panels.set(projectId, panel);
  let began = Date.now();
  let steps = [];
  const follow = async (job) => {
    if (!document.contains(panel) && panels.get(projectId) !== panel) return;
    if (job.done) { began = null; finished(body, job, start, follow); return; }
    if (!began) { began = Date.now(); steps = []; }
    const stage = job.stage || 'Hazırlanıyor…';
    if (steps[steps.length - 1]?.text !== stage) steps.push({ text: stage, at: Date.now() });
    const clock = (ms) => `${Math.floor(ms / 60000)} dk ${Math.floor((ms % 60000) / 1000)} sn`;
    body.replaceChildren(
      h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, `${stage} — ${clock(Date.now() - began)}${job.ends_at ? ` (süre sınırına kalan: ${clock(Math.max(0, job.ends_at * 1000 - Date.now()))})` : ''}`)),
      job.team ? h('p', { class: 'small' }, 'Ekip: ' + job.team.map((m) => `${m.title}: ${m.model}`).join(' · ')) : null,
      h('p', { class: 'small' }, 'Uygulama ilk kez oluşturulurken yerel model arka ucu ve sayfaları yazar, kutuda çalıştırıp dener; en fazla 20 dakika sürer; kalan eksikler not olarak yazılır ve aşağıdaki "Düzelt" alanından istenebilir. Bir kez bitince sonraki açılışlar saniyeler sürer.'),
      h('ol', { class: 'small' }, steps.map((step, i) => h('li', null, `${step.text} (${clock((steps[i + 1]?.at || Date.now()) - step.at)})`))),
      preview(job.preview));
    setTimeout(async () => {
      try { follow(await api(`/api/projects/${projectId}/web`)); }
      catch (err) { body.replaceChildren(h('p', { class: 'error' }, err.message || String(err))); }
    }, POLL_MS);
  };
  const start = async (again = false) => {
    began = Date.now();
    steps = [];
    try { follow(await api(`/api/projects/${projectId}/web${again ? '?rebuild=1' : ''}`, { method: 'POST' })); }
    catch (err) { body.replaceChildren(h('p', { class: 'error' }, err.message || String(err))); }
  };
  start();
  return panel;
}
