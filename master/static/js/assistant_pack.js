// What goes to the server as "history": the whole conversation, never only its tail.
// Old long answers are shortened and project file trees are left out, so hundreds of turns still fit one request.

const BUDGET = 450000; // characters; the server accepts 600000
const RECENT = 40;
const STEPS = [
  { recent: 8000, user: 1500, assistant: 1200 },
  { recent: 8000, user: 600, assistant: 300 },
  { recent: 3000, user: 200, assistant: 60 },
];

function boxWithoutTree(box) {
  if (!box) return undefined;
  const meta = box.workspace || box;
  return { workspace: { id: meta.id, name: meta.name } };
}

function shorten(message, limits, isRecent) {
  const limit = isRecent ? limits.recent : limits[message.role] || limits.assistant;
  const out = { role: message.role, text: String(message.text || '').slice(0, limit) };
  if (message.isError) out.isError = true;
  const box = boxWithoutTree(message.workspace);
  if (box) out.workspace = box;
  return out;
}

export function packHistory(messages) {
  const all = Array.isArray(messages) ? messages : [];
  const firstRecent = all.length - RECENT;
  let packed = [];
  for (const limits of STEPS) {
    packed = all.map((m, i) => shorten(m, limits, i >= firstRecent));
    if (JSON.stringify(packed).length <= BUDGET) return packed;
  }
  // still too long: the opening request, the project last shown and the newest turns stay; the oldest in between go first
  const opening = packed[0];
  const project = packed.findLast((m) => m.workspace);
  let rest = packed.slice(1);
  let kept = [opening, ...rest];
  while (rest.length > RECENT && JSON.stringify(kept).length > BUDGET) {
    rest = rest.slice(10);
    kept = [opening, ...(project && project !== opening && !rest.includes(project) ? [project] : []), ...rest];
  }
  return kept;
}
