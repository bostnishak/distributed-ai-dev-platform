// The application built from a project: started automatically once the analysis is done, shown inside the project page.
import { api, h } from './util.js';

const POLL_MS = 3000; // how often the build is asked how far it got
const panels = new Map(); // one panel per project, kept across redraws of the page so the build and the preview are not restarted

function finished(body, job, start) {
  if (job.error) {
    body.replaceChildren(h('p', { class: 'error' }, `Uygulama oluşturulamadı: ${job.error}`), h('button', { class: 'btn', type: 'button', onclick: () => start(true) }, 'Yeniden dene'));
    return;
  }
  const notes = (job.notes || []).map((note) => h('li', null, note));
  body.replaceChildren(
    h('div', { style: { display: 'flex', gap: '8px', flexWrap: 'wrap', marginBottom: '10px' } },
      h('a', { class: 'btn btn-primary', href: job.url, target: '_blank', rel: 'noopener', style: { textDecoration: 'none' } }, 'Uygulamayı yeni sekmede aç'),
      h('button', { class: 'btn', type: 'button', onclick: () => start(true) }, 'Yeniden oluştur')),
    notes.length ? h('ul', { class: 'small' }, notes) : null,
    h('iframe', { src: job.url, title: 'Oluşturulan uygulama', style: { width: '100%', height: '620px', border: '1px solid var(--border, #ddd)', borderRadius: '8px', background: '#fff' } }));
}

export function appPanel(projectId) {
  if (panels.has(projectId)) return panels.get(projectId);
  const body = h('div', null, h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, 'Hazırlanıyor…')));
  const panel = h('div', { class: 'card' }, h('h2', null, 'Uygulama'),
    h('p', { class: 'small' }, 'Ajanların çıktıları birleştirilir, entegrasyon ajanı şartnamedeki eksik uç noktaları ve sayfaları yazar, uygulama yalıtılmış kutuda çalıştırılıp denenir.'), body);
  panels.set(projectId, panel);
  const follow = async (job) => {
    if (!document.contains(panel) && panels.get(projectId) !== panel) return;
    if (job.done) { finished(body, job, start); return; }
    body.replaceChildren(h('div', { class: 'loading' }, h('span', { class: 'spinner' }), h('span', null, job.stage || 'Hazırlanıyor…')));
    setTimeout(async () => {
      try { follow(await api(`/api/projects/${projectId}/web`)); }
      catch (err) { body.replaceChildren(h('p', { class: 'error' }, err.message || String(err))); }
    }, POLL_MS);
  };
  const start = async (again = false) => {
    try { follow(await api(`/api/projects/${projectId}/web${again ? '?rebuild=1' : ''}`, { method: 'POST' })); }
    catch (err) { body.replaceChildren(h('p', { class: 'error' }, err.message || String(err))); }
  };
  start();
  return panel;
}
