/* ---- Small helpers ---- */

const $ = s => document.querySelector(s);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const box = (tag, cls, ...nodes) => {
  const e = el(tag, cls);
  e.append(...nodes.filter(n => n != null && n !== ''));
  return e;
};
const button = (text, act, cls = 'ln') => {
  const b = el('button', cls, text);
  b.onclick = act;
  return b;
};
const link = (text, url, cls = 'ln') => {
  const a = el('a', cls, text);
  a.href = url;
  return a;
};
// Replaces a box's content and keeps the keyboard focus on the same place in it.
const fill = (e, ...nodes) => {
  const at = [...e.querySelectorAll('button')].indexOf(document.activeElement);
  e.replaceChildren(...nodes);
  if (at >= 0) e.querySelectorAll('button')[at]?.focus();
};
// A sentence in a paragraph, its dates kept on one line.
const para = (text, cls) => box('p', cls || '', ...text.split(/(\d{4}-\d\d-\d\d(?: \d\d:\d\d)?)/).map((part, i) => i % 2 ? el('span', 'nb', part) : part));
const plural = (n, word) => `${n} ${word}${n == 1 ? '' : 's'}`;
const label = v => v ? v[0].toUpperCase() + v.slice(1) : '';
const percent = v => v > 0 && v < .01 ? '<1%' : Math.round(v * 100) + '%';
// What a view cannot show, with the reason, where some of the queries it is made from failed; '' when none did.
const unread = (failed, what, ...queries) => {
  const why = [...new Set(queries.map(q => failed[q]).filter(Boolean))];
  return why.length ? `${what} could not be read: ${why.join('; ').replace(/\.$/, '')}.` : '';
};
const listed = names => names.length < 2 ? names.join('') : names.slice(0, -1).join(', ') + ' and ' + names.at(-1);

const RELEASES = 'https://github.com/KitSprout/nestbox/releases';
const releaseOf = v => v ? `${RELEASES}/tag/v${v}` : RELEASES;
const CHANGELOG = 'https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md';
const DOCS = 'https://kitsprout.github.io/nestbox/';

// Times, all in the computer's zone as it is now.
const MIN = 6e4, HOUR = 36e5, DAY = 864e5;
let D, NOW = 0, OFFSET = 0;
const iso = t => new Date(t + OFFSET).toISOString();
const hm = t => iso(t).slice(11, 16);
const hms = t => iso(t).slice(11, 19);
const date = t => iso(t).slice(0, 10);
const shortDate = t => iso(t).slice(5, 10); // for axis ticks
const full = t => date(t) + ' ' + hms(t);
const moment = t => date(t) + ' ' + hm(t);
const near = t => date(t) == date(NOW) ? hm(t) : moment(t); // the date only when it is another day
const span = (a, b) => `${near(a)} to ${date(a) == date(b) ? hm(b) : near(b)}`;
// The same for what is said to be of the last 24 hours, where the date says nothing more.
const nearDay = t => NOW - t < DAY ? hm(t) : moment(t);
const spanDay = (a, b) => `${nearDay(a)} to ${hm(b)}`;
const midnight = t => Math.floor((t + OFFSET) / DAY) * DAY - OFFSET;
const nb = text => el('span', 'nb', text);
const long = v => v < 90 * 1000 ? `${Math.max(1, Math.round(v / 1000))} seconds`
  : v < 10 * MIN ? `${+(v / MIN).toFixed(1)} minutes`
  : v < 100 * MIN ? `${Math.round(v / MIN)} minutes`
  : v < 2 * DAY ? `${+(v / HOUR).toFixed(1)} hours` : `${+(v / DAY).toFixed(1)} days`;
const about = v => v < 100 * MIN ? plural(Math.max(1, Math.round(v / MIN)), 'minute')
  : v < 2 * DAY ? plural(Math.round(v / HOUR), 'hour') : plural(Math.round(v / DAY), 'day');

/* ---- Search, shared by the last six tabs ---- */

const query = () => $('#q').value.trim().toLowerCase();
const matches = (...texts) => texts.join('\n').toLowerCase().includes(query());
// Puts text in an element, with what is searched for marked.
const put = (e, text) => {
  const w = query(), low = text.toLowerCase();
  let i = 0, j;
  while (w && (j = low.indexOf(w, i)) >= 0) {
    e.append(text.slice(i, j), el('mark', '', text.slice(j, j + w.length)));
    i = j + w.length;
  }
  e.append(text.slice(i));
  return e;
};
const titled = (e, title, address) => {
  put(e, title).append(put(el('small', 'ad'), address));
  return e;
};
// How many matches each tab has, and what an empty one says: which others have some.
const found = {};
const empty = (text, here) => {
  const p = el('p', 'none', text);
  if (query()) for (const v in found) if (v != here && found[v]) p.append(link(`${label(v)} has ${found[v]}`, '#' + v));
  return p;
};
const segments = (e, options, now, act) => fill(e, ...options.map(([k, name]) => {
  const b = button(name, () => act(k), '');
  b.ariaPressed = k === now;
  return b;
}));

/* ---- The days shown, shared by Timeline, Sessions and Records ---- */

const RANGES = [[1, '1 day'], [7, '7 days'], [30, '30 days'], [90, '90 days']];
let days = 1, R = [], SESSIONS = [], OTHERS = 0, MIXED = false, FAILED = {};
const ranges = {};
const inWords = () => days == 1 ? 'in the last 24 hours' : `in the last ${days} days`;
const use = r => {
  days = r.days;
  R = r.records.map(record);
  SESSIONS = r.sessions;
  OTHERS = r.others; // how many are of another account and not counted
  MIXED = r.mixed; // whether those of several accounts are, as the one in use is not known
  FAILED = r.failed;
  const parts = [...new Set(R.map(r => r.x.comp).filter(Boolean))].sort(), was = $('#cp').value;
  $('#cp').replaceChildren(new Option('All components', ''), ...parts.map(c => new Option(c, c)));
  $('#cp').value = parts.includes(was) ? was : '';
  $('#rn').textContent = R.filter(r => r.routine).length;
};
let asked = 0;
const setDays = async d => {
  const mine = ++asked;
  for (const e of document.querySelectorAll('.rg')) segments(e, RANGES, d, setDays);
  if (!ranges[d]) {
    try {
      ranges[d] = await get('api/range?days=' + d);
    } catch (e) {
      if (mine == asked) { draw(); $('#hint').textContent = e.message }
      return;
    }
  }
  if (mine != asked) return;
  whole();
  use(ranges[d]);
  draw();
  drawTimeline();
};

/* ---- Records ---- */

const ROUTINE = new Set(['online.heartbeat', 'resources.sweep', 'sessions.spool', 'keeper.log_debug']);
// The log of Nestbox before 0.5.0 has other names for the records of updates, and is kept for a while.
const NAMED = { 'selfupdate.warden': 'nestbox.warden', 'claudever.version': 'claude.version' };
const opOf = x => NAMED[x.op] || x.op;
// A record's word, its colour and its text, the same in every view.
const describe = ([, kind, level, folder, message, x]) => {
  const who = x.scope == 'host' ? D.host : folder, state = s => s == 'down' ? 'offline' : s;
  if (opOf(x) == 'nestbox.warden' && x.to) return ['Update', 'good', `Nestbox ${x.from} → ${x.to}`];
  if (opOf(x) == 'claude.version' && ['in_use', 'active'].includes(x.state)) return ['Update', 'good', `Claude Code ${x.version}`];
  if (opOf(x) == 'claude.version') return ['Log', '', `Claude Code ${x.version}: ${String(x.state).replaceAll('_', ' ')}`];
  if (x.op == 'status.change' && x.state == 'down') return ['State', 'bad', `${who} went offline`];
  if (x.op == 'status.change' && x.was == 'down') return ['State', 'good', `${who} is back online`];
  if (x.op == 'status.change') return ['State', '', x.was ? `${who}: ${state(x.was)} → ${state(x.state)}` : `${who}: ${state(x.state)}`];
  // Log messages start in small letters or not, by their writer; events and changes may start with a command or a key.
  const text = kind == 'log' ? message.replace(/^[a-z](?=[a-z]* )/, c => c.toUpperCase()) : message.replace(' -> ', ' → ');
  if (level == 'warn' || level == 'error') return ['Warning', 'bad', text];
  if (kind != 'log') return [label(kind), 'note', text];
  return ['Log', '', text + (x.from != null && x.to != null ? ` (${x.from} → ${x.to})` : x.version ? ` (${x.version})` : '')];
};
const shown = v => typeof v == 'string' && /^\d{4}-\d\d-\d\dT[\d:.]+(Z|[+-]\d\d:\d\d)$/.test(v) ? full(Date.parse(v))
  : v && typeof v == 'object' ? JSON.stringify(v) : String(v);
const record = (r, id) => {
  const [t, kind, level, folder, raw, x] = r, [word, tone, text] = describe(r), plain = word == 'Update' || word == 'State';
  const warn = level == 'warn' || level == 'error';
  return {
    id, t, x, word, tone, text, raw, kind, warn, folder,
    part: plain ? '' : folder || x.comp || '',
    routine: kind == 'log' && ROUTINE.has(x.op),
    key: kind != 'log' || warn || word == 'Update' || x.op == 'status.change' && x.scope == 'folder' && tone != '',
    all: [text, raw, folder, word, ...Object.values(x).map(shown)].join('\n').toLowerCase(),
  };
};

const KINDS = [['key', 'Highlights'], ['warn', 'Warnings'], ['event', 'Events'], ['change', 'Changes'], ['', 'All']];
const PAGE = 300; // rows drawn at once
let kind = 'key', part = null, around = null, cid = null, most = PAGE;
const whole = () => { part = around = cid = null; most = PAGE };

const picked = () => {
  if (around != null) return R.filter(r => Math.abs(r.t - around) <= 5 * MIN);
  if (cid) return R.filter(r => r.x.cid == cid);
  const w = query(), comp = kind ? '' : $('#cp').value, routine = !kind && $('#rt').checked;
  return R.filter(r => (!kind || (kind == 'key' ? r.key : kind == 'warn' ? r.warn : r.kind == kind))
    && (!comp || r.x.comp == comp) && (routine || !r.routine) && (!w || r.all.includes(w)));
};
// The same record again within a minute becomes one row. The list is newest first.
const folded = list => {
  const rows = [], apart = kind && around == null && !cid;
  for (const r of list) {
    const same = p => p && p.text == r.text && p.word == r.word && p.folder == r.folder && p.t - r.t < MIN;
    let p = rows.at(-1);
    if (apart) for (let i = rows.length - 1; i >= 0 && rows[i].t - r.t < MIN; i--) if (same(rows[i])) { p = rows[i]; break }
    if (same(p)) p.ids.push(r.id); else rows.push({ ...r, ids: [r.id] });
  }
  return rows;
};

const recordRow = r => {
  const d = el('details'), s = el('summary'), m = put(el('span', 'm'), r.text);
  if (r.ids.length > 1) m.append(el('span', 'x', '×' + r.ids.length));
  // Where a search matched a field that the row does not show, show that field.
  if (query() && !matches(r.text, r.word, r.part)) {
    const f = [['message', r.raw], ['folder', r.folder], ...Object.entries(r.x)].find(e => matches(shown(e[1])));
    if (f) m.append(put(el('span', 'x', f[0] + ': '), shown(f[1])));
  }
  s.append(el('time', '', kind ? hm(r.t) : hms(r.t)), put(el('span', 'k ' + r.tone), r.word), put(el('span', 'd'), r.part), m);
  d.append(s);
  d.ontoggle = () => { if (d.open && d.children.length == 1) d.append(...recordFields(r)) };
  r.row = d;
  return d;
};
const recordFields = r => {
  const l = el('dl'), act = el('div', 'act');
  const rows = [['time', full(r.t)]];
  if (r.raw.toLowerCase() != r.text.toLowerCase()) rows.push(['message', r.raw]);
  if (r.folder) rows.push(['folder', r.folder]);
  for (const [k, v] of [...rows, ...Object.entries(r.x)]) l.append(el('dt', '', k == 'comp' ? 'component' : k), put(el('dd'), shown(v)));
  act.append(
    button('Records within 5 minutes', () => { whole(); around = r.t; draw(); reveal(r.id) }),
    button('Show on the timeline', () => { hold(r.t); to('timeline') }));
  if (r.x.cid) act.append(button('Records of the same request', () => { whole(); cid = r.x.cid; draw(); reveal(r.id) }));
  if (r.kind == 'event') act.append(link('About this event', DOCS + 'events/#' + r.x.code));
  if (opOf(r.x) == 'nestbox.warden' && r.x.to) act.append(link('Release notes', releaseOf(r.x.to)));
  return [l, act];
};
// Opens the row a list was made from, and brings it into view.
let rows = [];
const reveal = id => {
  const r = rows.find(r => r.ids.includes(id));
  if (r && !r.row) { most = rows.length; draw(); return reveal(id) }
  if (!r) return;
  r.row.open = true;
  r.row.firstChild.focus({ preventScroll: true });
  r.row.scrollIntoView({ block: 'center' });
};

// The parts the chart over the list is made of: how long each is, and every how many of them a tick is written.
const bins = () => {
  const [size, tick] = (innerWidth <= 720 ? { 1: [2 * HOUR, 3], 7: [12 * HOUR, 4], 30: [2 * DAY, 5], 90: [6 * DAY, 5] }
    : { 1: [HOUR, 4], 7: [6 * HOUR, 4], 30: [DAY, 5], 90: [3 * DAY, 5] })[days];
  const last = Math.floor((NOW + OFFSET) / size) * size - OFFSET, n = Math.ceil(days * DAY / size) + (size < DAY ? 1 : 0);
  return { size, tick, first: last - (n - 1) * size, n };
};

const drawRecords = () => {
  const set = picked(), special = around != null || cid != null, b = bins();
  const list = set.filter(r => part == null || r.t >= part && r.t < part + b.size).sort((a, c) => c.t - a.t || c.id - a.id);
  segments($('#kinds'), KINDS, special ? null : kind, k => { kind = k; around = cid = null; most = PAGE; draw() });
  $('#cp').hidden = $('#rl').hidden = !!kind || special;

  const counts = Array(b.n).fill(0);
  for (const r of set) counts[Math.max(0, Math.floor((r.t - b.first) / b.size))]++;
  const high = Math.max(...counts, 1), name = t => b.size < DAY ? span(t, t + b.size) : b.size == DAY ? date(t) : `${date(t)} to ${date(t + b.size - 1)}`;
  fill($('#h'), ...counts.map((n, i) => {
    const t = b.first + i * b.size, e = button('', () => { const same = part == t; whole(); part = same ? null : t; draw() }, ''), bar = el('i');
    bar.style.height = n ? Math.max(5, n / high * 100) + '%' : 0;
    e.title = e.ariaLabel = `${name(t)}, ${plural(n, 'record')}`;
    e.ariaPressed = part == t;
    e.disabled = !n && part != t;
    e.append(bar);
    return e;
  }));
  const ticks = [];
  for (let i = 0; i < b.n; i += b.tick) {
    const s = el('span', '', days == 1 ? hm(b.first + i * b.size) : shortDate(b.first + i * b.size));
    s.style.left = i / b.n * 100 + '%';
    ticks.push(s);
  }
  $('.hx').replaceChildren(...ticks);
  $('#h').hidden = $('.hx').hidden = !set.length;

  const what = around != null ? `within 5 minutes of ${near(around)}` : cid ? 'of the same request' : part != null ? `from ${name(part)}` : inWords();
  const kinds = ['logs', 'events', 'changes'].filter(q => FAILED[q]), lost = unread(FAILED, 'The ' + listed(kinds), ...kinds);
  $('#sum').replaceChildren(el('span', '', `${plural(list.length, 'record')} ${what}${lost && '. ' + lost}`),
    ...(special || part != null ? [button('Show all', () => { whole(); draw() })] : []));
  rows = folded(list);
  found.records = set.length;
  return () => {
    const out = [];
    let day = null;
    for (const r of rows.slice(0, most)) {
      if (date(r.t) != day && (day || date(r.t) != date(NOW))) out.push(el('div', 'dh', date(r.t)));
      day = date(r.t);
      out.push(recordRow(r));
    }
    $('#list').replaceChildren(...(out.length ? out
      : [empty(around != null ? 'Nothing was recorded within 5 minutes of this moment.' : query() ? 'No records match.' : `None ${inWords()}.`, 'records')]));
    $('#more').replaceChildren(...(rows.length > most ? [button(`Show ${Math.min(PAGE, rows.length - most)} more of ${rows.length - most}`, () => { most += PAGE; draw() })] : []));
  };
};

/* ---- Inbox ---- */

const WAITS = new Set(['unread', 'unclaimed', 'failed']);
// Why nobody has a message, and what comes next with one that waits, in Nestbox's words.
const NOBODY = {
  needs_session: 'no session is named for it. Ask for it in the session that should take it.',
  session_gone: 'its session is archived or has ended. Ask for it in another session.',
  put_off: 'you chose Later. Ask for it in its session.',
  open_failed: 'no new session could be opened. Ask for it in any session.',
  broken_off: 'its turn ended early; part of it may be done. Ask in its session, or in another if it is archived or has ended.',
  maybe_received: 'it was sent, but its session did not report it. Ask there.',
  waiting: 'it has waited for long.',
};
const NEXT = {
  next_turn: 'It comes in when you next speak in its session',
  automatic: 'It comes in as soon as its session can take it',
  scheduled: 'It comes in',
  ask: 'You are asked about it once its session is idle',
  new_session: 'A new session opens for it',
  expires: 'It does not come in before it expires',
  retry: 'It is handed over again',
  queued: 'It is handed to its extension',
  other_account: 'It comes in once the account of its session is in use',
  needs_restart: 'It comes in once its folder has restarted: the folder runs under another account',
  your_answer: 'Its session waits for an answer from you. Then it comes in',
  when_open: 'It comes in once its session is open',
  kept_out: "Claude Code's setting crossSessionInbound keeps it out of its folder",
  manual: 'It comes in only when you ask for it',
};
const HAS = { read: 'Read by', answered: 'Answered by', unread: 'For', unclaimed: 'Its session is' };
const sentence = text => text.replace(/[.\s]*$/, '.');
// What became of a message, a line for each thing there is to say.
const became = m => [
  m.unclaimed && `Unclaimed: ${NOBODY[m.unclaimed.reason] || sentence(m.unclaimed.reason.replaceAll('_', ' '))}`,
  m.session && HAS[m.state] && `${HAS[m.state]} ${m.session}.`,
  m.next && sentence(`${NEXT[m.next] || label(m.next.replaceAll('_', ' '))}${m.next_at ? ' at ' + near(m.next_at) : ''}`),
  m.state == 'failed' ? sentence('It could not be delivered' + (m.why ? ': ' + m.why : '')) : m.why && sentence(m.why),
  m.remote && sentence(`Its extension says: ${m.remote.state}${m.remote.note ? ', ' + m.remote.note : ''}`),
  ...(m.looked || []).map(x => `${x.by} looked at it, ${near(x.t)}.`),
].filter(Boolean);
let shelf = 'open';
const messageRow = m => {
  const d = el('details', 'msg'), s = el('summary'), b = el('div', 'bd'), steps = el('div', 'st'), first = put(el('p'), m.text);
  s.append(put(el('span', WAITS.has(m.state) ? 'k note' : 'k'), label(m.state)), titled(el('div', 'who'), m.title, m.from == m.title ? '' : m.from),
    put(el('span', 'm'), m.name ? `${m.name}: ${m.text}` : m.text), el('time', '', near(m.t)));
  b.append(put(el('small', 'ad'), 'To ' + m.to), ...(m.name ? [box('p', '', put(el('b'), m.name))] : []), first, steps);
  d.ontoggle = async () => {
    if (!d.open || d.asked) return;
    d.asked = true;
    let got;
    try { got = await get('api/message?id=' + encodeURIComponent(m.id)) } catch (e) {
      d.asked = false;
      return steps.replaceChildren(el('span', '', `All of it could not be read: ${e.message}`));
    }
    first.replaceWith(...(got.text || m.text).split('\n').filter(Boolean).map(t => put(el('p'), t)));
    steps.replaceChildren(...became(got).map(x => el('span', '', x)));
    for (const r of got.replies || []) steps.before(box('div', 'rp', el('small', 'ad', `Reply by ${r.by}, ${near(r.t)}`), el('p', '', r.text)));
  };
  d.append(s, b);
  return d;
};
const drawInbox = () => {
  const list = D.inbox.filter(m => (shelf == 'all' || WAITS.has(m.state)) && matches(m.state, m.title, m.from, m.to, m.name, m.text));
  segments($('#ik'), [['open', 'Open'], ['all', 'All']], shelf, k => { shelf = k; draw() });
  found.inbox = list.length;
  const none = query() ? 'No messages match.' : unread(D.failed, 'The inbox', 'inbox') || (shelf == 'open' && D.inbox.length ? 'No open messages.' : 'The inbox is empty. Messages between sessions show here.');
  return () => $('#il').replaceChildren(...(list.length ? list.map(messageRow) : [empty(none, 'inbox')]));
};

/* ---- Sessions ---- */

const active = s => s.blocks.length ? span(s.blocks[0][0], s.blocks.at(-1)[1]) : '';
const COLUMNS = [
  ['Session', '', s => s.title.toLowerCase()],
  ['Active', 'wide', s => s.blocks[0]?.[0] || 0],
  ['Model calls', 'n wide', s => s.calls],
  ['Largest context', 'n', s => s.context],
  ['Share', 'sw', s => s.share],
];
let sort = 4, up = false;
const opened = new Set(); // sessions whose parts are shown
const sessionRow = (s, most, all) => {
  const r = el('tr'), share = el('td', 'sw n'), g = el('div', 'sb'), track = el('div'), bar = el('i');
  bar.style.width = s.share / (most || 1) * 100 + '%';
  track.append(bar);
  g.append(track, el('b', '', s.calls ? percent(s.share) : '–'));
  share.append(g);
  const name = titled(el('td', s.parts ? '' : 'part'), s.title, s.address ?? near(s.blocks[0][0]));
  if (all && s.parts?.length) {
    const b = button(`${s.parts.length} parts`, () => { opened[opened.has(s.address) ? 'delete' : 'add'](s.address); draw() });
    b.ariaExpanded = opened.has(s.address);
    name.append(b);
  }
  r.append(name);
  if (all) r.append(el('td', 'wide', active(s)), el('td', 'n wide', s.calls));
  r.append(el('td', 'n', s.context ? Math.round(s.context / 1000) + 'k' : '–'), share);
  return r;
};
const drawSessions = () => {
  const value = COLUMNS[sort][2], most = Math.max(...SESSIONS.map(s => s.share), 0);
  const list = SESSIONS.filter(s => matches(s.title, s.address, s.path, ...s.parts.map(p => p.title))).sort((a, b) => (value(a) < value(b) ? -1 : value(a) > value(b) ? 1 : 0) * (up ? 1 : -1));
  fill($('#th'), ...COLUMNS.map(([name, cls], i) => {
    const h = el('th', cls);
    if (i == sort) h.ariaSort = up ? 'ascending' : 'descending';
    h.append(button(name, () => { up = i == sort ? !up : i < 1; sort = i; draw() }, ''));
    return h;
  }));
  fill($('#tb'), ...list.flatMap(s => [s, ...(opened.has(s.address) ? s.parts : [])]).map(s => sessionRow(s, most, true)));
  $('#ts').hidden = !list.length;
  found.sessions = list.length;
  const lost = [unread(FAILED, 'The names Nestbox has for them', 'sessions'),
    MIXED && 'The account in use is not known, so the sessions of every account are counted.',
    OTHERS && `${plural(OTHERS, 'session')} of another account ${OTHERS == 1 ? 'is' : 'are'} left out until that account is in use again.`].filter(Boolean).join(' ');
  return () => $('#tn').replaceChildren(...(lost ? [el('p', 'sub', lost)] : []), ...(list.length ? [] : [empty(query() ? 'No sessions match.' : `None ${inWords()}.`, 'sessions')]));
};

/* ---- Folders ---- */

const STATE = { down: 'Offline', needs_action: 'Needs you', online: 'Online', starting: 'Starting' };
const LEVEL = { user: 'your Claude Code settings', shared: "the folder's settings", local: "the folder's local settings", managed: 'managed settings', service: 'Nestbox', folder: "the folder's settings in Nestbox", entry: "the entry's settings in Nestbox" };
const folderFacts = f => {
  const v = f.live, day = f.day, set = f.settings, from = k => set[k]?.[1] && LEVEL[set[k][1]] ? `, from ${LEVEL[set[k][1]]}` : '';
  const unplanned = day && (day.unplanned_restarts ? `${day.unplanned_restarts} unplanned` : 'none unplanned');
  return [[
    v.reason && ['Reason', v.reason.replaceAll('_', ' ')],
    ['Claude Code', (v.claude_version || 'not known') + (v.pending_version ? `, ${v.pending_version} once it is idle` : '')],
    day && ['Restarts today', day.restarts ? `${day.restarts}, ${unplanned}` : 'none'],
    day && ['Not online today', day.offline_seconds ? `${about(day.offline_seconds * 1000)} in all, restarts included` : 'never'],
    v.last_restart && ['Last restart', near(Date.parse(v.last_restart.at))],
    v.logs_mb != null && ['Logs', v.logs_mb + ' MB'],
    f.expires !== undefined && ['Expires', f.expires ? `${moment(Date.parse(f.expires.at))}, then ${f.expires.action}` : 'never'],
  ], [
    set['permissions.defaultMode'] && ['Permission mode', set['permissions.defaultMode'][0] + from('permissions.defaultMode')],
    set['sandbox.enabled'] && ['Sandbox', set['sandbox.enabled'][0] + from('sandbox.enabled')],
    set.model && ['Model', (set.model[0] || 'default') + from('model')],
    set.error && ['Settings', `could not be read: ${set.error}`],
    f.messaging && ['Messages', f.messaging == 'host' ? 'to every folder on this computer' : label(f.messaging)],
    set['permissions.deny'] && ['Denied', set['permissions.deny'][0] + from('permissions.deny')],
  ]].map(l => l.filter(Boolean));
};
const closed = new Set();
const drawFolders = () => {
  const list = D.folders.map(f => {
    const state = f.enabled === false ? 'Disabled' : STATE[f.live.state] || label(f.live.state || 'unknown').replaceAll('_', ' ');
    return { ...f, state, memory: f.live.memory_mb != null ? f.live.memory_mb + ' MB memory' : '', facts: folderFacts(f) };
  }).filter(f => matches(f.name, f.path, f.state, f.memory, ...f.facts.flat(2)));
  const lost = unread(D.failed, 'Whether they are online', 'status');
  $('#fs').hidden = !!query();
  found.folders = list.length;
  return () => $('#fo').replaceChildren(...(lost && list.length ? [el('p', 'sub', lost)] : []), ...(list.length ? list.map(f => {
    const d = el('details', 'fo'), tw = el('div', 'tw');
    d.open = !closed.has(f.name);
    d.ontoggle = () => { if (d.open) closed.delete(f.name); else closed.add(f.name) };
    for (const facts of f.facts) {
      const l = el('dl');
      for (const [k, v] of facts) l.append(put(el('dt'), k), put(el('dd'), v));
      tw.append(l);
    }
    d.append(box('summary', '', box('span', '', put(el('b'), f.name), put(el('small', 'ad'), f.path)),
      put(el('span', f.state == 'Online' ? 'up' : f.state == 'Offline' || f.state == 'Needs you' ? 'dn' : ''), f.state), put(el('span'), f.memory)), tw);
    return d;
  }) : [empty(query() ? 'No folders match.' : unread(D.failed, 'The folders', 'folders') || 'The folders could not be read.', 'folders')]));
};

/* ---- Settings ---- */

const DAILY = ['update.nestbox', 'update.claude', 'update.restart', 'update.trial', 'claude.remote_control', 'online.restart_after',
  'backup.destination', 'usage.interval', 'usage.retention', 'sessions.history_retention', 'folders.history_retention', 'limits.log_retention'];
const settingRow = s => {
  const note = s.at && NOW - s.at < 7 * DAY ? 'set ' + near(s.at) : s.set ? 'not the default' : '', b = put(el('b'), s.value);
  if (note) b.append(el('small', 'ad', note));
  return box('div', s.set ? 'sr ch' : 'sr', box('div', '', put(el('code'), s.key), put(el('small', 'ad'), s.about)), b);
};
const drawSettings = () => {
  const list = D.settings.filter(s => matches(s.key, s.value, s.about));
  found.settings = list.length;
  $('#ss').hidden = !!query();
  if (query()) return () => $('#se').replaceChildren(...(list.length ? list.map(settingRow) : [empty('No settings match.', 'settings')]));
  const set = list.filter(s => s.set), first = [...set, ...DAILY.map(k => list.find(s => s.key == k && !s.set)).filter(Boolean)];
  const rest = list.filter(s => !first.includes(s)), more = el('details');
  const named = set.length == 1 && set[0].key == 'host_name', lost = unread(D.failed, 'What each one does', 'keys');
  if (!list.length) return () => { $('#ss').textContent = unread(D.failed, 'The settings', 'settings') || 'The settings could not be read.'; $('#se').replaceChildren() };
  $('#ss').replaceChildren(`${!set.length ? 'Everything is at its default.' : named ? 'Everything but the name is at its default.'
    : `${plural(set.length, 'setting')} ${set.length == 1 ? 'is' : 'are'} changed from the default, listed first.`}\u2002`, lost && lost + '\u2002', link('Settings reference', DOCS + 'settings/'));
  more.append(el('summary', '', `The other ${rest.length} settings`), ...rest.map(settingRow));
  return () => $('#se').replaceChildren(...first.map(settingRow), ...(rest.length ? [more] : []));
};

/* ---- Extensions ---- */

// The answers of the queries that need nothing typed, asked when the tab is first shown after a reading.
let ANSWERS = {};
const asks = () => (D.extensions.list || []).flatMap(e => e.commands.filter(c => c.runs).map(c => [e.name, c.name]));
const askQueries = () => {
  for (const [name, command] of asks()) {
    const key = name + ' ' + command, mine = ANSWERS;
    if (mine[key]) continue;
    mine[key] = { waiting: true };
    get(`api/extension?name=${encodeURIComponent(name)}&command=${encodeURIComponent(command)}`)
      .catch(e => ({ error: e.message, at: Date.now(), took: 0 }))
      .then(a => { if (mine == ANSWERS) { mine[key] = a; drawExtensions()() } });
  }
};
const size = n => {
  if (n < 1024) return n + ' B';
  for (const unit of ['KB', 'MB', 'GB', 'TB']) {
    n /= 1024;
    if (n < 1024 || unit == 'TB') return (n < 10 ? n.toFixed(1) : Math.round(n)) + ' ' + unit;
  }
};
const cell = (v, as) => v == null ? '-' : as == 'bytes' && typeof v == 'number' ? size(v) : as == 'seconds' && typeof v == 'number' ? (v < 60 ? +v.toFixed(1) + ' s' : long(v * 1000))
  : as == 'time' && !isNaN(Date.parse(v)) ? near(Date.parse(v)) : typeof v == 'object' ? JSON.stringify(v) : String(v);
const heading = c => c.head && c.head != c.field.toUpperCase() ? c.head : label(c.field.replaceAll('_', ' '));
const answerOf = (e, c) => {
  const a = ANSWERS[e.name + ' ' + c.name], p = box('p', '', put(el('b'), `${e.name} ${c.name}`));
  if (!c.runs) {
    const typed = c.usage.includes('<') ? 'needs something typed' : 'not run here';
    p.append(box('small', '', `${typed}. In a terminal: `, el('code', '', c.usage)));
    return box('div', 'qr', p);
  }
  if (!a || a.waiting) return box('div', 'qr', p, el('p', 'sub small', 'Asking…'));
  const when = `${a.error ? 'failed' : 'read'} ${near(a.at)}, ${a.took < 100 ? 'under 0.1' : a.took < 10000 ? (a.took / 1000).toFixed(1) : Math.round(a.took / 1000)} s`;
  p.append(el('small', '', when));
  if (a.error) return e.reason && a.error.includes(e.reason) ? '' : box('div', 'qr', p, el('pre', 'why', a.error)); // it may stand above already
  if (a.text != null) return box('div', 'qr', p, el('pre', '', a.text || '(nothing)'));
  if (!a.rows.length) return box('div', 'qr', p, el('p', 'sub small', 'No rows.'));
  const cols = c.columns.length ? c.columns : Object.keys(a.rows[0]).map(field => ({ field, as: 'text' }));
  const t = box('table', '', box('thead', '', box('tr', '', ...cols.map(k => el('th', '', heading(k))))),
    box('tbody', '', ...a.rows.map(r => box('tr', '', ...cols.map(k => {
      const n = ['number', 'bytes', 'seconds'].includes(k.as);
      return put(el('td', n ? 'n' : ''), cell(r[k.field], k.as));
    })))));
  return box('div', 'qr', p, t);
};
const sourceOf = e => box('dd', '', put(el('code'), e.source), el('small', 'ad', e.in_place ? 'a folder of yours: changes there take effect at once'
  : `fetched; nestbox extensions update ${e.name} takes a newer version`));
const settingsOf = e => box('dd', '', ...e.settings.flatMap((s, i) => [...(i ? [el('br')] : []), put(el('code'), s.key), ' = ',
  s.secret ? box('span', '', s.set ? 'set ' : 'not set ', el('small', 'dim', '(a secret, never shown)')) : put(el('code'), s.value == null ? 'not set' : String(s.value))]));
// What an extension does beside its commands: its background service, what it says of itself, its page, messages and the report.
const SERVICE = { exited: 'ended by itself', backoff: 'ended by itself and waits for its next start', held: 'waits to be allowed', off: 'turned off' };
const doesOf = e => [
  e.service && ['Background service', (SERVICE[e.service.state] || e.service.state || 'not known') + (e.service.reason ? ` (${e.service.reason.replaceAll('_', ' ')})` : '')],
  e.health && ['It says', [e.health.message || e.health.state, e.health.at && near(e.health.at)].filter(Boolean).join(', ')],
  e.page && /^https?:/.test(e.page) && ['Its page', link(e.page, e.page, '')],
  e.sends && ['Messages', `sends ${e.sends}`],
  e.report && ['Report of this computer', e.report.on === false ? 'turned off' : (e.report.last_at ? `given ${near(e.report.last_at)}` : 'not given yet') + (e.report.reason ? `; ${e.report.reason}` : '')],
].filter(Boolean);
const shut = new Set();
const drawExtensions = () => {
  const x = D.extensions, all = x.list || [];
  const list = all.filter(e => matches(e.name, e.description, e.reason, e.source, ...e.settings.map(s => s.key),
    ...e.commands.flatMap(c => [c.usage, c.brief, c.kind])));
  found.extensions = list.length;
  return () => {
    const xs = $('#xs'), xl = $('#xl');
    xs.hidden = !!query();
    if (x.state == 'error') { xs.textContent = ''; return xl.replaceChildren(el('p', 'none', `The extensions could not be read: ${x.message}`)) }
    if (!all.length) {
      xs.textContent = '';
      return xl.replaceChildren(box('p', 'none', box('span', '', 'No extensions are installed. An extension adds commands of its own to Nestbox, as ',
        el('code', '', 'nestbox <name> <command>'), '; install one with ', el('code', '', 'nestbox extensions add <folder or address>'), '.'), link('Extensions reference', DOCS + 'commands/#extensions')));
    }
    const bad = all.filter(e => e.state != 'ok').length;
    xs.replaceChildren(`${plural(all.length, 'extension')}${bad ? `; ${bad == all.length && bad == 1 ? 'it has a problem' : `${bad} ${bad == 1 ? 'has a problem' : 'have problems'}`}` : ''}.`
      + (asks().length ? ' The queries that need nothing typed run when this tab is opened.' : '') + ' ', link('Extensions reference', DOCS + 'commands/#extensions'));
    if (!list.length) return xl.replaceChildren(empty('No extensions match.', 'extensions'));
    xl.replaceChildren(...list.map(e => {
      const d = el('details', 'ex'), ok = e.state == 'ok', facts = el('dl'), inner = box('div', 'in', facts);
      d.open = !shut.has(e.name);
      d.ontoggle = () => { if (d.open) shut.delete(e.name); else shut.add(e.name) };
      if (!ok) facts.append(el('dt', '', 'What is wrong'), put(el('dd', 'why'), e.reason || 'not known'));
      facts.append(el('dt', '', 'Source'), sourceOf(e));
      if (e.settings.length) facts.append(el('dt', '', 'Settings'), settingsOf(e));
      for (const [name, v] of doesOf(e)) facts.append(el('dt', '', name), box('dd', '', v));
      if (!ok) facts.append(el('dt', '', e.in_place ? 'Check it' : 'Newer version, if any'), box('dd', '', el('code', '', `nestbox extensions ${e.in_place ? `check ${e.source}` : `update ${e.name}`}`)));
      if (e.commands.length) {
        inner.append(el('h3', '', 'Commands'), box('table', '', box('thead', '', box('tr', '', ...['Command', 'Kind', 'What it does', 'Who may run it'].map(h => el('th', '', h)))),
          box('tbody', '', ...e.commands.map(c => box('tr', '', box('td', '', put(el('code'), c.usage)), put(el('td', 'dim'), c.kind), put(el('td'), c.brief),
            el('td', c.kind == 'action' && !c.who.startsWith('not run') ? '' : 'dim', c.who))))));
        inner.append(...e.commands.filter(c => c.kind == 'query' && !c.disabled && (ok || c.runs)).map(c => answerOf(e, c)).filter(Boolean));
      }
      d.append(box('summary', '', box('span', '', put(el('b'), e.name), put(el('small', 'ad'), e.description || (ok ? '' : 'it cannot be used now'))),
        el('span', e.version ? '' : 'dim', e.version || '—'), el('span', ok ? 'up' : 'dn', ok ? 'OK' : 'Problem')), inner);
      return d;
    }));
  };
};

// Draws the searched tabs. Each counts first, so that an empty one can name those that have matches.
const draw = () => {
  for (const e of document.querySelectorAll('.rg')) segments(e, RANGES, days, setDays);
  for (const finish of [drawSessions(), drawInbox(), drawRecords(), drawFolders(), drawSettings(), drawExtensions()]) finish();
  for (const a of document.querySelectorAll('nav a')) {
    const v = a.hash.slice(1);
    a.replaceChildren(label(v), ...(query() && v in found ? [' ', el('span', 'ct', found[v])] : []));
  }
};

/* ---- Header ---- */

const drawHeader = () => {
  const u = D.update, fact = (name, v, url) => {
    const e = url ? link(name + ' ', url, '') : el('span', '', name + ' ');
    e.append(el('strong', '', v));
    return e;
  };
  // One state in a few words: the folders that need the user come before those that are offline; one is named, several are counted.
  const on = D.folders.filter(f => f.enabled !== false), off = on.filter(f => OFF.has(f.live.state)), need = off.filter(f => f.live.state == 'needs_action');
  const who = need.length ? need : off, word = v => STATE[v] || label(v), invalid = D.login.state == 'invalid';
  const state = !D.summary ? (D.answers ? 'State not known' : 'No answer') : invalid ? 'Login invalid' : !who.length || who.length == on.length ? word(D.summary)
    : who.length > 1 ? `${who.length} folders ${need.length ? 'need you' : 'offline'}` : `${who[0].name} ${word(who[0].live.state).toLowerCase()}`;
  const cls = !D.summary || invalid || off.length || OFF.has(D.summary) ? 'tag bad' : D.summary == 'online' ? 'tag live' : 'tag';
  document.title = D.host + ' · Nestbox dashboard';
  $('#host').textContent = D.host;
  $('#st').replaceChildren(off.length ? link(state, '#folders', cls) : el('span', cls, state));
  $('#nw').replaceChildren(...(u.nestbox ? [fact('Nestbox', u.nestbox.version || 'not known', releaseOf(u.nestbox.version))] : []),
    ...(u.claude_code ? [fact('Claude Code', u.claude_code.version || 'not known', CHANGELOG)] : []),
    fact('Dashboard', D.version, 'https://kitsprout.github.io/nestbox-dashboard/'),
    ...(D.login.until ? [fact('Login valid to', date(D.login.until))] : []));
  $('#up').textContent = `Updated ${moment(NOW)}.` + (D.errors.length ? ` Not everything could be read: ${D.errors.join('; ')}` : '');
};

/* ---- Overview ---- */

// A notice stays hidden in this browser until it is another one: each id names what would make it so.
const hiddenNotices = () => { try { return JSON.parse(localStorage.hidden || '{}') } catch { return {} } };
const notices = () => {
  const n = D.need, out = [];
  for (const c of n.changes) out.push({ id: c.id, title: 'A change waits for your answer', text: `${c.what.replace(' -> ', ' → ')}. Asked by ${c.by}${c.until ? `; it expires at ${near(c.until)}` : ''}.`, code: `nestbox changes show ${c.id}` });
  // The same event of several folders is one notice, which hides them all; a folder that joins later shows again.
  const hidden = hiddenNotices(), same = {};
  for (const e of n.events) if (!hidden[e.id]) (same[[e.code, e.what, e.todo].join('\n')] ||= []).push(e);
  for (const all of Object.values(same)) {
    const [e] = all, who = listed(all.map(x => x.folder).filter(Boolean).sort());
    out.push({ ids: all.map(x => x.id), title: (who && who + ': ') + e.what.replace(/\.$/, ''), text: e.todo, link: ['About this event', DOCS + 'events/#' + e.code] });
  }
  const it = (k, one, more) => k == 1 ? one : more;
  if (n.unclaimed) out.push({ id: 'unclaimed ' + n.unclaimed, title: `${plural(n.unclaimed, 'message')} ${it(n.unclaimed, 'is', 'are')} unclaimed`, text: `No session has ${it(n.unclaimed, 'it. It', 'them. Each')} says why when it is opened in the inbox.`, link: ['Open the inbox', '#inbox'] });
  if (n.undelivered) out.push({ id: 'failed ' + n.undelivered, title: `${plural(n.undelivered, 'message')} could not be delivered`, text: `${it(n.undelivered, 'It stays', 'They stay')} in the inbox until you mark ${it(n.undelivered, 'it', 'them')} read.`, link: ['Open the inbox', '#inbox'] });
  if (D.login.until && D.login.until - NOW < 7 * DAY && !n.events.some(e => e.code.startsWith('login')))
    out.push({ id: 'login ' + date(D.login.until), title: `The login may end on ${date(D.login.until)}`, text: 'Renew it before then, or the folders go offline.', code: 'nestbox login renew' });
  const b = n.backup;
  if (b.destination === null) out.push({ id: 'backup off', title: 'Backups are off', text: "A backup keeps only the sessions of the listed folders and Claude Code's memory files.", code: 'nestbox settings set backup.destination <folder>' });
  // One that cannot use its folder is an event too, which says it; the notice is for when the events do not.
  else if (b.last && (b.last.result == 'failed' || b.last.result == 'unusable' && !D.marks.some(m => m[5].code == 'backup_destination_unusable' && m[5].state != 'closed'))) out.push({ id: 'backup ' + b.last.at, title: 'The last backup did not go well', text: `${near(Date.parse(b.last.at))}: ${b.last.what || b.last.result}`, code: 'nestbox backup' });
  return out.filter(x => !hidden[x.id]);
};
// Where nestbox does not answer the lead says so, and nothing else on the Overview.
const answered = () => D.answers || D.forecast;
const lostNeed = () => answered() ? unread(D.failed, 'Some of it', 'status', 'events', 'changes', 'login', 'backup') : '';
const drawNeed = () => $('#need').replaceChildren(...(lostNeed() ? [box('div', 'nd', box('div', '', el('h2', '', 'Not all that may need you is shown'), para(lostNeed())))] : []),
  ...notices().map(x => box('div', 'nd',
  box('div', '', el('h2', '', x.title), para(x.text), x.code ? el('code', '', x.code) : link(...x.link)),
  button('Hide', () => {
    try { localStorage.hidden = JSON.stringify({ ...hiddenNotices(), ...Object.fromEntries((x.ids || [x.id]).map(id => [id, NOW])) }) } catch { /* not kept, then */ }
    drawNeed();
    $('#lead').focus();
  }))));

const drawLead = () => {
  const f = D.forecast, h = el('h2'), say = (...n) => box('p', '', ...n), small = t => { const p = el('p', 'sub small', t); p.style.marginTop = '8px'; return p };
  h.id = 'lead';
  h.tabIndex = -1;
  $('#c').style.display = f && !['stale', 'new'].includes(f.state) ? '' : 'none';
  if (!f) {
    if (!D.summary) {
      h.textContent = D.answers ? "Nestbox's answer could not be read" : 'Nestbox does not answer';
      $('#ld').replaceChildren(h, say(`${label(D.failed.status || 'it is not running')}. Below is what can be read without it.`));
      return;
    }
    if (D.failed.usage) {
      h.textContent = 'The usage could not be read';
      $('#ld').replaceChildren(h, say(unread(D.failed, 'It', 'usage')));
      return;
    }
    h.textContent = 'No usage readings yet';
    $('#ld').replaceChildren(h, say('Nestbox reads the limits of the account every 10 minutes while ', el('code', '', 'usage.record'), ' is on.'));
    return;
  }
  if (f.state == 'new') {
    h.textContent = `The weekly limit is at ${f.used}%`;
    $('#ld').replaceChildren(h, say(`Read ${near(f.last)}. Its next reset is not known yet.`));
    return;
  }
  const more = [], reset = nb(moment(f.reset)), allowed = `${Math.floor(f.daily)}%`;
  const day = f.day == null ? '' : `The last ${f.day_span > 23.5 * HOUR ? '24 hours' : about(f.day_span)} took ${Math.round(f.day)}%. `;
  if (f.state == 'stale') {
    h.textContent = 'No reading since the weekly limit was reset';
    more.push(say(`The last one, ${f.used}%, is from ${moment(f.last)}.`));
  } else if (f.state == 'full') {
    h.append('The weekly limit is used up until ', nb(date(f.reset)));
    more.push(say('It is reset on ', reset, `, in about ${about(f.reset - NOW)}.`));
  } else if (f.state == 'early') {
    h.textContent = `The weekly limit is at ${f.used}%`;
    more.push(say('It is too early to tell whether it lasts until the reset on ', reset, '.'));
  } else if (f.state == 'short') {
    h.append('At this pace the weekly limit runs out on ', nb(date(f.full)));
    more.push(say(day, `At most ${allowed} a day lasts until the reset on `, reset, '.'));
  } else {
    h.textContent = 'At this pace the weekly limit lasts until its reset';
    more.push(say(day, `About ${Math.round(f.left)}% would be left on `, reset, '.'));
  }
  if (f.span && f.state != 'early') more.push(small(`The pace is from the last ${about(f.span)} with readings.`));
  if (NOW - f.last > 2 * HOUR && f.state != 'stale') more.push(small(`The last reading is from ${near(f.last)}.`));
  $('#ld').replaceChildren(h, ...more);
};

const drawForecast = () => {
  const svg = $('#c'), W = svg.clientWidth, H = svg.clientHeight, f = D?.forecast;
  if (!W || !f || ['stale', 'new'].includes(f.state)) return;
  const mine = D.usage.filter(u => u[2] != null && u[0] >= f.start), first = Math.max(f.start, midnight(mine[0][0])), end = f.reset;
  const x = t => (t - first) / (end - first) * W, y = v => H - 24 - v / 100 * (H - 48);
  const line = (x1, y1, x2, y2, more) => `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" ${more}/>`;
  const text = (tx, ty, words, more = '') => `<text x="${tx}" y="${ty}" ${more}>${words}</text>`;
  const path = mine.map(u => x(u[0]).toFixed(1) + ' ' + y(u[2]).toFixed(1)).join('L'), last = x(f.last), at = y(f.used);
  const gone = f.state == 'short' ? x(f.full) : f.state == 'full' ? last : null;
  let out = gone == null ? '' : `<rect x="${gone}" y="${y(100)}" width="${W - gone}" height="${y(0) - y(100)}" fill="var(--tint)"/>`;
  out += line(0, y(100), W, y(100), 'stroke="var(--ink)"') + line(0, y(0), W, y(0), 'stroke="var(--hair)"');
  for (let t = midnight(first), free = -1; t < end; t += DAY) if (x(t) >= 0 && x(t) > free && x(t) < W - 34) { out += text(x(t), H - 5, shortDate(t)); free = x(t) + 48 }
  out += `<path d="M${x(mine[0][0])} ${y(0)}L${path}L${last} ${y(0)}Z" fill="var(--mark)" opacity=".18"/><path d="M${path}" fill="none" stroke="var(--mark)" stroke-width="3"/>`;
  const ahead = 'stroke="var(--mark)" stroke-width="2.5" stroke-dasharray="2 6" stroke-linecap="round"';
  if (f.state == 'short') out += line(last, at, gone, y(100), ahead);
  if (f.state == 'lasts') out += line(last, at, W, y(100 - f.left), ahead);
  const right = last < W * .7;
  out += text(last + (right ? 8 : -8), right ? at + 18 : Math.max(y(100) + 16, at - 10), f.used + '% now', `class="s" text-anchor="${right ? 'start' : 'end'}"`);
  out += text(0, y(100) - 8, '100%') + text(W, y(100) - 8, 'Reset', 'class="s" text-anchor="end"');
  if (f.state == 'short') {
    const tx = Math.min(W - 96, Math.max(96, gone));
    out += text(tx, y(100) - 8, `Full at ${hm(f.full)}`, 'class="s" text-anchor="middle"');
  }
  if (gone != null && W - gone > 150) out += text((gone + W) / 2, y(50) + 4, 'No weekly limit left', 'class="s" text-anchor="middle"');
  if (f.state == 'lasts' && W - last > 120) out += text(W, Math.min(y(0) - 6, y(100 - f.left) + 20), `${Math.round(100 - f.left)}%`, 'class="s" text-anchor="end"');
  svg.innerHTML = out;
  svg.ariaLabel = `Weekly limit: ${mine[0][2]}% on ${moment(mine[0][0])}, ${f.used}% on ${moment(f.last)}, ${f.state == 'short' ? `full on ${moment(f.full)} at this pace, ` : ''}reset ${moment(end)}`;
};

const drawFive = () => {
  const last = D.usage.at(-1), reset = D.resets.five, o = $('#o1');
  o.hidden = !last || last[1] == null && !D.full.length;
  if (o.hidden) return;
  const over = reset && reset <= NOW, p = over ? 0 : last[1], ga = box('div', 'ga', el('i')), dy = el('div', 'day'), from = NOW - DAY;
  ga.firstChild.style.width = p + '%';
  const left = t => Math.min(100, Math.max(0, (t - from) / DAY * 100)) + '%';
  for (const [a, b] of D.full) {
    const i = el('i'), n = el('b', '', `${Math.round(((b || NOW) - a) / MIN)} min`), mid = ((b || NOW) + Math.max(a, from)) / 2;
    i.style.left = left(a);
    i.style.width = Math.max(.4, ((b || NOW) - Math.max(a, from)) / DAY * 100) + '%';
    n.style.left = `clamp(24px, ${left(mid)}, calc(100% - 24px))`;
    dy.append(i, n);
  }
  for (let t = midnight(from); t < NOW; t += 6 * HOUR) if (t > from + HOUR && t < NOW - HOUR) { const s = el('span', '', hm(t)); s.style.left = left(t); s.style.transform = 'translateX(-50%)'; dy.append(s) }
  dy.ariaHidden = 'true';
  const n = D.full.length, times = listed(D.full.map(([a, b]) => b ? spanDay(a, b) : `since ${nearDay(a)}`));
  const late = NOW - last[0] > 30 * MIN; // what was since the last reading is not known
  o.replaceChildren(el('h2', '', over ? 'The 5-hour limit has been reset' : `The 5-hour limit is at ${p}%`),
    el('p', 'sub', over ? `At ${near(reset)}. No reading since then.` : (reset ? `It resets at ${hm(reset)}, in about ${about(reset - NOW)}.` : '') + (late ? ` Last read ${near(last[0])}.` : '')), ga,
    para(n ? `It was full ${n == 1 ? 'once' : n == 2 ? 'twice' : n + ' times'} in the last 24 hours, ${times}.` : late ? 'It was not full in the readings of the last 24 hours.' : 'It was not full in the last 24 hours.'),
    ...(n ? [dy] : []));
};

const drawUsed = () => {
  const list = ranges[1].sessions.filter(s => s.calls), o = $('#o2');
  if (!list.length) return o.replaceChildren(el('h2', '', 'No session used anything in the last 24 hours'), el('p', 'sub', `Read from Claude Code's transcripts on this computer.${ranges[1].others ? ` ${plural(ranges[1].others, 'session')} of another account ${ranges[1].others == 1 ? 'is' : 'are'} left out.` : ''}`));
  const again = list.reduce((n, s) => n + s.again, 0), beyond = list.reduce((n, s) => n + s.beyond, 0), top = list.slice(0, 4);
  const body = el('tbody'), all = link(list.length > 4 ? `All ${list.length} sessions` : 'Sessions', '#sessions');
  body.append(...top.map(s => sessionRow(s, top[0].share)));
  all.onclick = () => setDays(1);
  o.replaceChildren(el('h2', '', again >= .25 ? `${percent(again)} of the last day's usage went on re-reading context` : list.length == 1 ? 'One session used it all in the last 24 hours' : `${plural(list.length, 'session')} in the last 24 hours`),
    el('p', 'sub', `An estimate from Claude Code's transcripts.${beyond >= .03 ? ` Using /clear at about 200k tokens would have saved up to ${percent(beyond)}.` : ''}`),
    box('table', '', box('thead', '', box('tr', '', el('th', '', 'Session'), el('th', 'n', 'Largest context'), el('th', 'sw', 'Share'))), body), all);
};

// How the updates of a program stand, in Nestbox's words.
const STAGE = {
  fetch: 'getting its files', check: 'checking this computer', warden: 'starting its background process', services: 'restarting the services', backup: 'copying the stored data',
  convert: 'changing the stored data', keeper: 'restarting Nestbox on it', start: 'starting it', canary: 'trying it in one folder first', rollout: 'restarting the others',
};
const REASON = {
  extension: 'an extension does not run on it', missing_assets: 'a file of the release is missing', unsigned: 'it is not signed with a known key', bad_signature: 'its signature is wrong',
  hash_mismatch: 'a file is not the one that was signed', unreadable: 'it is not the version it says, or does not say one', release_info: 'its release.json cannot be read',
  no_such_version: 'it is older than updates can go to', below_minimum: "below the minimum version in Claude Code's settings", limited: 'its status cannot be read',
  no_hook_signal: "its sessions do not run Nestbox's plugin", capability: 'it lacks something that the services need', left_by_install: 'an older version was installed instead',
  no_space: 'the disk is full', platform_updates: 'the platform installs the updates', no_release_key: 'this build has no release key',
};
const JOB = { login_renewal: 'the login renewal', usage_read: 'the usage reading', switch: 'the update on trial' };
const NOT_TAKEN = { refused: 'was refused', bad: 'did not run here', held: 'is held back' };
const switching = w => (w.stage == 'rollback' ? 'the earlier version is being put back' : `switching to ${w.to}${w.stage ? ': ' + (STAGE[w.stage] || w.stage.replaceAll('_', ' ')) : ''}`) + (w.unsettled ? `, ${w.unsettled}`
  : w.waiting_for == 'idle' ? `, waiting for idle folders${w.folders?.length ? ': ' + w.folders.join(', ') : ''}`
  : w.waiting_for ? `, waiting for ${JOB[w.waiting_for] || 'the ' + w.waiting_for.replaceAll('_', ' ')} to end` : w.ends_at ? `, done about ${hm(Date.parse(w.ends_at))}` : '');
const programs = () => {
  const { nestbox: n, claude_code: c, before, every } = D.update, out = [];
  const row = (name, p, url, word) => {
    const v = p.version || 'not known', u = D.updates.findLast(u => u[1] == name), was = u && u[2] == v && (u[3] || name == 'Claude Code' && before), newer = p.available || (p.outcome in NOT_TAKEN ? v : 'a new version');
    const why = p.detail || REASON[p.reason] || (['refused', 'held'].includes(p.outcome) && p.reason ? p.reason.replaceAll('_', ' ') : ''), off = p.mode == 'off';
    const busy = p.switch ? switching(p.switch) : '', failed = p.outcome == 'check_failed';
    const waits = p.outcome == 'waiting' && (p.detail && p.reason != 'extension' ? `${newer} needs ${p.detail}` : why ? `${newer} waits: ${why}` : `${newer} needs nestbox update`);
    const bad = failed ? `the last check failed${why ? ': ' + why : ''}${p.check_failed_since ? `; none has succeeded since ${near(Date.parse(p.check_failed_since))}` : ''}`
      : p.outcome in NOT_TAKEN ? `${newer} ${NOT_TAKEN[p.outcome]}${why ? ': ' + why : ''}` : '';
    const calm = p.outcome == 'new_version' ? `${newer} is available` : off ? 'updates are off' : p.outcome == 'not_checked' && why ? why
      : was ? `${was} until ${near(u[0])}` : u && u[2] == v ? `since ${near(u[0])}` : '';
    out.push({ name, v, url, word, newer, outcome: p.outcome, busy, back: p.switch?.stage == 'rollback', waits, bad, failed, off, at: Date.parse(p.last_check_at) || 0, note: busy || waits || bad || calm });
  };
  if (n) row('Nestbox', n, releaseOf(n.version), 'Release notes');
  if (c) row('Claude Code', c, CHANGELOG, 'Changelog');
  return { list: out, every };
};
const drawUpdates = () => {
  const { list: p, every } = programs(), o = $('#o4'), names = l => listed(l.map(x => x.name)), busy = p.filter(x => x.busy), taken = busy.filter(x => !x.back);
  const odd = p.find(x => x.waits) || p.find(x => x.bad), off = p.filter(x => x.off), found = p.find(x => x.outcome == 'new_version');
  o.hidden = !p.length && !(D.failed.version && answered());
  if (o.hidden) return;
  if (!p.length) return o.replaceChildren(el('h2', '', 'The versions could not be read'), para(unread(D.failed, 'They', 'version'), 'sub'));
  const h = taken.length ? `${names(taken)}: a new version is being taken` : busy.length ? `${names(busy)}: the earlier version is being put back`
    : odd ? odd.waits ? `${odd.name} ${odd.newer} waits for you` : odd.failed ? `The last update check of ${odd.name} failed` : `${odd.name} ${odd.newer} ${NOT_TAKEN[odd.outcome]}`
    : found ? `${found.name} ${found.newer} is available` : off.length ? `Updates of ${names(off)} are off` : p.length == 2 && p.every(x => x.outcome == 'up_to_date') ? 'Both programs are up to date' : 'Versions';
  const at = Math.max(...p.map(x => x.at)), next = at + every, body = el('tbody');
  for (const x of p) body.append(box('tr', '', titled(el('td'), x.name, x.note), box('td', 'n v', el('b', '', x.v)), box('td', 'n nb', link(x.word, x.url, ''))));
  o.replaceChildren(el('h2', '', h), para(at ? `Checked ${near(at)}.` + (every && next > NOW && !p.every(x => x.off) ? ` The next check is about ${moment(next)}.` : '') : 'Not checked yet.', 'sub'), box('table', '', body));
};

const drawOutages = () => {
  const list = D.outages, o = $('#o3'), now = list.filter(x => !x.until), total = list.reduce((n, x) => n + (x.until || NOW) - x.from, 0);
  const unplanned = D.folders.reduce((n, f) => n + (f.day?.unplanned_restarts || 0), 0);
  const line = x => `${x.folder}, ${x.until ? spanDay(x.from, x.until) : `since ${nearDay(x.from)}`}${x.reason ? ` (${x.reason.replaceAll('_', ' ')})` : ''}${x.after ? `, just after ${long(x.after)} with no records` : ''}.`;
  const times = list.length == 1 ? 'once' : list.length == 2 ? 'twice' : list.length + ' times';
  o.hidden = !D.folders.length;
  if (!D.watched && !list.length) {
    return o.replaceChildren(el('h2', '', `When folders were offline is not ${D.failed.states ? 'known' : 'recorded'}`),
      el('p', 'sub', D.failed.states ? unread(D.failed, 'It', 'states') : 'Nestbox records it while folders.history is on.'));
  }
  o.replaceChildren(el('h2', '', now.length ? `${listed([...new Set(now.map(x => x.folder))])} ${now.length == 1 ? 'is' : 'are'} offline` : list.length ? `Offline ${times}, for ${long(total)}${list.length > 1 ? ' in all' : ''}` : 'No folder went offline in the last 24 hours'),
    ...list.slice(-3).map(x => para(line(x), 'sub')),
    ...(unplanned ? [el('p', 'sub', `${plural(unplanned, 'unplanned restart')} today.`)] : !list.length && !D.failed.days ? [el('p', 'sub', 'No unplanned restarts today.')] : []),
    button('Show on the timeline', async () => { await setDays(1); if (list.length) hold((list.at(-1).from + (list.at(-1).until || NOW)) / 2); to('timeline') }));
};
const drawOverview = () => {
  for (const f of [drawNeed, drawLead, drawFive, drawUsed, drawUpdates, drawOutages, drawForecast]) f();
};

/* ---- Timeline ---- */

const OFF = new Set(['down', 'missing', 'needs_action']);
const MOST = 12; // sessions with a row of their own
let at = 0, held = false, tracks = [], EVENTS = [];

const from = () => NOW - days * DAY;
const pc = t => (t - from()) / (days * DAY) * 100;
const bar = (cls, a, b, least = 2) => {
  const start = Math.max(a, from()), e = el('i', cls);
  if (b < from()) return '';
  e.style.left = pc(start) + '%';
  e.style.width = `max(${least}px, ${pc(b) - pc(start)}%)`;
  return e;
};
const usageAt = (t, k) => {
  let best = null;
  for (const u of D.usage) if (!best || Math.abs(u[0] - t) < Math.abs(best[0] - t)) best = u;
  return best && Math.abs(best[0] - t) < 20 * MIN && best[k] != null ? [best[k] + '%', best[k] >= 100 ? 'bad' : ''] : ['no record', 'mut'];
};
const area = k => {
  let d = '', last = null;
  const px = u => (pc(u[0]) * 10).toFixed(2), e = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  for (const u of D.usage) {
    if (u[0] < from() || u[k] == null) continue;
    if (!last || u[0] - last[0] > 25 * MIN) d += `${last ? `L${px(last)} 100Z` : ''}M${px(u)} 100`;
    else if (u[k] < last[k] - 3) d += `L${px(u)} ${100 - last[k]}`;
    d += `L${px(u)} ${100 - u[k]}`;
    last = u;
  }
  e.setAttribute('viewBox', '0 0 1000 100');
  e.setAttribute('preserveAspectRatio', 'none');
  e.ariaHidden = 'true';
  e.innerHTML = last ? `<path d="${d}L${px(last)} 100Z" fill="var(--mark)"/>` : '';
  return e;
};
const eventsAt = w => EVENTS.filter(e => Math.abs(e[0] - at) < w * 1.5);

const folderTrack = (f, i) => {
  const mine = D.states[f.name] || [], again = D.restarts[f.name] || [], marks = [];
  for (const [state, a, b] of mine) if (b >= from()) marks.push(state == 'unobserved' ? bar('no', a, b) : OFF.has(state) ? '' : state == 'disabled' || state == 'removed' ? '' : bar('on', a, b, 1));
  for (const t of again) if (t >= from()) marks.push(bar('re', t, t));
  for (const [state, a, b] of mine) if (OFF.has(state)) marks.push(bar('off', a, b, 4));
  return [i ? '' : 'g', f.name, '', marks, (t, w) => {
    if (mine.some(s => OFF.has(s[0]) && t >= s[1] - w && t <= s[2] + w)) return ['offline', 'bad'];
    if (again.some(r => Math.abs(r - t) < w)) return ['restart', ''];
    const s = mine.find(s => t >= s[1] && t <= s[2]);
    return !s || s[0] == 'unobserved' || s[0] == 'removed' ? ['no record', 'mut'] : [s[0], s[0] == 'disabled' ? 'mut' : ''];
  }];
};

const drawTimeline = () => {
  if ($('#v-timeline').hidden || !D) return;
  const tl = $('#tl'), narrow = tl.clientWidth < 640, ax = box('div', 'tr');
  const step = { 1: narrow ? 6 * HOUR : 3 * HOUR, 7: narrow ? 2 * DAY : DAY, 30: narrow ? 7 * DAY : 3 * DAY, 90: narrow ? 21 * DAY : 14 * DAY }[days];
  for (let t = days == 1 ? Math.floor((NOW + OFFSET) / step) * step - OFFSET : midnight(NOW); t >= from(); t -= step) {
    const p = pc(t), s = el('span', '', days == 1 ? hm(t) : shortDate(t));
    s.style.left = p + '%';
    if (p > 3 && p < 97) ax.append(s);
  }
  const now = el('span');
  now.id = 'now';
  ax.append(now);
  EVENTS = [...D.updates.map(u => [u[0], u[3] ? `${u[1]} ${u[3]} → ${u[2]}` : `${u[1]} ${u[2]}`]), ...D.marks.map(m => [m[0], (m[1] == 'event' && m[3] ? m[3] + ': ' : '') + m[4].replace(' -> ', ' → ')])]
    .filter(e => e[0] >= from()).sort((a, b) => a[0] - b[0]);
  // Each track: class, label, address, marks, and its reading at a moment, where w is five pixels of time.
  const used = SESSIONS.filter(s => s.blocks.length), worked = used.slice(0, MOST).sort((a, b) => a.blocks[0][0] - b.blocks[0][0]);
  tracks = [
    ...(D.usage.some(u => u[1] != null) ? [['tall', '5-hour limit', '', [area(1)], t => usageAt(t, 1)]] : []),
    ...(D.usage.some(u => u[2] != null) ? [['tall', 'Weekly limit', '', [area(2)], t => usageAt(t, 2)]] : []),
    ...D.folders.map(folderTrack),
    ...worked.map((s, i) => [i ? 'two' : 'two g', s.title, s.address, s.blocks.map(b => bar('tk', b[0], b[1], 3)),
      (t, w) => [s.blocks.some(b => b[0] - w / 2 <= t && t <= b[1] + w / 2) ? 'active' : '', '']]),
    ['g', 'Updates, events, changes', '', EVENTS.map(e => { const i = el('i', 'ev'); i.style.left = pc(e[0]) + '%'; return i }),
      (t, w) => [eventsAt(w).length ? 'see below' : '', '']],
  ];
  const x = el('div');
  x.id = 'x';
  tl.replaceChildren(box('div', 'r ax', el('div', 'la'), ax, el('div', 'rd')),
    ...tracks.map(([cls, name, address, marks]) => box('div', 'r ' + cls, box('div', 'la', name, address && el('small', 'ad', address)), box('div', 'tr', ...marks), el('div', 'rd'))), x);
  tl.more = used.length - worked.length;
  readMoment();
};

// Moves the line to the moment and writes every track's reading at the right.
const readMoment = () => {
  const tl = $('#tl'), track = tl.querySelector('.tr').getBoundingClientRect(), w = days * DAY / track.width * 5;
  at = Math.max(from(), Math.min(NOW, at));
  const when = near(at), now = $('#now');
  $('#x').style.left = track.left - tl.getBoundingClientRect().left + pc(at) / 100 * track.width + 'px';
  now.textContent = when;
  now.style.left = `clamp(${now.offsetWidth / 2}px, ${pc(at)}%, calc(100% - ${now.offsetWidth / 2}px))`;
  const pill = now.getBoundingClientRect();
  for (const s of now.parentElement.querySelectorAll('span:not(#now)')) {
    const b = s.getBoundingClientRect();
    s.style.visibility = b.right > pill.left - 4 && b.left < pill.right + 4 ? 'hidden' : '';
  }
  const said = [when];
  tl.querySelectorAll('.r:not(.ax) .rd').forEach((e, i) => {
    const [value, cls] = tracks[i][4](at, w);
    e.textContent = value;
    e.className = 'rd ' + cls;
    if (value && value != 'see below') said.push(`${tracks[i][1]} ${value}`);
  });
  const here = eventsAt(w).map(e => `${near(e[0])} ${e[1]}`);
  tl.ariaValueMin = from();
  tl.ariaValueMax = NOW;
  tl.ariaValueNow = Math.round(at);
  tl.ariaValueText = [...said, ...here].join('; ');
  $('#rec').textContent = `Records around ${when}`;
  $('#un').hidden = !held;
  const begun = Math.min(...Object.values(D.states).map(s => s[0]?.[1] ?? Infinity), D.usage[0]?.[0] ?? Infinity);
  const lost = unread(D.failed, 'Some of this', 'usage', 'states', 'folders', 'sessions', 'logs', 'events', 'changes');
  $('#hint').textContent = (lost && lost + ' ') + (here.length ? here.slice(0, 8).join('; ') + (here.length > 8 ? `; and ${here.length - 8} more` : '')
    : held ? `Held at ${when}. Press another moment to move there.`
    : tl.more ? `The ${MOST} sessions that used the most; the Sessions tab has ${tl.more} more.`
    : days > 1 && begun > from() + DAY && begun < Infinity ? `Nestbox's records begin on ${date(begun)}, so earlier days are empty.`
    : matchMedia('(hover: hover)').matches ? 'Point at a moment to read it; press to hold it.' : 'Press a moment to read it.');
};
const hold = t => { at = t; held = true };
const release = () => { held = false; at = NOW; readMoment() };
$('#rec').onclick = () => { whole(); around = at; draw(); to('records') };
$('#un').onclick = () => { release(); $('#tl').focus({ preventScroll: true }) };
{
  const tl = $('#tl');
  const momentAt = e => {
    const r = tl.querySelector('.tr').getBoundingClientRect();
    return e.clientX < r.left - 4 || e.clientX > r.right + 4 ? null : from() + (e.clientX - r.left) / r.width * days * DAY;
  };
  tl.onpointermove = e => {
    const t = momentAt(e);
    if (t != null && !held && e.pointerType == 'mouse') { at = t; readMoment() }
  };
  tl.onpointerleave = () => { if (!held) release() };
  tl.onclick = e => {
    const t = momentAt(e);
    if (t != null) { at = t; held = true; readMoment() }
  };
  tl.onkeydown = e => {
    if (e.key == 'Escape') return release();
    const step = days * DAY / 144;
    const t = { ArrowLeft: at - step, ArrowDown: at - step, ArrowRight: at + step, ArrowUp: at + step, PageDown: at - 6 * step, PageUp: at + 6 * step, Home: from(), End: NOW }[e.key];
    if (t == null) return;
    e.preventDefault();
    held = true;
    at = t;
    readMoment();
  };
}

/* ---- Tabs and search box ---- */

const VIEWS = [...document.querySelectorAll('nav a')].map(a => a.hash.slice(1));
const current = () => VIEWS.includes(location.hash.slice(1)) ? location.hash.slice(1) : 'overview';
const show = () => {
  const v = current();
  for (const a of document.querySelectorAll('nav a')) a.ariaCurrent = a.hash == '#' + v ? 'page' : null;
  if (!D) return;
  for (const n of VIEWS) $('#v-' + n).hidden = n != v;
  if (v == 'extensions') askQueries();
  drawForecast();
  drawTimeline();
};
const to = v => { location.hash = v; show(); scrollTo(0, 0) };
addEventListener('hashchange', show);

// A search starts from everything, not from Highlights or the open messages; clearing it goes back.
// From Overview or Timeline it opens the first tab with matches, and follows them until a tab is chosen by hand.
let before = null, follows = false;
$('#q').oninput = () => {
  if (!D) return;
  if (query() && !before) {
    before = { kind, shelf };
    if (kind == 'key') kind = '';
    shelf = 'all';
  } else if (!query() && before) {
    ({ kind, shelf } = before);
    before = null;
  }
  around = cid = null;
  most = PAGE;
  draw();
  const v = current(), first = Object.keys(found).find(v => found[v]);
  if (!query()) follows = false;
  else if (v == 'overview' || v == 'timeline') {
    to(first || 'records');
    follows = true;
  } else if (follows && !found[v] && first) {
    history.replaceState(null, '', '#' + first);
    show();
  }
};
$('nav').onclick = () => { follows = false };
for (const id of ['#cp', '#rt']) $(id).oninput = () => { most = PAGE; draw() };

let width = innerWidth;
addEventListener('resize', () => {
  if (innerWidth == width || !D) return;
  const crossed = innerWidth <= 720 != width <= 720;
  width = innerWidth;
  if (crossed) { part = null; draw() }
  show();
});

/* ---- Reading the data ---- */

const get = async url => {
  let a;
  try { a = await fetch(url) } catch { throw Error('The program of this page does not answer. nestbox dashboard open shows it again.') }
  const v = await a.json().catch(() => ({ error: `It answered ${a.status}.` }));
  if (v.error) throw Error(v.error);
  return v;
};
let reading = false;
const load = async () => {
  if (reading) return;
  reading = true;
  try {
    const d = await get('api/data'), was = days;
    if (D && d.version != D.version) return location.reload(); // the program was updated, and this script is the older one's
    const r = was == 1 ? d.range : await get('api/range?days=' + was);
    D = d;
    NOW = d.now;
    OFFSET = d.offset;
    for (const k in ranges) delete ranges[k];
    ANSWERS = {};
    ranges[1] = d.range;
    ranges[was] = r;
    if (!held) at = NOW;
    $('#wait').hidden = true;
    use(r);
    drawHeader();
    draw();
    show();
    drawOverview();
  } catch (e) {
    if (D) $('#st').replaceChildren(el('span', 'tag bad', 'No answer'));
    if (D) $('#up').textContent = `Updated ${moment(NOW)}. It could not be read again: ${e.message}`;
    else $('#wait').textContent = e.message;
  }
  reading = false;
};
// Coming back to a page left open reads it again.
document.addEventListener('visibilitychange', () => { if (!document.hidden && Date.now() - NOW > 5 * MIN) load() });
show();
load();
document.fonts.ready.then(show);
