'use strict';
const $ = id => document.getElementById(id);

// ---------- Bieu tuong (net ve chung, khong dung emoji) ----------
const PATHS = {
  power: '<path d="M12 3v9"/><path d="M6.3 7.3a8 8 0 1 0 11.4 0"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  close: '<path d="M6 6l12 12M18 6 6 18"/>',
  check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
  alert: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/>',
  left: '<path d="m14.5 6-6 6 6 6"/>',
  right: '<path d="m9.5 6 6 6-6 6"/>',
  up: '<path d="m6 14.5 6-6 6 6"/>',
  down: '<path d="m6 9.5 6 6 6-6"/>',
  more: '<path d="M5 12h.01M12 12h.01M19 12h.01" stroke-width="3"/>',
  send: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/>',
  sound: '<path d="M11 5 6 9H3v6h3l5 4z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/>',
  clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5l3.5 2"/>',
  settings: '<path d="M4 7h9M19 7h1M4 17h1M11 17h9"/><circle cx="16" cy="7" r="2.75"/><circle cx="8" cy="17" r="2.75"/>',
  remote: '<rect x="7" y="2.5" width="10" height="19" rx="3"/><circle cx="12" cy="7" r="1.6"/><path d="M10.5 12h3M10.5 15h3M10.5 18h3"/>',
  cool: '<path d="M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9M9.5 4.5 12 7l2.5-2.5M9.5 19.5 12 17l2.5 2.5"/>',
  dry: '<path d="M12 3.5s6 6.2 6 10.2a6 6 0 0 1-12 0c0-4 6-10.2 6-10.2z"/>',
  fan: '<circle cx="12" cy="12" r="1.8"/><path d="M12 10.2C11 7 12 3.5 15 3.5s3.5 4-1.3 7.7M13.6 12.9c3.2-.7 6.6.9 5.7 3.7s-5 2.2-6.7-3.2M10.4 12.9c-2.2 2.5-6 2.8-6.9 0s2.8-4.9 7-1.8"/>',
  heat: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/>',
  auto: '<path d="M19.5 9A8 8 0 0 0 5 7.500M4.5 15A8 8 0 0 0 19 16.5"/><path d="M19.8 4.500V9h-4.500M4.2 19.500V15h4.5"/>',
  tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 20.500h8"/>',
  light: '<path d="M9 17.500h6M10 20.500h4M8.5 14.500a6 6 0 1 1 7 0c-.6.5-.9 1.2-.9 3h-5.200c0-1.8-.3-2.5-.9-3z"/>',
  audio: '<rect x="6" y="3" width="12" height="18" rx="2.5"/><circle cx="12" cy="14.5" r="3.2"/><path d="M12 7v.01"/>',
  box: '<rect x="3" y="9" width="18" height="8" rx="2"/><path d="M7 13h.01M11 13h6"/>',
  ac: '<rect x="3" y="5" width="18" height="8" rx="2"/><path d="M6.5 10h11M8 16.500c0 1.5-1 1.5-1 3M12 16.500v3M16 16.500c0 1.5 1 1.5 1 3"/>',
  projector: '<rect x="3" y="8" width="18" height="9" rx="2"/><circle cx="15.5" cy="12.5" r="2.6"/><path d="M6.5 12.500h3M6 17v2M18 17v2"/>',
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" aria-hidden="true">${PATHS[name] || PATHS.remote}</svg>`;
document.querySelectorAll('[data-icon]').forEach(e => { e.innerHTML = icon(e.dataset.icon); });
const devIcon = d => icon(/máy chiếu|projector/i.test(d.name) ? 'projector' : PATHS[d.kind] ? d.kind : 'remote');

// ---------- Tien ich ----------
const MODES = [['cool', 'Lạnh'], ['dry', 'Hút ẩm'], ['fan', 'Quạt'], ['heat', 'Sưởi'], ['auto', 'Tự động']];
const FANS = [['auto', 'Tự động'], ['low', 'Thấp'], ['normal', 'Vừa'], ['high', 'Cao']];
const MODE_VI = { cool: 'làm lạnh', heat: 'sưởi', dry: 'hút ẩm', fan: 'chỉ quạt', auto: 'tự động' };
const FAN_VI = { auto: 'tự động', low: 'thấp', normal: 'vừa', high: 'cao' };

const prefs = Object.assign({ tts: true, ms: false, voice: null }, JSON.parse(localStorage.getItem('prefs') || '{}'));
if (prefs.voice && /^\(|sẵn sàng/.test(prefs.voice)) prefs.voice = null;   // ban cu luu nham chu "(chưa sẵn sàng)" lam ten giong
const savePrefs = () => localStorage.setItem('prefs', JSON.stringify(prefs));

const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const buzz = () => { if (navigator.vibrate) navigator.vibrate(12); };

function toast(m, ms = 2200) {
  const t = $('toast');
  const open = [...document.querySelectorAll('dialog[open]')].pop();
  (open || document.body).appendChild(t);          // hop thoai modal che moi thu ben ngoai no
  t.textContent = m;
  t.classList.add('show');
  clearTimeout(t._h);
  t._h = setTimeout(() => t.classList.remove('show'), ms);
}

async function api(url, opt) {
  const r = await fetch(url, opt);
  let d = {};
  try { d = await r.json(); } catch (e) { /* khong phai JSON */ }
  if (!r.ok) throw new Error(d.detail || 'HTTP ' + r.status);
  return d;
}
const send = (method, url, body) =>
  api(url, { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
const post = (url, body) => send('POST', url, body);

function show(view) {
  $('app').dataset.view = view;
  if (view === 'talk') scrollEnd();
}

// ---------- Dieu hoa (bam la gui, khong can AI) ----------
// active: dieu hoa dang hien. 'main' = may gan voi ESP32, con lai la id dieu hoa da hoc. Chon o day thi tro ly cung
// hieu "tắt điều hòa" la may nay (luu tren server, may nao mo app cung thay).
let mainState = null, online = null, sys = {};
let active = 'main', pickGen = 0;
let R = { devices: [], kinds: {}, presets: {}, learn_s: 15 };
const dev = id => R.devices.find(d => d.id === id);
const activeDev = () => (active === 'main' ? null : dev(active));
function state() {
  if (active === 'main') return mainState;
  const d = activeDev();
  return d && d.ac ? d.ac.state : null;
}

$('modes').innerHTML = MODES.map(([k, v]) => `<button data-k="${k}">${icon(k)}<span>${v}</span></button>`).join('');
$('fans').innerHTML = FANS.map(([k, v]) => `<button data-k="${k}">${v}</button>`).join('');

function drawPick() {
  const acs = R.devices.filter(d => d.ac), el = $('acPick');
  el.hidden = !acs.length;
  el.innerHTML = [{ id: 'main', name: 'Máy lạnh' }, ...acs]
    .map(d => `<button data-pick="${d.id}" class="${d.id === active ? 'sel' : ''}" aria-pressed="${d.id === active}">${esc(d.name)}</button>`).join('');
}

function pick(id) {
  if (id === active) return;
  active = id;
  pickGen++;
  draw();
  drawTimers();
  post('/api/active_ac', { id })
    .then(d => toast(`Nói “điều hòa” là trợ lý hiểu ${sayDev(d)}`, 2600))
    .catch(e => toast(e.message, 3000));
}

const summary = s => (s.power ? `Đang bật, ${MODE_VI[s.mode]}` : 'Đang tắt');

function draw() {
  const s = state(), d = activeDev(), on = !!(s && s.power);
  drawPick();
  $('acName').textContent = d ? d.name : 'Máy lạnh';
  $('acMore').hidden = !d;
  $('ac').classList.toggle('on', on);
  $('ac').dataset.mode = s ? s.mode : '';
  $('pwr').innerHTML = `${icon('power')}${on ? 'Tắt máy' : 'Bật máy'}`;
  for (const b of $('ac').querySelectorAll('button, input')) if (!b.dataset.pick && b.id !== 'acMore') b.disabled = !s || online === false;
  if (!s) {
    $('acSub').textContent = online === false ? 'Chưa điều khiển được' : 'Đang tải...';
    return;
  }
  $('tv').textContent = s.temp + '°';
  $('acSub').textContent = summary(s) + (d ? ' (theo lệnh tui gửi)' : '');
  for (const b of $('modes').children) { b.classList.toggle('sel', b.dataset.k === s.mode); b.setAttribute('aria-pressed', b.dataset.k === s.mode); }
  for (const b of $('fans').children) { b.classList.toggle('sel', b.dataset.k === s.fan); b.setAttribute('aria-pressed', b.dataset.k === s.fan); }
  $('sw').checked = !!s.swing;
}

// May chinh: gop cac lan bam nhanh lien tiep thanh 1 lenh cuoi.
let busy = false, again = false, pendingAct = '', gen = 0;
function sendMain(act) {
  gen++;
  if (act) pendingAct = act;
  if (busy) { again = true; return; }
  pushMain();
}
async function pushMain() {
  const act = pendingAct, t0 = Date.now(), s = mainState;
  pendingAct = '';
  again = false;
  busy = true;
  try {
    const d = await post('/api/ac', { mode: s.mode, temp: s.temp, fan: s.fan, swing: s.swing, act: act || null });
    busy = false;
    if (again) return pushMain();
    if (d.state) { mainState = d.state; draw(); }
    toast(d.msg + (prefs.ms ? ` (${Date.now() - t0} ms)` : ''));
  } catch (e) {
    busy = false;
    toast(e.message);
    if (again) pushMain();
  }
}

// Dieu hoa khac: irtool tren PC tao lenh, ESP32 phat.
let otherBusy = false, otherNext = null;
async function pushOther(id, body) {
  if (otherBusy) {
    otherNext = { id, body: { ...(otherNext && otherNext.id === id ? otherNext.body : {}), ...body } };
    return;
  }
  otherBusy = true;
  try {
    const r = await post(`/api/remotes/${id}/ac`, body), d = dev(id);
    if (d && d.ac && !otherNext) { d.ac.state = r.state; if (active === id) draw(); }
    if (!r.sent) toast('Máy đang tắt nên tui chỉ lưu cài đặt', 1800);
    else if (prefs.ms) toast(`Đã gửi (${r.ms} ms)`, 1000);
  } catch (e) {
    toast(e.message, 3500);
    await loadRemotes();
  } finally {
    otherBusy = false;
    if (otherNext) { const n = otherNext; otherNext = null; pushOther(n.id, n.body); }
  }
}

function change(patch) {
  const s = state();
  if (!s) return;
  buzz();
  const power = 'power' in patch;
  if (active === 'main') {
    if (power) { sendMain(patch.power ? 'on' : 'off'); return; }
    Object.assign(s, patch);
    draw();
    sendMain('');
    return;
  }
  Object.assign(s, patch);
  draw();
  pushOther(active, { mode: s.mode, temp: s.temp, fan: s.fan, swing: s.swing, ...(power ? { power: s.power } : {}) });
}
const stepTemp = n => { const s = state(); if (s) change({ temp: Math.min(30, Math.max(16, s.temp + n)) }); };

$('acPick').onclick = e => { const b = e.target.closest('[data-pick]'); if (b) pick(b.dataset.pick); };
$('modes').onclick = e => { const b = e.target.closest('button'); if (b) change({ mode: b.dataset.k }); };
$('fans').onclick = e => { const b = e.target.closest('button'); if (b) change({ fan: b.dataset.k }); };
$('sw').onchange = () => change({ swing: $('sw').checked });
$('pwr').onclick = () => { const s = state(); if (s) change({ power: !s.power }); };
$('tMinus').onclick = () => stepTemp(-1);
$('tPlus').onclick = () => stepTemp(1);
$('acMore').onclick = () => openRemotes(active);

function setLink(ok, text) {
  $('link').classList.toggle('bad', !ok);
  $('link').textContent = text;
}

let polling = false;
async function poll() {
  if (busy || polling || document.hidden) return;
  const g = gen, tg = timerGen, pg = pickGen;
  polling = true;
  try {
    const d = await api('/api/status');
    sys = d;
    online = !!d.ac;
    if (tg === timerGen) setTimers(d.timers, d.timer_device);
    if (!d.ac) setLink(false, 'Mất kết nối ESP32');
    else if (d.llm !== 'ready') setLink(true, 'Trợ lý đang khởi động');
    else setLink(true, d.esp32 === 'Bluetooth' ? 'ESP32 nối qua Bluetooth' : 'ESP32 nối qua WiFi');
    if (d.room && d.room.ok) {
      $('t').textContent = d.room.t.toFixed(0) + '°';
      $('h').textContent = d.room.h.toFixed(0) + '%';
    }
    if (d.active && pg === pickGen && d.active.id !== active) {
      active = d.active.id;
      if (active !== 'main' && !activeDev()) await loadRemotes();
      drawTimers();
    }
    if (d.active && d.active.state && !otherBusy && !otherNext && pg === pickGen) {
      const x = activeDev();
      if (x && x.ac) x.ac.state = d.active.state;
    }
    if (d.ac && !busy && g === gen) mainState = d.ac;
  } catch (e) {
    online = false;
    setLink(false, 'Mất kết nối máy tính');
  } finally {
    polling = false;
    draw();
  }
}

// ---------- Hen gio (ESP32 tu giu gio; app chi dat / huy / dem nguoc) ----------
let timers = [], timerDevice = '', timerGen = 0, timerFor = 'main', timerAct = 'off', timerBusy = false;
const MINS = [[30, '30 phút'], [60, '1 tiếng'], [90, '1 tiếng rưỡi'], [120, '2 tiếng'], [180, '3 tiếng'], [240, '4 tiếng'], [360, '6 tiếng'], [480, '8 tiếng']];
const ACT_VI = { off: 'Tắt', on: 'Bật' };
const clock = t => new Date(t * 1000).toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit', hour12: false });
function timeLeft(t) {
  const m = Math.max(1, Math.ceil((t - Date.now() / 1000) / 60)), h = Math.floor(m / 60), r = m % 60;
  return [h ? h + ' tiếng' : '', r ? r + ' phút' : ''].filter(Boolean).join(' ');
}
function setTimers(list, device) {
  if (!list) return;
  timers = list.filter(t => t.at > Date.now() / 1000 - 2);
  timerDevice = device || '';
  drawTimers();
}
function drawTimers() {
  const mineNow = timers.filter(t => t.target === active);
  $('tmBtn').innerHTML = `${icon('clock')}<span>${mineNow.map(t => `${ACT_VI[t.action]} lúc ${clock(t.at)}`).join(', ') || 'Hẹn giờ'}</span>`;
  $('tmBtn').classList.toggle('set', !!mineNow.length);
  if (!$('tmr').open) return;
  const mine = timers.filter(t => t.target === timerFor);
  $('tmList').innerHTML = mine.map(t => `<div class="tmitem"><div><b>${ACT_VI[t.action]} lúc ${clock(t.at)}</b><div class="mut">Còn ${timeLeft(t.at)}</div></div><button class="btn sub" data-del="${t.id}">Hủy</button></div>`).join('');
  for (const b of $('tmAct').children) b.classList.toggle('sel', b.dataset.a === timerAct);
  $('tmLbl').textContent = ACT_VI[timerAct] + ' sau';
  $('tmHint').textContent = !mine.length || mine.every(t => t.on_device) ? 'Mạch ESP32 tự giữ giờ: tắt máy tính thì tới giờ nó vẫn chạy.'
    : timerDevice === 'old' ? 'Mạch chưa có bản tự giữ giờ nên tới lúc đó máy tính phải còn bật.'
      : 'Chưa gửi được xuống mạch ESP32. Nối lại được là tui gửi tiếp.';
}
function openTimer(id) {
  timerFor = id;
  timerAct = 'off';
  const d = id === 'main' ? null : dev(id);
  $('tmTitle').textContent = 'Hẹn giờ ' + (d ? sayDev(d) : 'máy lạnh');
  $('tmAt').value = '';
  $('tmr').showModal();
  drawTimers();
}
async function timerCall(fn, done) {
  if (timerBusy) return;
  timerBusy = true;
  timerGen++;
  try {
    const d = await fn();
    timerGen++;
    setTimers(d.timers, d.device);
    toast(d.pending ? 'Mất kết nối ESP32: nối lại mới hủy được trên mạch' : done, d.pending ? 4000 : 1800);
  } catch (e) {
    toast(e.message, 3500);
  } finally {
    timerBusy = false;
  }
}
function addTimer(when) {
  if ('at' in when && !when.at) { toast('Bạn chọn giờ đã nha'); return; }
  timerCall(() => post('/api/timers', { target: timerFor, action: timerAct, ...when }), 'Đã hẹn giờ ' + ACT_VI[timerAct].toLowerCase());
}
$('tmMins').innerHTML = MINS.map(([m, t]) => `<button data-m="${m}">${t}</button>`).join('');
$('tmMins').onclick = e => { const b = e.target.closest('button'); if (b) addTimer({ minutes: +b.dataset.m }); };
$('tmAct').onclick = e => { const b = e.target.closest('button'); if (b) { timerAct = b.dataset.a; drawTimers(); } };
$('tmList').onclick = e => {
  const b = e.target.closest('[data-del]');
  if (b) timerCall(() => api('/api/timers/' + b.dataset.del, { method: 'DELETE' }), 'Đã hủy hẹn giờ');
};
$('tmBtn').onclick = () => openTimer(active);
$('tmAdd').onclick = () => addTimer({ at: $('tmAt').value });
$('tmClose').onclick = () => $('tmr').close();

// ---------- Tro chuyen ----------
const chat = $('chat');
const HELLO = 'Chào bạn! Tui chỉnh điều hòa, hẹn giờ, xem nhiệt độ và độ ẩm trong phòng, bấm remote những thiết bị bạn đã dạy tui. Bạn bấm micro rồi nói, hoặc nhắn cho tui nha.';
let log = JSON.parse(localStorage.getItem('chatlog') || '[]');
function remember(role, text) {
  log = [...log, [role, text]].slice(-40);
  localStorage.setItem('chatlog', JSON.stringify(log));
}
function scrollEnd() { chat.scrollTop = chat.scrollHeight; }
const setLast = text => { $('lastText').textContent = text; };

function bubble(role, text, opts = {}) {
  const el = document.createElement('div');
  el.className = 'msg ' + role;
  el.innerHTML = '<div class="bubble"></div>';
  el.firstChild.textContent = text;
  if (role === 'bot' && !opts.quiet) {
    const m = document.createElement('div');
    m.className = 'meta';
    m.innerHTML = `<button class="say" aria-label="Đọc lại">${icon('sound')}</button><span>${esc(opts.ms || '')}</span>`;
    m.firstChild.onclick = () => { unlockAudio(); speak(text, el); };
    el.appendChild(m);
  }
  chat.appendChild(el);
  scrollEnd();
  return el;
}
function typing() {
  setLast('Đợi tui chút...');
  return bubble('bot typing', 'Đợi tui chút...');
}
function msText(t) {
  if (!prefs.ms || !t) return '';
  const names = { asr_ms: 'nghe', llm_ms: 'hiểu', tools_ms: 'làm', chat_ms: 'đáp', total_ms: 'tổng' };
  return Object.entries(t).filter(([k]) => names[k]).map(([k, v]) => `${names[k]} ${v}`).join(' · ') + ' ms';
}
function addBot(d) {
  const el = bubble('bot', d.reply, { ms: msText(d.timings) });
  remember('bot', d.reply);
  setLast(d.reply);
  if (d.state) { mainState = d.state; draw(); }
  speak(d.reply, el);
  const acts = d.actions || [];
  if (acts.some(a => a.result && a.result.other)) loadRemotes();
  if (acts.some(a => a.tool === 'timer')) { timerGen++; poll(); }
}
function addErr(m) { bubble('bot err', m); setLast(m); }
function renderLog() {
  chat.innerHTML = '';
  if (!log.length) bubble('bot', HELLO, { quiet: true });
  for (const [r, t] of log) bubble(r, t);
  const lastBot = log.filter(x => x[0] === 'bot').pop();
  setLast(lastBot ? lastBot[1] : 'Nói hoặc nhắn “tắt điều hòa”, “30 phút nữa tắt điều hòa”');
}
function drawSugg() {
  const out = ['Bật điều hòa', 'Tắt điều hòa', '30 phút nữa tắt điều hòa', 'Phòng bao nhiêu độ?'];
  for (const d of R.devices.filter(x => !x.ac).slice(0, 4)) {
    const keys = new Set(d.buttons.map(b => b.key));
    if (keys.has('power') || keys.has('off')) out.push('Tắt ' + sayDev(d));
    if (keys.has('vol_up')) out.push('Tăng âm lượng ' + sayDev(d));
  }
  $('sugg').innerHTML = out.map(s => `<button>${esc(s)}</button>`).join('');
}
async function ask(text) {
  unlockAudio();
  stopSpeak();
  bubble('me', text);
  remember('me', text);
  const wait = typing();
  try {
    const d = await post('/api/chat', { text });
    wait.remove();
    addBot(d);
  } catch (e) {
    wait.remove();
    addErr('Lỗi: ' + e.message);
  }
}
const q = $('q');
function drawComposer() { const has = !!q.value.trim(); $('send').hidden = !has; $('mic').hidden = has; }
function askInput() {
  const t = q.value.trim();
  if (!t) return;
  q.value = '';
  drawComposer();
  ask(t);
}
q.oninput = drawComposer;
q.onkeydown = e => { if (e.key === 'Enter' && !e.isComposing) { e.preventDefault(); askInput(); } };
$('send').onclick = askInput;
$('sugg').onclick = e => { const b = e.target.closest('button'); if (b) ask(b.textContent); };
$('last').onclick = () => show('talk');
$('toHome').onclick = () => show('home');

// ---------- Doc to (VieNeu-TTS, PCM 24 kHz phat dan) ----------
let actx = null, speakId = 0, srcs = [];
function unlockAudio() {
  try {
    if (!actx) actx = new (window.AudioContext || window.webkitAudioContext)();
    if (actx.state === 'suspended') actx.resume();
  } catch (e) { /* speak() bao loi */ }
}
function stopSpeak() {
  speakId++;
  for (const s of srcs) { try { s.stop(); } catch (e) { /* da dung */ } }
  srcs = [];
  document.querySelectorAll('.speaking').forEach(e => e.classList.remove('speaking'));
}
function clientLog(why) {
  try { navigator.sendBeacon('/api/clientlog', new Blob([JSON.stringify({ why, ua: navigator.userAgent })], { type: 'application/json' })); } catch (e) { /* bo qua */ }
}
async function speak(text, el, force) {
  if (!text || (!prefs.tts && !force)) return;
  if (!actx) unlockAudio();
  if (!actx) { clientLog('trinh duyet khong tao duoc AudioContext'); toast('Trình duyệt chặn phát âm thanh'); return; }
  if (actx.state !== 'running') {
    try { await actx.resume(); } catch (e) { /* ghi log ben duoi */ }
    if (actx.state !== 'running') clientLog('AudioContext ' + actx.state);
  }
  stopSpeak();
  const id = speakId, done = () => el && el.classList.remove('speaking');
  if (el) el.classList.add('speaking');
  try {
    const r = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, voice: prefs.voice }) });
    if (!r.ok) {
      let m = 'HTTP ' + r.status;
      try { m = (await r.json()).detail || m; } catch (e) { /* giu ma HTTP */ }
      throw new Error(m);
    }
    const rd = r.body.getReader();
    let at = actx.currentTime + 0.05, pend = new Uint8Array(0);
    const play = bytes => {
      const n = bytes.length >> 1;
      if (!n) return;
      const dv = new DataView(bytes.buffer, bytes.byteOffset, n * 2), f = new Float32Array(n);
      for (let i = 0; i < n; i++) f[i] = dv.getInt16(i * 2, true) / 32768;
      const b = actx.createBuffer(1, n, 24000), s = actx.createBufferSource();
      b.getChannelData(0).set(f);
      s.buffer = b;
      s.connect(actx.destination);
      at = Math.max(at, actx.currentTime + 0.03);
      s.start(at);
      at += b.duration;
      srcs.push(s);
      s.onended = () => { srcs = srcs.filter(x => x !== s); };
    };
    for (;;) {
      const { done: end, value } = await rd.read();
      if (id !== speakId) { rd.cancel(); return; }
      if (end) break;
      const m = new Uint8Array(pend.length + value.length);
      m.set(pend);
      m.set(value, pend.length);
      if (m.length >= 9600) { const ev = m.length & ~1; play(m.subarray(0, ev)); pend = m.slice(ev); } else pend = m;
    }
    play(pend.subarray(0, pend.length & ~1));
    setTimeout(() => { if (id === speakId) done(); }, Math.max(0, (at - actx.currentTime) * 1000));
  } catch (e) {
    done();
    clientLog('loi: ' + e.message);
    toast('Không đọc được: ' + e.message);
  }
}

// ---------- Micro: bam, noi, ngung noi la tu gui ----------
let cap = null;
async function micToggle() {
  if (cap) { micStop(true); return; }
  unlockAudio();
  stopSpeak();
  if (!window.isSecureContext || !navigator.mediaDevices) { toast('Micro cần mở app bằng địa chỉ https://...ts.net (Tailscale)', 4000); return; }
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch (e) { toast('Không mở được micro: ' + e.message, 4000); return; }
  const ctx = new (window.AudioContext || window.webkitAudioContext)(), proc = ctx.createScriptProcessor(2048, 1, 1);
  cap = { ctx, stream, proc, chunks: [], t0: Date.now(), noise: 0, nN: 0, speech: false, lastVoice: 0 };
  proc.onaudioprocess = e => {
    if (!cap) return;
    const x = e.inputBuffer.getChannelData(0), now = Date.now();
    cap.chunks.push(new Float32Array(x));
    let sum = 0;
    for (let i = 0; i < x.length; i++) sum += x[i] * x[i];
    const rms = Math.sqrt(sum / x.length);
    if (now - cap.t0 < 300) { cap.noise += rms; cap.nN++; return; }
    $('mic').style.setProperty('--lv', (1 + Math.min(0.5, rms * 6)).toFixed(2));
    if (rms > Math.max(0.012, (cap.noise / Math.max(1, cap.nN)) * 3)) { cap.speech = true; cap.lastVoice = now; }
    if (cap.speech && now - cap.lastVoice > 900) micStop(true);          // ngung noi ~0,9 s -> gui
    else if (!cap.speech && now - cap.t0 > 6000) micStop(false);         // 6 s khong nghe gi
    else if (now - cap.t0 > 12000) micStop(true);
  };
  ctx.createMediaStreamSource(stream).connect(proc);
  proc.connect(ctx.destination);
  $('mic').classList.add('rec');
  q.placeholder = 'Đang nghe, chạm micro để gửi';
}
function to16k(b, sr) {
  if (sr === 16000) return b;
  const r = sr / 16000, n = Math.floor(b.length / r), o = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const s = Math.floor(i * r), e = Math.min(b.length, Math.floor((i + 1) * r));
    let sum = 0;
    for (let k = s; k < e; k++) sum += b[k];
    o[i] = sum / Math.max(1, e - s);
  }
  return o;
}
function wav(f) {
  const v = new DataView(new ArrayBuffer(44 + f.length * 2));
  const str = (o, s) => { for (let i = 0; i < s.length; i++) v.setUint8(o + i, s.charCodeAt(i)); };
  str(0, 'RIFF'); v.setUint32(4, 36 + f.length * 2, true); str(8, 'WAVE'); str(12, 'fmt ');
  v.setUint32(16, 16, true); v.setUint16(20, 1, true); v.setUint16(22, 1, true); v.setUint32(24, 16000, true);
  v.setUint32(28, 32000, true); v.setUint16(32, 2, true); v.setUint16(34, 16, true); str(36, 'data'); v.setUint32(40, f.length * 2, true);
  for (let i = 0; i < f.length; i++) { const s = Math.max(-1, Math.min(1, f[i])); v.setInt16(44 + i * 2, s < 0 ? s * 32768 : s * 32767, true); }
  return new Blob([v], { type: 'audio/wav' });
}
async function micStop(sendIt) {
  const c = cap;
  if (!c) return;
  cap = null;
  c.proc.disconnect();
  c.stream.getTracks().forEach(t => t.stop());
  const sr = c.ctx.sampleRate;
  c.ctx.close();
  $('mic').classList.remove('rec');
  $('mic').style.removeProperty('--lv');
  q.placeholder = 'Nhắn cho trợ lý';
  if (!c.speech) toast('Tui chưa nghe thấy gì');
  if (!sendIt || !c.speech) return;
  const all = new Float32Array(c.chunks.reduce((n, x) => n + x.length, 0));
  let o = 0;
  for (const x of c.chunks) { all.set(x, o); o += x.length; }
  const wait = typing();
  $('mic').classList.add('busy');
  try {
    const d = await api('/api/voice', { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav(to16k(all, sr)) });
    wait.remove();
    if (d.text) { bubble('me', d.text); remember('me', d.text); }
    addBot(d);
  } catch (e) {
    wait.remove();
    addErr('Lỗi: ' + e.message);
  } finally {
    $('mic').classList.remove('busy');
  }
}
$('mic').onclick = micToggle;

// ---------- Cai dat ----------
$('openSet').onclick = async () => {
  $('optTts').checked = prefs.tts;
  $('optMs').checked = prefs.ms;
  $('sysInfo').textContent = `Trợ lý: ${sys.llm === 'ready' ? 'sẵn sàng' : sys.llm || 'chưa rõ'}. Giọng đọc: ${sys.tts === 'ready' ? 'sẵn sàng' : sys.tts || 'chưa rõ'}. ESP32: ${sys.esp32 || 'mất kết nối'}.`;
  $('settings').showModal();
  try {
    const v = await api('/api/voices');
    $('optVoice').innerHTML = v.voices.map(x => `<option value="${esc(x.id)}">${esc(x.label.replace(' — Nữ', '').replace('Phong cách ', ''))}</option>`).join('');
    $('optVoice').value = prefs.voice || v.default;
  } catch (e) {
    $('optVoice').innerHTML = '<option value="">(chưa sẵn sàng)</option>';
  }
};
const takeVoice = () => { prefs.voice = $('optVoice').value || prefs.voice || null; };
$('testVoice').onclick = () => { takeVoice(); unlockAudio(); speak('Chào bạn, tui là trợ lý trong nhà nè. Bạn cần tui giúp gì không?', null, true); };
$('closeSet').onclick = () => { prefs.tts = $('optTts').checked; prefs.ms = $('optMs').checked; takeVoice(); savePrefs(); $('settings').close(); };
$('clearChat').onclick = async () => {
  log = [];
  localStorage.removeItem('chatlog');
  renderLog();
  $('settings').close();
  try { await post('/api/reset', {}); } catch (e) { /* lich su tren server tu het */ }
};

// ---------- Thiet bi da hoc remote (TV, quat, den...): ma luu tren PC, ESP32 phat ----------
const DEF_NAME = { tv: 'Tivi', fan: 'Quạt đứng', light: 'Đèn', audio: 'Loa', box: 'Đầu thu', ac: 'Điều hòa phòng ngủ', other: '' };
const KIND_HINT = {
  ac: 'Bấm 1 nút trên remote là tui tự nhận ra loại remote để điều khiển đầy đủ (Daikin, Panasonic, LG, Samsung, Gree, Midea... khoảng 60 loại). Nhớ đặt tên riêng như “Điều hòa phòng ngủ” để phân biệt với các máy khác.',
  fan: 'Đặt tên như “quạt đứng”, “quạt trần” để trợ lý không lẫn với quạt của điều hòa.',
  other: 'Ví dụ: Máy chiếu, Rèm cửa.',
};
const AC_HINT = 'Remote điều hòa gửi cả trạng thái mỗi lần bấm. Chỉnh remote thật tới đúng chế độ, nhiệt độ bạn muốn rồi mới bấm, và đặt tên theo đó (ví dụ “Lạnh 26 độ”).';
const AIM_TIPS = '<li>Chĩa thẳng đầu remote vào mắt thu (linh kiện 3 chân màu đen trên mạch), cách 5–30 cm.</li><li>Bấm dứt khoát một lần, không giữ nút.</li><li>Remote yếu pin thì thay pin rồi thử lại.</li>';
let cur = null, editing = false, addKind = 'tv', learnStop = null, learnGen = 0, lastLearn = null;

// "Tivi phòng học" -> "tivi phòng học", giu nguyen ten viet tat ("TV", "LG")
function sayDev(d) {
  const n = d.name;
  return n.length > 1 && n[1] === n[1].toUpperCase() && n[1] !== n[1].toLowerCase() ? n : n.charAt(0).toLowerCase() + n.slice(1);
}
async function loadRemotes() {
  try { R = await api('/api/remotes'); } catch (e) { /* giu danh sach cu */ }
  drawDevs();
  drawSugg();
  draw();
}
function drawDevs() {
  const list = R.devices.filter(d => !d.ac);
  $('devs').innerHTML = list.map(d => {
    const pw = d.buttons.find(b => b.key === 'power');
    return `<div class="dev"><button class="open" data-id="${d.id}">${devIcon(d)}<span><b>${esc(d.name)}</b><span class="mut">${d.buttons.length ? d.buttons.length + ' nút' : 'Chưa học nút nào'}</span></span></button>${
      pw ? `<button class="quick" data-dev="${d.id}" data-btn="${pw.id}" aria-label="Bấm nút nguồn ${esc(d.name)}">${icon('power')}</button>` : ''}</div>`;
  }).join('') || '<div class="none">Dạy tui remote của TV, quạt, đèn, máy chiếu rồi bấm ở đây.</div>';
}
$('devs').onclick = e => {
  const quick = e.target.closest('.quick');
  if (quick) { press(dev(quick.dataset.dev), quick.dataset.btn, quick); return; }
  const b = e.target.closest('[data-id]');
  if (b) openRemotes(b.dataset.id);
};
$('addDev').onclick = () => openRemotes('new');

const page = (title, html) => { $('rmTitle').textContent = title; $('rmBody').innerHTML = html; $('rmBody').scrollTop = 0; };
function openRemotes(id) {
  editing = false;
  if (id === 'new' || !dev(id)) { cur = null; showAdd(); } else showDevice(id);
  if (!$('rm').open) $('rm').showModal();
}
function closeRemotes() { stopLearn(); $('rm').close(); }
$('rm').addEventListener('close', () => { stopLearn(); editing = false; });
$('rmClose').onclick = closeRemotes;
$('rmEdit').onclick = () => { editing = !editing; showDevice(cur); };

function showDevice(id) {
  stopLearn();
  const d = dev(id);
  if (!d) { closeRemotes(); return; }
  cur = id;
  $('rmEdit').hidden = false;
  $('rmEdit').textContent = editing ? 'Xong' : 'Sửa';
  const del = `<div class="acts"><button class="btn danger" data-act="deldev">Xóa ${esc(d.name)}</button></div>`;
  let h = editing ? `<label class="lbl" for="devRename">Tên thiết bị (gọi trợ lý bằng tên này)</label><div class="inline"><input class="inp" id="devRename" value="${esc(d.name)}" maxlength="40"><button class="btn" data-act="renamedev">Lưu</button></div>` : '';
  if (d.ac) {
    const model = d.ac.model_name && !/^-?\d+$|UNKNOWN/.test(d.ac.model_name) ? ' ' + d.ac.model_name : '';
    h += editing
      ? `<div class="acts"><button class="btn sub" data-act="forgetac">Bỏ nhận dạng, chỉ học nút</button></div>${del}`
      : `<p class="big">${esc(summary(d.ac.state))}, ${d.ac.state.temp}°</p><p class="hint">Loại remote: ${esc(d.ac.proto + model)}. App chỉ biết trạng thái theo lệnh tui gửi; ai bấm remote thật thì app không biết.</p>
         <div class="acts"><button class="btn sub" data-act="learnac">Nhận dạng lại</button><button class="btn" data-act="useac">Điều khiển</button></div>`;
    page(d.name, h);
    return;
  }
  const full = d.kind === 'ac' && R.ac_full;
  if (editing) h += '<p class="hint">Bấm vào một nút để đổi tên, học lại hoặc xóa nút đó.</p>';
  else if (full) h += '<p class="hint">Bấm <b>Nhận dạng</b> rồi bấm 1 nút trên remote: nếu tui biết loại remote này thì điều khiển được đầy đủ (bật tắt, nhiệt độ, chế độ, quạt, đảo gió).</p>';
  h += `<div class="${editing ? 'edit' : ''}">${layout(d)}</div>`;
  h += editing ? del : `<div class="acts">${full ? '<button class="btn" data-act="learnac">Nhận dạng</button>' : ''}<button class="btn sub" data-act="learn">Học nút</button></div>`;
  page(d.name, h);
}

// Xep nut giong remote that: nguon, phim dieu huong, am luong / kenh, phim so, con lai.
function layout(d) {
  const all = d.buttons;
  if (!all.length) return `<p class="empty">Chưa học nút nào. Bấm “Học nút”, chĩa remote ${esc(d.name)} vào mạch ESP32 rồi bấm nút cần học.</p>`;
  const by = {}, used = new Set();
  for (const b of all) if (b.key && !by[b.key]) by[b.key] = b;
  const take = k => (by[k] && !used.has(by[k].id) ? by[k] : null);
  const btn = (b, cls = '', label = '') => {
    used.add(b.id);
    return `<button class="rb ${cls}" data-btn="${b.id}" aria-label="${esc(b.name)}">${label || esc(b.name)}</button>`;
  };
  let h = '';
  const top = ['power', 'on', 'off', 'mute', 'input'].map(take).filter(Boolean);
  if (top.length) h += `<div class="rgrid">${top.map(b => btn(b, b.key === 'power' || b.key === 'off' ? 'pw' : '', b.key === 'power' ? icon('power') + esc(b.name) : '')).join('')}</div>`;
  if (['up', 'down', 'left', 'right', 'ok'].some(k => by[k])) {
    const c = k => { const b = take(k); return b ? btn(b, '', k === 'ok' ? 'OK' : icon(k)) : '<span></span>'; };
    h += `<div class="dpad"><span></span>${c('up')}<span></span>${c('left')}${c('ok')}${c('right')}<span></span>${c('down')}<span></span></div>`;
  }
  const rocker = (a, b, label, ia, ib) => {
    const x = take(a), y = take(b);
    return x || y ? `<div class="col"><span class="mut">${label}</span>${x ? btn(x, '', icon(ia)) : ''}${y ? btn(y, '', icon(ib)) : ''}</div>` : '';
  };
  const rock = rocker('vol_up', 'vol_down', 'Âm lượng', 'plus', 'minus') + rocker('ch_up', 'ch_down', 'Kênh', 'up', 'down');
  if (rock) h += `<div class="rock">${rock}</div>`;
  const digits = [1, 2, 3, 4, 5, 6, 7, 8, 9, null, 0].map(n => (n === null ? null : take('d' + n)));
  if (digits.some(Boolean)) h += `<div class="rgrid">${digits.map(b => (b ? btn(b) : '<span></span>')).join('')}</div>`;
  const rest = all.filter(b => !used.has(b.id));
  if (rest.length) h += `<div class="rgrid">${rest.map(b => btn(b)).join('')}</div>`;
  return h;
}

async function press(d, id, el) {
  const b = d && d.buttons.find(x => x.id === id);
  if (!b) return;
  buzz();
  if (el) el.classList.add('flash');
  try {
    const r = await post(`/api/remotes/${d.id}/buttons/${b.id}/press`, { times: 1 });
    toast(`${r.msg}, ${sayDev(d)}` + (prefs.ms ? ` (${r.ms} ms)` : ''), 1300);
  } catch (e) {
    toast(e.message, 3500);
  } finally {
    setTimeout(() => el && el.classList.remove('flash'), 200);
  }
}

function showButton(d, b) {
  $('rmEdit').hidden = true;
  page(`Nút ${b.name}`, `<p class="hint">${esc(d.name)}. Mã: ${esc(b.info)}</p>
    <label class="lbl" for="bName">Tên nút</label><div class="inline"><input class="inp" id="bName" value="${esc(b.name)}" maxlength="40"><button class="btn" data-act="savebtn" data-id="${b.id}">Lưu</button></div>
    <div class="acts"><button class="btn sub" data-act="relearn" data-id="${b.id}">Học lại</button><button class="btn danger" data-act="delbtn" data-id="${b.id}">Xóa nút</button></div>
    <div class="acts"><button class="btn sub" data-act="back">Quay lại</button></div>`);
}

const addLabel = k => (k === 'ac' && R.ac_full ? 'Thêm và nhận dạng' : 'Thêm và học nút');
function showAdd() {
  stopLearn();
  $('rmEdit').hidden = true;
  page('Thêm thiết bị', `<p class="hint">Thiết bị nào dùng remote hồng ngoại đều học được. Mạch ESP32 phải nhìn thấy thiết bị đó thì mới bấm được.</p>
    <p class="lbl">Loại</p><div class="chips">${Object.entries(R.kinds).map(([k, v]) => `<button data-kind="${k}" class="${k === addKind ? 'sel' : ''}">${icon(k)}${esc(v)}</button>`).join('')}</div>
    <label class="lbl" for="devName">Tên gọi (nói với trợ lý bằng tên này)</label><input class="inp" id="devName" value="${esc(DEF_NAME[addKind] || '')}" maxlength="40" placeholder="Ví dụ: Tivi">
    <p class="hint" id="kindHint">${esc(KIND_HINT[addKind] || '')}</p>
    <div class="acts"><button class="btn" data-act="adddev" id="addBtn">${addLabel(addKind)}</button></div>`);
}
function pickKind(k) {
  const inp = $('devName'), old = DEF_NAME[addKind] || '';
  addKind = k;
  document.querySelectorAll('[data-kind]').forEach(b => b.classList.toggle('sel', b.dataset.kind === k));
  if (!inp.value.trim() || inp.value === old) inp.value = DEF_NAME[k] || '';
  $('kindHint').textContent = KIND_HINT[k] || '';
  $('addBtn').textContent = addLabel(k);
}

// ---------- Hoc ma ----------
function showLearn(d) {
  stopLearn();
  $('rmEdit').hidden = true;
  const done = new Set(d.buttons.map(b => b.key).filter(Boolean)), pre = R.presets[d.kind] || [];
  page('Học nút, ' + sayDev(d), `<p class="hint">${d.kind === 'ac' ? esc(AC_HINT) : 'Chọn nút cần học, hoặc tự đặt tên nút ở dưới. Nút có dấu tích là đã học, bấm lại để học lại.'}</p>
    <div class="chips">${pre.map(p => `<button data-preset="${p.key}" class="${done.has(p.key) ? 'done' : ''}">${done.has(p.key) ? icon('check') : ''}${esc(p.name)}</button>`).join('')}</div>
    <label class="lbl" for="btnName">Nút khác</label><div class="inline"><input class="inp" id="btnName" placeholder="${d.kind === 'ac' ? 'Ví dụ: Lạnh 26 độ' : 'Ví dụ: Netflix'}" maxlength="40"><button class="btn" data-act="learncustom">Học</button></div>
    <div class="acts"><button class="btn sub" data-act="back">Xong</button></div>`);
}
const mark = ok => `<div class="mark ${ok ? '' : 'bad'}">${icon(ok ? 'check' : 'alert')}</div>`;
const whyFailed = r => ({ timeout: `Không bắt được tín hiệu nào trong ${R.learn_s || 15} giây.`, noise: 'Chỉ bắt được nhiễu, chưa phải tín hiệu remote.' }[r.reason] || 'Lỗi: ' + (r.msg || r.reason));

/** Hien man hinh cho + dem nguoc, goi server hoc. Tra ve null neu nguoi dung da huy. */
async function waitForRemote(title, what, cancelAct, url, body) {
  stopLearn();
  const g = ++learnGen;
  let left = R.learn_s || 15;
  $('rmEdit').hidden = true;
  page(title, `<div class="wait"><div class="aim">${icon('remote')}</div><p class="big">${what}</p>
    <p class="mut" id="lcd">Còn ${left} giây</p><div class="acts"><button class="btn sub" data-act="${cancelAct}">Hủy</button></div></div>`);
  const tick = setInterval(() => {
    left--;
    if ($('lcd')) $('lcd').textContent = left > 0 ? `Còn ${left} giây` : 'Đang kiểm tra...';
    if (left <= 0) clearInterval(tick);
  }, 1000);
  learnStop = () => clearInterval(tick);
  let r;
  try { r = await post(url, body); } catch (e) { r = { ok: false, reason: 'error', msg: e.message }; }
  clearInterval(tick);
  if (g !== learnGen) return null;
  learnStop = null;
  if (r.ok) await loadRemotes();
  return r.reason === 'cancelled' ? null : r;
}
function stopLearn() {
  if (!learnStop) return;
  learnStop();
  learnStop = null;
  learnGen++;
  post('/api/learn/cancel', {}).catch(() => {});
}

async function learnAc(d) {
  const r = await waitForRemote('Nhận dạng remote', `Chĩa remote ${esc(d.name)} vào mạch ESP32 (mắt thu đen, cách 5–30 cm) rồi bấm <b>1 nút bất kỳ</b>, ví dụ nút tăng nhiệt độ`, 'cancelac', `/api/remotes/${d.id}/learn_ac`, {});
  if (!r) return;
  if (r.ok) {
    const s = r.device.ac.state;
    page('Đã nhận ra remote', `<div class="wait">${mark(true)}<p class="big">Remote loại <b>${esc(r.info)}</b></p>
      <p class="mut">Remote vừa gửi: ${s.power ? `bật, ${MODE_VI[s.mode]} ${s.temp}°, quạt ${FAN_VI[s.fan]}` : 'tắt'}</p>
      <p class="hint">Bạn bấm thử xem điều hòa có kêu bíp không. Cũng nói được “bật ${esc(sayDev(d))}”.</p>
      <div class="acts"><button class="btn" data-act="useac">Điều khiển</button></div></div>`);
  } else if (r.reason === 'unsupported') {
    page('Chưa hỗ trợ', `<div class="wait">${mark(false)}<p class="big">Remote này dùng mã <b>${esc(r.proto)}</b>, tui chưa tự tạo lệnh cho loại này được.</p>
      <p class="hint">Bạn vẫn dạy tui từng nút được: chỉnh remote thật tới trạng thái muốn (ví dụ lạnh 26 độ) rồi học thành 1 nút, làm vậy cho Bật, Tắt và vài mức nhiệt hay dùng.</p>
      <div class="acts"><button class="btn sub" data-act="learnac">Thử lại</button><button class="btn" data-act="learn">Học từng nút</button></div></div>`);
  } else {
    page('Chưa nhận được', `<div class="wait">${mark(false)}<p class="big">${esc(whyFailed(r))}</p><ul class="tips">${AIM_TIPS}</ul>
      <div class="acts"><button class="btn sub" data-act="back">Quay lại</button><button class="btn" data-act="learnac">Thử lại</button></div></div>`);
  }
}
async function learnButton(d, name, key) {
  lastLearn = { name, key };
  const r = await waitForRemote('Học nút ' + name, `Chĩa remote ${esc(d.name)} vào mạch ESP32 (mắt thu đen, cách 5–30 cm) rồi bấm nút <b>${esc(name)}</b> một lần`, 'cancellearn', `/api/remotes/${d.id}/learn`, { name, key: key || null });
  if (!r) return;
  if (r.ok) {
    page('Đã học nút ' + name, `<div class="wait">${mark(true)}<p class="mut">${esc(r.info)}${r.overflow ? '. Tín hiệu dài, có thể bị thiếu.' : ''}</p>
      <div class="acts"><button class="btn sub" data-act="testbtn" data-id="${r.button.id}">Bấm thử</button><button class="btn" data-act="learn">Học nút khác</button></div>
      <div class="acts"><button class="btn sub" data-act="back">Xong</button></div></div>`);
  } else {
    page('Chưa học được', `<div class="wait">${mark(false)}<p class="big">${esc(whyFailed(r))}</p><ul class="tips">${AIM_TIPS}</ul>
      <div class="acts"><button class="btn sub" data-act="learn">Quay lại</button><button class="btn" data-act="retry">Thử lại</button></div></div>`);
  }
}

const ACTIONS = {
  learn: d => showLearn(d),
  cancellearn: d => { stopLearn(); showLearn(d); },
  learncustom(d) { const n = $('btnName').value.trim(); if (n) learnButton(d, n, null); else toast('Bạn nhập tên nút trước nha'); },
  retry: d => learnButton(d, lastLearn.name, lastLearn.key),
  relearn: (d, b) => learnButton(d, b.name, b.key),
  testbtn: (d, b, el) => press(d, b.id, el),
  back: d => (d ? showDevice(d.id) : closeRemotes()),
  learnac: d => learnAc(d),
  cancelac: d => { stopLearn(); showDevice(d.id); },
  useac(d) { closeRemotes(); show('home'); pick(d.id); },
  async forgetac(d) {
    if (!confirm(`Bỏ nhận dạng ${d.name}? Sau đó chỉ bấm được các nút đã học.`)) return;
    await api(`/api/remotes/${d.id}/ac`, { method: 'DELETE' });
    await loadRemotes();
    editing = false;
    showDevice(d.id);
    poll();
  },
  async adddev() {
    const name = $('devName').value.trim();
    if (!name) { toast('Bạn nhập tên thiết bị trước nha'); return; }
    const d = await post('/api/remotes', { name, kind: addKind });
    await loadRemotes();
    cur = d.id;
    if (addKind === 'ac' && R.ac_full) learnAc(dev(d.id)); else showLearn(dev(d.id));
  },
  async renamedev(d) {
    await send('PATCH', `/api/remotes/${d.id}`, { name: $('devRename').value });
    await loadRemotes();
    toast('Đã đổi tên');
    showDevice(d.id);
  },
  async deldev(d) {
    if (!confirm(`Xóa ${d.name}${d.buttons.length ? ` và ${d.buttons.length} nút đã học` : ''}?`)) return;
    await api(`/api/remotes/${d.id}`, { method: 'DELETE' });
    await loadRemotes();
    closeRemotes();
    poll();
  },
  async savebtn(d, b) {
    await send('PATCH', `/api/remotes/${d.id}/buttons/${b.id}`, { name: $('bName').value });
    await loadRemotes();
    toast('Đã đổi tên nút');
    showDevice(d.id);
  },
  async delbtn(d, b) {
    if (!confirm(`Xóa nút “${b.name}”?`)) return;
    await api(`/api/remotes/${d.id}/buttons/${b.id}`, { method: 'DELETE' });
    await loadRemotes();
    showDevice(d.id);
  },
};
$('rmBody').onclick = async e => {
  const t = e.target.closest('button');
  if (!t) return;
  const d = dev(cur), ds = t.dataset;
  if (ds.btn) { if (editing) showButton(d, d.buttons.find(b => b.id === ds.btn)); else press(d, ds.btn, t); return; }
  if (ds.kind) { pickKind(ds.kind); return; }
  if (ds.preset) { const p = R.presets[d.kind].find(x => x.key === ds.preset); learnButton(d, p.name, p.key); return; }
  try {
    if (ACTIONS[ds.act]) await ACTIONS[ds.act](d, d && ds.id ? d.buttons.find(b => b.id === ds.id) : null, t);
  } catch (err) { toast(err.message, 3500); }
};

// ---------- Khoi dong ----------
renderLog();
draw();
drawTimers();
loadRemotes();
poll();
setInterval(poll, 5000);
document.addEventListener('visibilitychange', poll);
