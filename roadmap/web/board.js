/* Roadmap board interactions.
 * Drag & drop uses Pointer Events, not HTML5 DnD: the HTML5 API does not fire
 * on touch devices and gives no control over the drag image, so the Pointer
 * Events flow is kept even though it is more code.
 * Same-lane drags only: moving a card across lanes would rewrite its ID
 * prefix, and the prefix is the item identity — never renumber.
 */
const TOKEN = document.querySelector('meta[name="board-token"]').content;
const boardEl = document.getElementById('board');
const batchesEl = document.getElementById('batches');
const statEl = document.getElementById('stat-line');
const saveEl = document.getElementById('save-state');
const toastEl = document.getElementById('toast');
const dropLine = document.getElementById('drop-line');
const searchEl = document.getElementById('search');
const filtersEl = document.getElementById('status-filters');
const projectsEl = document.getElementById('projects');

/* ── i18n ─────────────────────────────
   Board copy ships in en + zh; toggle persists in localStorage.
   Dynamic values are interpolated via replace('%s', ...) — never template user data into keys. */
const STRINGS = {
  en: {
    doc_title: 'Roadmap Board · %s',
    brand: 'Roadmap',
    search_placeholder: 'Search id / title / refs',
    loading: 'Loading…',
    save_ok: 'Saved',
    save_saving: 'Saving…',
    save_refresh_failed: 'Refresh failed',
    save_failed: 'save failed',
    status_ready: 'Ready',
    status_in_progress: 'In flight',
    status_verifying: 'Verify',
    status_blocked: 'Blocked',
    status_done: 'Done',
    stat_line: '%s items · ready %s · in flight %s · verify %s · blocked %s · done %s',
    data_stamp: ' · data %s',
    load_failed: 'Load failed: %s',
    saved_reorder: 'Saved: %s',
    order_unchanged: 'Order unchanged',
    stale_client: 'stale client state (item set mismatch) — refresh and retry',
    no_cross_lane: 'Cross-lane drags are rejected: the ID prefix is the item identity — create a new item and migrate',
    parse_errors_toast: '%s item parse error(s), see check.py',
    no_registry: 'no usable projects in projects.json',
    batch_n: 'Batch %s',
    batch_with_inflight: 'Batch %s (has in-flight)',
    no_ready: 'no ready items right now',
    scope_tag: 'scope %s',
    deps_tag: 'deps %s',
    ms_criteria: 'what counts as done',
    ms_sub: '%s/%s done · %s in flight · %s verify · %s blocked',
    ms_unscheduled: 'unscheduled',
    lane_empty: '(empty lane)',
    items_suffix: ' items',
    err_flag: ' ⚠',
    verify_pending: 'pending',
    verify_pass: 'pass',
    verify_fail: 'fail',
    verify_unverified: 'unverified',
    verify_unjudgeable: 'unjudgeable',
    verify_blocked: 'blocked',
    verify_unknown: 'unknown',
    verify_unassigned: 'unassigned',
    deps_jump: 'click to highlight dependencies',
    session_chip: 'open source session: %s',
    landing_chip: 'latest landing record (%s)',
    landing_files: '%s files',
    verify_chip: 'verify refs: %s',
    ms_hint_explicit: 'explicit on item',
    ms_hint_default: 'lane default — set the item milestone to override',
    status_select: 'changing status writes back to frontmatter',
    status_change_failed: 'status change failed',
    evidence_none: 'no evidence',
    ptab_parse_errors: 'has parse errors',
  },
  zh: {
    doc_title: '路线图看板 · %s',
    brand: '路线图',
    search_placeholder: '搜索 id / 标题 / 引用',
    loading: '载入中…',
    save_ok: '已保存',
    save_saving: '保存中…',
    save_refresh_failed: '刷新失败',
    save_failed: '保存失败',
    status_ready: '可开工',
    status_in_progress: '在飞',
    status_verifying: '待验',
    status_blocked: '阻塞',
    status_done: '完成',
    stat_line: '%s 条 · 可开工 %s · 在飞 %s · 待验 %s · 阻塞 %s · 完成 %s',
    data_stamp: ' · 数据 %s',
    load_failed: '载入失败：%s',
    saved_reorder: '已保存：%s',
    order_unchanged: '顺序未变',
    stale_client: '前端数据已过期（条目集合不一致），请刷新后再拖',
    no_cross_lane: '跨泳道不可拖：ID 前缀 = 条目身份，需新建条目并迁移',
    parse_errors_toast: '条目有 %s 个解析错误，见 check.py',
    no_registry: 'projects.json 里没有可用项目',
    batch_n: '批 %s',
    batch_with_inflight: '批 %s（含在飞）',
    no_ready: '当前没有可开工项',
    scope_tag: '写域 %s',
    deps_tag: '依赖 %s',
    ms_criteria: '算完成的判据',
    ms_sub: '%s/%s 完成 · %s 在飞 · %s 待验 · %s 阻塞',
    ms_unscheduled: '未排期',
    lane_empty: '（空泳道）',
    items_suffix: '条',
    err_flag: ' ⚠',
    verify_pending: '待验',
    verify_pass: '已验',
    verify_fail: '验失败',
    verify_unverified: '未验出',
    verify_unjudgeable: '判据缺失',
    verify_blocked: '被包卡住',
    verify_unknown: '无验证项',
    verify_unassigned: '未装车',
    deps_jump: '点击高亮依赖',
    session_chip: '打开来源对话：%s',
    landing_chip: '最近一次落地记录（%s）',
    landing_files: '%s 个文件',
    verify_chip: '验证项：%s',
    ms_hint_explicit: '条目显式归属',
    ms_hint_default: '按泳道默认归属，改条目 milestone 可覆盖',
    status_select: '改状态会写回 frontmatter',
    status_change_failed: '状态修改失败',
    evidence_none: '无证据',
    ptab_parse_errors: '有解析错误',
  },
};
let lang = localStorage.getItem('roadmap.lang')
  || (navigator.language && navigator.language.toLowerCase().startsWith('zh') ? 'zh' : 'en');
const t = (key, ...args) => {
  let s = STRINGS[lang]?.[key] ?? STRINGS.en[key] ?? key;
  args.forEach((a) => { s = s.replace('%s', a); });
  return s;
};
function renderI18n() {
  document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
  document.title = t('doc_title', DATA?.project_name || activeProject || '');
  searchEl.placeholder = t('search_placeholder');
  const brand = document.getElementById('brand');
  if (brand) brand.textContent = t('brand');
  const btn = document.getElementById('lang-toggle');
  if (btn) btn.textContent = lang === 'zh' ? 'EN' : '中文';
  if (!DATA) statEl.textContent = t('loading');
  setSave(saveKey);
}
function setLang(next) {
  lang = next;
  localStorage.setItem('roadmap.lang', next);
  renderI18n();
  if (PROJECTS.length) renderProjects();
  if (DATA) {
    renderStats(DATA.items);
    renderFilters(DATA.items);
    renderMilestones();
    renderBatches(DATA.batches, DATA.items);
    renderLanes(DATA.items);
    applyFilter();
  }
}

const STATUS_ORDER = ['ready', 'in-progress', 'verifying', 'blocked', 'done'];
/* Status labels resolve through t() at render time so a language toggle
   re-labels them without a reload. STATUS_ORDER is language-independent. */
const statusLabel = (s) => t(`status_${String(s).replace(/-/g, '_')}`);

let DATA = null;
let PROJECTS = [];
let activeProject = '';
let activeStatus = new Set();
let query = '';

/* ── utils ─────────────────────────────── */
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) =>
  ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

function toast(message, isError = false) {
  toastEl.textContent = message;
  toastEl.classList.toggle('err', isError);
  toastEl.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => toastEl.classList.remove('show'), isError ? 4200 : 2200);
}

let saveKey = 'save_ok';
function setSave(key) {
  saveKey = key;
  saveEl.textContent = t(key);
  saveEl.classList.toggle('dirty', key !== 'save_ok');
}

async function api(path, body) {
  const res = await fetch(path, {
    method: body ? 'POST' : 'GET',
    headers: body ? { 'Content-Type': 'application/json', 'X-Board-Token': TOKEN } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  return res.json();
}

/* ── render ─────────────────────────────── */

/* Project tabs: name + summary. Switching reloads the whole board
   (lanes and items are per-project data). */
function renderProjects() {
  if (!projectsEl) return;
  projectsEl.innerHTML = PROJECTS.map((p) => {
    const s = p.summary || {};
    const active = p.key === activeProject;
    const err = p.errors?.length ? t('err_flag') : '';
    return `
      <button class="ptab${active ? ' on' : ''}" data-key="${esc(p.key)}"
              title="${esc(p.root)}${p.errors?.length ? ` · ${esc(t('ptab_parse_errors'))}` : ''}">
        ${esc(p.name)}<span class="psum">${s.total ?? '–'}<i>${esc(t('items_suffix'))}</i>${err}</span>
      </button>`;
  }).join('');
  projectsEl.querySelectorAll('.ptab').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.dataset.key === activeProject) return;
      activeProject = btn.dataset.key;
      renderProjects();
      load().catch((err) => toast(t('load_failed', err.message), true));
    });
  });
}

async function ensureProjects() {
  if (activeProject) return;
  PROJECTS = (await api('/api/projects')).projects || [];
  if (!PROJECTS.length) throw new Error(t('no_registry'));
  activeProject = PROJECTS[0].key;
  renderProjects();
}

function renderStats(items) {
  const n = (k) => items.filter((i) => i.category === k).length;
  const stamp = DATA?.generated_at ? t('data_stamp', DATA.generated_at.slice(11, 19)) : '';
  statEl.textContent =
    t('stat_line', items.length, n('ready'), n('busy'), n('verify'), n('blocked'), n('done')) + stamp;
}

function renderFilters(items) {
  const counts = Object.fromEntries(STATUS_ORDER.map((s) => [s, 0]));
  items.forEach((i) => { counts[i.category] = (counts[i.category] || 0) + 1; });
  filtersEl.innerHTML = STATUS_ORDER.map((s) => `
    <button class="chip" data-status="${s}" aria-pressed="${activeStatus.has(s)}">
      ${esc(statusLabel(s))} ${counts[i_next(s)] ?? counts[s] ?? 0}
    </button>`).join('');
  filtersEl.querySelectorAll('.chip').forEach((btn) => {
    btn.addEventListener('click', () => {
      const s = btn.dataset.status;
      activeStatus.has(s) ? activeStatus.delete(s) : activeStatus.add(s);
      renderFilters(DATA.items);
      applyFilter();
    });
  });
}
function i_next(s) {
  if (s === 'in-progress') return 'busy';
  if (s === 'verifying') return 'verify';
  return s;
}

function renderBatches(batches, items) {
  if (!batches.length) { batchesEl.innerHTML = `<span class="batch">${esc(t('no_ready'))}</span>`; return; }
  batchesEl.innerHTML = batches.map((ids, idx) => {
    const label = ids.length && items.find((i) => i.id === ids[0])?.status === 'in-progress'
      ? t('batch_with_inflight', idx + 1) : t('batch_n', idx + 1);
    const pids = ids.map((id) => `<span class="pid" data-jump="${esc(id)}">${esc(id)}</span>`).join('');
    return `<div class="batch"><b>${esc(label)}</b>${pids}</div>`;
  }).join('');
  batchesEl.querySelectorAll('.pid').forEach((el) => el.addEventListener('click', () => {
    const card = boardEl.querySelector(`.card[data-id="${el.dataset.jump}"]`);
    if (!card) return;
    card.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    card.classList.add('dep-hit');
    setTimeout(() => card.classList.remove('dep-hit'), 1400);
  }));
}

/* Verify states: keys are the wire vocabulary coming from DATA; values are
   i18n keys resolved at render time. */
const VERIFY_LABEL = {
  pending: 'verify_pending', pass: 'verify_pass', fail: 'verify_fail',
  unverified: 'verify_unverified', unjudgeable: 'verify_unjudgeable',
  blocked: 'verify_blocked', unknown: 'verify_unknown', unassigned: 'verify_unassigned',
};

function milestoneChip(item) {
  if (!item.milestone_resolved) return '';
  const star = item.milestone_is_default ? '*' : '';
  const hint = item.milestone_is_default ? t('ms_hint_default') : t('ms_hint_explicit');
  return `<span class="tag ms" title="${esc(hint)}">🎯 ${esc(item.milestone_resolved)}${star}</span>`;
}

function sessionChip(item) {
  if (!item.sessions?.length) return '';
  const first = DATA.session_index?.[item.sessions[0]];
  const label = first ? first.title : item.sessions[0];
  const href = first ? first.link : `zcode://session/${item.sessions[0]}`;
  const more = item.sessions.length > 1 ? ` +${item.sessions.length - 1}` : '';
  return `<a class="tag chat" href="${esc(href)}" title="${esc(t('session_chip', label))}">💬 ${esc(label.slice(0, 12))}${more}</a>`;
}

function landingChip(item) {
  const hit = (DATA.landings || {})[item.id];
  if (!hit) return '';
  const tests = hit.tests ? ` · ${hit.tests}` : '';
  return `<span class="tag landed" title="${esc(t('landing_chip', hit.date))}">📦 ${esc(t('landing_files', hit.files))}${esc(tests)}</span>`;
}

function verifyChip(item) {
  const states = item.verify_states || [];
  if (!states.length) return '';
  const worst = states.includes('fail') ? 'fail'
    : states.includes('pending') ? 'pending'
      : states.includes('unjudgeable') ? 'unjudgeable'
        : states.includes('blocked') ? 'blocked'
          : states.includes('unverified') ? 'unverified'
            : states[0];
  const ids = item.verify_ref.join(', ');
  return `<span class="tag verify ${esc(worst)}" title="${esc(t('verify_chip', ids))}">✓ ${esc(t(VERIFY_LABEL[worst] || worst))}</span>`;
}

function cardHtml(item) {
  const deps = item.deps.length
    ? `<span class="tag deps" data-deps="${esc(item.deps.join(','))}" title="${esc(t('deps_jump'))}">${esc(t('deps_tag', item.deps.length))}</span>`
    : '';
  const blocked = item.category === 'blocked' && item.defer_trigger
    ? `<span class="tag warn" title="${esc(item.defer_trigger)}">${esc(item.defer_trigger.slice(0, 18))}…</span>` : '';
  const scope = item.write_scope.length ? `<span class="tag">${esc(t('scope_tag', item.write_scope.length))}</span>` : '';
  const claimed = item.claimed_by ? `<span class="tag">${esc(item.claimed_by)}</span>` : '';
  const options = STATUS_ORDER
    .map((s) => `<option value="${s}" ${s === item.status ? 'selected' : ''}>${esc(statusLabel(s))}</option>`).join('');
  return `
    <article class="card" data-id="${esc(item.id)}" data-category="${item.category}"
             data-track="${esc(item.track)}" tabindex="0" aria-label="${esc(item.id)} ${esc(item.title)}">
      <div class="card-top">
        <span class="id">${esc(item.id)}</span>
        <span class="prio">P${item.priority}</span>
        <select class="status-select" data-id="${esc(item.id)}" title="${esc(t('status_select'))}">${options}</select>
      </div>
      <h3 class="title">${esc(item.title)}</h3>
      <div class="meta">
        <span class="tag">${esc(item.evidence || t('evidence_none'))}</span>
        ${milestoneChip(item)}${verifyChip(item)}${landingChip(item)}${sessionChip(item)}
        ${deps}${scope}${claimed}${blocked}
      </div>
    </article>`;
}

function renderMilestones() {
  const el = document.getElementById('milestones');
  if (!el) return;
  const list = DATA.milestones || [];
  if (!list.length) { el.innerHTML = ''; return; }
  el.innerHTML = list.map((m) => {
    const rows = DATA.items.filter((i) => i.milestone_resolved === m.id);
    const done = rows.filter((i) => i.status === 'done').length;
    const busy = rows.filter((i) => i.status === 'in-progress').length;
    const verify = rows.filter((i) => i.status === 'verifying').length;
    const blocked = rows.filter((i) => i.category === 'blocked').length;
    const pct = rows.length ? Math.round((done / rows.length) * 100) : 0;
    const criteria = (m.criteria || []).map((c) => `<li>${esc(c)}</li>`).join('');
    return `
      <article class="ms-card">
        <header>
          <span class="id">${esc(m.id)}</span>
          <strong>${esc(m.title)}</strong>
          <span class="tag">${esc(m.status)}</span>
          <span class="tag">${esc(m.target || t('ms_unscheduled'))}</span>
        </header>
        <div class="bar" title="${done}/${rows.length}"><i style="width:${pct}%"></i></div>
        <div class="sub">${esc(t('ms_sub', done, rows.length, busy, verify, blocked))}</div>
        <details><summary>${esc(t('ms_criteria'))}</summary><ul>${criteria}</ul></details>
      </article>`;
  }).join('');
}

function renderLanes(items) {
  boardEl.innerHTML = DATA.tracks.map((track) => {
    const rows = items.filter((i) => i.track === track.slug)
      .sort((a, b) => a.priority - b.priority || a.id.localeCompare(b.id));
    return `
      <section class="lane" data-track="${esc(track.slug)}">
        <header class="lane-head">
          <span class="name">${esc(track.name)}</span>
          <span class="slug">${esc(track.slug)}</span>
          <span class="count">${rows.length}</span>
        </header>
        <div class="lane-body" data-track="${esc(track.slug)}">
          ${rows.map(cardHtml).join('') || `<div class="empty">${esc(t('lane_empty'))}</div>`}
        </div>
      </section>`;
  }).join('');
  wireCards();
}

function applyFilter() {
  const q = query.trim().toLowerCase();
  document.body.classList.toggle('filtering', Boolean(q) || activeStatus.size > 0);
  // chips filter on the status vocabulary (in-progress/verifying) while
  // item.category uses busy/verify — i_next maps between the two before comparing
  const activeCats = new Set([...activeStatus].map(i_next));
  boardEl.querySelectorAll('.card').forEach((card) => {
    const item = DATA.items.find((i) => i.id === card.dataset.id);
    if (!item) return;
    const statusOk = activeCats.size === 0 || activeCats.has(item.category);
    const hay = [item.id, item.title, ...item.refs, ...item.write_scope].join(' ').toLowerCase();
    card.classList.toggle('hidden', !(statusOk && (!q || hay.includes(q))));
  });
  boardEl.querySelectorAll('.lane').forEach((lane) => {
    const visible = lane.querySelectorAll('.card:not(.hidden)').length;
    lane.querySelector('.count').textContent = visible;
  });
}

function wireCards() {
  boardEl.querySelectorAll('.status-select').forEach((sel) => {
    sel.addEventListener('change', async () => {
      const id = sel.dataset.id;
      const next = sel.value;
      setSave('save_saving');
      const res = await api('/api/status', { project: activeProject, id, status: next });
      if (!res.ok) { toast(res.message || t('status_change_failed'), true); await load({ keepScroll: true }); return; }
      setSave('save_ok'); toast(res.message);
      await load({ keepScroll: true });
    });
  });
  boardEl.querySelectorAll('.tag.deps').forEach((tag) => {
    tag.addEventListener('click', (e) => {
      e.stopPropagation();
      const ids = (tag.dataset.deps || '').split(',').filter(Boolean);
      const already = boardEl.querySelectorAll('.card.dep-hit').length > 0;
      boardEl.querySelectorAll('.card.dep-hit').forEach((c) => c.classList.remove('dep-hit'));
      if (already) return;
      let first = null;
      ids.forEach((id) => {
        const card = boardEl.querySelector(`.card[data-id="${id}"]`);
        if (card) { card.classList.add('dep-hit'); first ??= card; }
      });
      first?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
    });
  });
  boardEl.querySelectorAll('.card').forEach((card) => {
    card.addEventListener('keydown', (e) => {
      if (!e.altKey || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
      e.preventDefault();
      const body = card.closest('.lane-body');
      const cards = [...body.querySelectorAll('.card')];
      const idx = cards.indexOf(card);
      const swap = e.key === 'ArrowUp' ? cards[idx - 1] : cards[idx + 1];
      if (!swap) return;
      if (e.key === 'ArrowUp') body.insertBefore(card, swap);
      else body.insertBefore(swap, card);
      commitOrder(body);
    });
  });
}

/* ── drag & drop (Pointer Events) ──────
   Pointer Events instead of HTML5 DnD: the HTML5 API never fires on touch
   devices and offers no control over the drag image, so the whole flow is
   driven by pointerdown/pointermove/pointerup. */
let drag = null;

boardEl.addEventListener('pointerdown', (e) => {
  if (e.button !== 0) return;
  const card = e.target.closest('.card');
  if (!card || e.target.closest('select')) return;
  const rect = card.getBoundingClientRect();
  drag = {
    card, body: card.closest('.lane-body'), rect,
    startX: e.clientX, startY: e.clientY, offsetY: e.clientY - rect.top,
    moved: false, ghost: null,
  };
  window.addEventListener('pointermove', onDragMove);
  window.addEventListener('pointerup', onDragEnd, { once: true });
});

function onDragMove(e) {
  if (!drag) return;
  if (!drag.moved) {
    if (Math.hypot(e.clientX - drag.startX, e.clientY - drag.startY) < 6) return;
    drag.moved = true;
    drag.card.classList.add('dragging');
    const ghost = drag.card.cloneNode(true);
    ghost.classList.add('ghost');
    ghost.style.width = `${drag.rect.width}px`;
    ghost.style.left = `${drag.rect.left}px`;
    drag.ghost = ghost;
    document.body.appendChild(ghost);
  }
  drag.ghost.style.top = `${e.clientY - drag.offsetY}px`;

  const idx = insertionIndex(drag.body, e.clientY);
  const cards = [...drag.body.querySelectorAll('.card:not(.dragging)')];
  const ref = cards[idx];
  const laneRect = drag.body.getBoundingClientRect();
  const y = ref ? ref.getBoundingClientRect().top - 5 : (cards.at(-1)?.getBoundingClientRect().bottom ?? laneRect.top + 6) + 4;
  dropLine.hidden = false;
  dropLine.style.left = `${laneRect.left + 8}px`;
  dropLine.style.width = `${laneRect.width - 16}px`;
  dropLine.style.top = `${y}px`;

  const overOther = !document.elementFromPoint(e.clientX, e.clientY)?.closest(`.lane-body[data-track="${drag.body.dataset.track}"]`);
  drag.card.style.cursor = overOther ? 'not-allowed' : '';
}

function insertionIndex(body, y) {
  const cards = [...body.querySelectorAll('.card:not(.dragging)')];
  for (let i = 0; i < cards.length; i += 1) {
    const r = cards[i].getBoundingClientRect();
    if (y < r.top + r.height / 2) return i;
  }
  return cards.length;
}

async function onDragEnd(e) {
  window.removeEventListener('pointermove', onDragMove);
  dropLine.hidden = true;
  if (!drag) return;
  const { card, body, moved, ghost } = drag;
  drag = null;
  if (!moved) { ghost?.remove(); card.classList.remove('dragging'); return; }

  ghost?.remove();
  card.style.cursor = '';

  const overSelf = document.elementFromPoint(e.clientX, e.clientY)?.closest(`.lane-body[data-track="${body.dataset.track}"]`);
  if (!overSelf) {
    card.classList.remove('dragging');
    toast(t('no_cross_lane'), true);
    return;
  }
  // insertionIndex must exclude the dragged card itself (it still carries .dragging here)
  const idx = insertionIndex(body, e.clientY);
  const cards = [...body.querySelectorAll('.card:not(.dragging)')];
  const ref = cards[idx];
  card.classList.remove('dragging');
  body.insertBefore(card, ref ?? null);
  await commitOrder(body);
}

async function commitOrder(body) {
  const ids = [...body.querySelectorAll('.card')].map((c) => c.dataset.id);
  setSave('save_saving');
  const res = await api('/api/reorder', { project: activeProject, track: body.dataset.track, ids });
  if (!res.ok) {
    toast(res.message || t('save_failed'), true);
    await load({ keepScroll: true });
    return;
  }
  setSave('save_ok');
  toast(res.changed?.length ? t('saved_reorder', res.changed.join(lang === 'zh' ? '，' : ', ')) : t('order_unchanged'));
  await load({ keepScroll: true });
}

/* ── load ─────────────────────────────── */
async function load({ keepScroll = false } = {}) {
  const scrollX = keepScroll ? boardEl.scrollLeft : 0;
  const laneScroll = new Map();
  if (keepScroll) boardEl.querySelectorAll('.lane-body').forEach((b) => laneScroll.set(b.dataset.track, b.scrollTop));

  await ensureProjects();
  DATA = await api(`/api/board?project=${encodeURIComponent(activeProject)}`);
  renderI18n();  // title / placeholder / static labels follow the active language
  renderProjects();  // summary counts live outside /api/board; the auto-refresh brings them back after a switch
  if (DATA.errors?.length) toast(t('parse_errors_toast', DATA.errors.length), true);
  renderStats(DATA.items);
  renderFilters(DATA.items);
  renderMilestones();
  renderBatches(DATA.batches, DATA.items);
  renderLanes(DATA.items);
  applyFilter();
  boardEl.scrollLeft = scrollX;
  laneScroll.forEach((top, track) => {
    const body = boardEl.querySelector(`.lane-body[data-track="${track}"]`);
    if (body) body.scrollTop = top;
  });
  setSave('save_ok');
}

searchEl.addEventListener('input', () => { query = searchEl.value; applyFilter(); });

document.getElementById('lang-toggle')?.addEventListener('click', () => setLang(lang === 'zh' ? 'en' : 'zh'));

/* Auto-refresh: while the board is open, edits and verifications made
   elsewhere should show up on their own. Skip while a drag is in progress,
   the tab is hidden, a save is running, or a status <select> has focus —
   refreshing in those moments would break the drag or snap the dropdown shut. */
const REFRESH_MS = 30000;
let refreshing = false;
setInterval(async () => {
  if (refreshing || document.hidden) return;
  if (document.querySelector('.card.dragging')) return;
  if (document.activeElement?.classList?.contains('status-select')) return;
  refreshing = true;
  try {
    PROJECTS = (await api('/api/projects')).projects || PROJECTS;
    renderProjects();
    await load({ keepScroll: true });
  } catch (err) {
    setSave('save_refresh_failed');
  } finally {
    refreshing = false;
  }
}, REFRESH_MS);

renderI18n();
load().catch((err) => toast(t('load_failed', err.message), true));
