"""Calm session timer for meditation, reading and listening (mobile-first).

Runs fully in the browser (survives reloads via localStorage, keeps the screen on with the
Wake Lock API, plays a soft synthesized bowl at start and end) and sends the finished session
back to Python as a trigger value: {habit, minutes, start, mood, note}.
"""
from __future__ import annotations

import streamlit as st

HTML = '<div class="lt"></div>'

CSS = """
.lt { font-family: -apple-system, system-ui, "Segoe UI", Roboto, sans-serif; color: #eef4f2;
  background: radial-gradient(circle at 50% 0%, #2c5d63 0%, #17323a 55%, #0f2128 100%);
  border-radius: 22px; padding: 20px 16px 22px; text-align: center; user-select: none; }
.lt h3 { margin: 2px 0 4px; font-weight: 500; font-size: 1.15rem; letter-spacing: .3px; }
.lt .sub { opacity: .7; font-size: .85rem; margin-bottom: 14px; }
.row { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin: 10px 0; }
.chip { border: 1px solid rgba(255,255,255,.25); background: rgba(255,255,255,.06); color: inherit;
  border-radius: 999px; padding: 10px 14px; font-size: .95rem; min-width: 52px; cursor: pointer; }
.chip.on { background: #e9c46a; color: #17323a; border-color: #e9c46a; font-weight: 600; }
.big { display: block; width: 100%; margin-top: 16px; padding: 16px; font-size: 1.1rem; border: 0;
  border-radius: 16px; background: #e9c46a; color: #17323a; font-weight: 600; cursor: pointer; }
.ghost { background: transparent; color: #eef4f2; border: 1px solid rgba(255,255,255,.3); }
.pair { display: flex; gap: 10px; } .pair .big { flex: 1; }
.dial { position: relative; width: 240px; height: 240px; margin: 8px auto 4px; }
.dial svg { position: absolute; inset: 0; transform: rotate(-90deg); }
.orb { position: absolute; left: 50%; top: 50%; width: 120px; height: 120px; margin: -60px 0 0 -60px;
  border-radius: 50%; background: radial-gradient(circle, rgba(233,196,106,.55), rgba(233,196,106,.05) 70%); }
.breathe .orb { animation: br 10s ease-in-out infinite; }
@keyframes br { 0%,100% { transform: scale(.75); } 40% { transform: scale(1.25); } }
.time { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center;
  justify-content: center; font-size: 2.6rem; font-weight: 300; font-variant-numeric: tabular-nums; }
.time small { font-size: .8rem; opacity: .7; margin-top: 2px; }
.hint { opacity: .65; font-size: .85rem; min-height: 1.2em; }
textarea { width: 100%; box-sizing: border-box; min-height: 80px; margin-top: 10px; border-radius: 14px;
  border: 1px solid rgba(255,255,255,.25); background: rgba(255,255,255,.08); color: #eef4f2;
  padding: 12px; font-size: 1rem; font-family: inherit; }
"""

JS = r"""
const KEY = 'lifeos_timer_v1';
const MODES = {
  meditation: { label: '🧘 Meditate', presets: [5, 10, 15, 20, 30], def: 10, breathe: true },
  reading:    { label: '📖 Read',     presets: [10, 20, 30, 45, 60], def: 20, breathe: false },
  listening:  { label: '🎧 Listen',   presets: [10, 20, 30, 45, 60], def: 30, breathe: false },
};
const MOODS = ['😌 Calm', '🙂 OK', '😵‍💫 Restless', '😴 Sleepy', '💡 Inspired'];
const load = () => { try { return JSON.parse(localStorage.getItem(KEY)) || null; } catch (e) { return null; } };
const save = (s) => s ? localStorage.setItem(KEY, JSON.stringify(s)) : localStorage.removeItem(KEY);
const fmt = (ms) => { const t = Math.max(0, Math.round(ms / 1000)); const m = Math.floor(t / 60), s = t % 60;
  return `${m}:${String(s).padStart(2, '0')}`; };

function audio() {
  if (!window.__ltAudio) { const C = window.AudioContext || window.webkitAudioContext; if (C) window.__ltAudio = new C(); }
  const a = window.__ltAudio; if (a && a.state === 'suspended') a.resume(); return a;
}
function bowl(times = 1) {           // soft singing-bowl tone, synthesized
  const a = audio(); if (!a) return;
  for (let k = 0; k < times; k++) {
    const t0 = a.currentTime + k * 3.2;
    [[196, .5, 7], [196.8, .25, 7], [541, .18, 4.5], [1058, .08, 2.5], [1745, .04, 1.6]].forEach(([f, g, d]) => {
      const o = a.createOscillator(), v = a.createGain();
      o.type = 'sine'; o.frequency.value = f;
      v.gain.setValueAtTime(0.0001, t0); v.gain.exponentialRampToValueAtTime(g, t0 + 0.02);
      v.gain.exponentialRampToValueAtTime(0.0001, t0 + d);
      o.connect(v).connect(a.destination); o.start(t0); o.stop(t0 + d + 0.1);
    });
  }
  if (navigator.vibrate) navigator.vibrate([200, 100, 200]);
}
async function wake(on) {
  try {
    if (on && 'wakeLock' in navigator && !window.__ltLock) window.__ltLock = await navigator.wakeLock.request('screen');
    if (!on && window.__ltLock) { await window.__ltLock.release(); window.__ltLock = null; }
  } catch (e) {}
}

export default function (component) {
  const { data, parentElement, setTriggerValue } = component;
  const root = parentElement.querySelector('.lt');
  const info = data || {};
  let ui = { mode: 'meditation', target: MODES.meditation.def, mood: null };
  let timerId = null;

  const elapsed = (s) => (s.pausedAt || Date.now()) - s.startedAt - (s.pausedTotal || 0);

  function idle() {
    const m = MODES[ui.mode];
    const today = (info.today || {})[ui.mode] || 0;
    const book = ui.mode === 'reading' ? info.book : ui.mode === 'listening' ? info.listen_book : null;
    root.innerHTML = `
      <h3>${m.breathe ? 'Take a seat' : 'Time to read'}</h3>
      <div class="sub">${today ? `Today: ${today} min` : 'Nothing logged yet today'}${book ? ` · ${book}` : ''}</div>
      <div class="row">${Object.entries(MODES).map(([k, v]) =>
        `<button class="chip ${k === ui.mode ? 'on' : ''}" data-mode="${k}">${v.label}</button>`).join('')}</div>
      <div class="row">${m.presets.map(p =>
        `<button class="chip ${p === ui.target ? 'on' : ''}" data-t="${p}">${p}</button>`).join('')}
        <button class="chip ${ui.target === 0 ? 'on' : ''}" data-t="0">∞</button></div>
      <div class="hint">${ui.target ? `${ui.target} minutes, a bowl rings at the end` : 'Open session, stop when you like'}</div>
      <button class="big" data-act="start">Begin</button>`;
    root.querySelectorAll('[data-mode]').forEach(b => b.onclick = () => {
      ui.mode = b.dataset.mode; ui.target = MODES[ui.mode].def; idle(); });
    root.querySelectorAll('[data-t]').forEach(b => b.onclick = () => { ui.target = +b.dataset.t; idle(); });
    root.querySelector('[data-act=start]').onclick = () => {
      audio(); bowl(1); wake(true);
      save({ mode: ui.mode, target: ui.target, startedAt: Date.now(), pausedAt: null, pausedTotal: 0, belled: false });
      running();
    };
  }

  function running() {
    const s = load(); if (!s) return idle();
    const m = MODES[s.mode];
    const R = 110, C = 2 * Math.PI * R;
    root.innerHTML = `
      <h3>${m.label}</h3>
      <div class="sub">${s.target ? `${s.target} min session` : 'Open session'}</div>
      <div class="dial ${m.breathe && !s.pausedAt ? 'breathe' : ''}">
        <svg viewBox="0 0 240 240"><circle cx="120" cy="120" r="${R}" fill="none" stroke="rgba(255,255,255,.12)" stroke-width="6"/>
        <circle class="prog" cx="120" cy="120" r="${R}" fill="none" stroke="#e9c46a" stroke-width="6" stroke-linecap="round"
          stroke-dasharray="${C}" stroke-dashoffset="${C}"/></svg>
        <div class="orb"></div>
        <div class="time"><span class="clock">0:00</span><small class="lbl"></small></div>
      </div>
      <div class="hint">${m.breathe ? 'Breathe with the light: in as it grows, out as it fades' : 'Phone stays awake while the timer runs'}</div>
      <div class="pair"><button class="big ghost" data-act="pause">${s.pausedAt ? 'Resume' : 'Pause'}</button>
        <button class="big" data-act="finish">Finish</button></div>
      <div class="row"><button class="chip" data-act="cancel">Discard</button></div>`;
    const prog = root.querySelector('.prog'), clock = root.querySelector('.clock'), lbl = root.querySelector('.lbl');
    const tick = () => {
      const st = load(); if (!st) return;
      const e = elapsed(st), T = st.target * 60000;
      if (T) {
        const over = e >= T;
        clock.textContent = over ? '+' + fmt(e - T) : fmt(T - e);
        lbl.textContent = over ? 'complete, keep going or finish' : 'remaining';
        prog.setAttribute('stroke-dashoffset', C * (1 - Math.min(1, e / T)));
        if (over && !st.belled) { st.belled = true; save(st); bowl(2); }
      } else {
        clock.textContent = fmt(e); lbl.textContent = 'elapsed';
        prog.setAttribute('stroke-dashoffset', C * (1 - ((e / 60000) % 1)));
      }
    };
    tick(); clearInterval(timerId); timerId = setInterval(tick, 500);
    root.querySelector('[data-act=pause]').onclick = () => {
      const st = load();
      if (st.pausedAt) { st.pausedTotal += Date.now() - st.pausedAt; st.pausedAt = null; wake(true); }
      else { st.pausedAt = Date.now(); wake(false); }
      save(st); running();
    };
    root.querySelector('[data-act=finish]').onclick = () => {
      const st = load(); if (!st.pausedAt) st.pausedAt = Date.now(); st.finishing = true; save(st);
      clearInterval(timerId); wake(false); done();
    };
    root.querySelector('[data-act=cancel]').onclick = () => { clearInterval(timerId); wake(false); save(null); idle(); };
  }

  function done() {
    const s = load(); if (!s) return idle();
    const mins = Math.max(1, Math.round(elapsed(s) / 60000));
    const reading = s.mode !== 'meditation';
    root.innerHTML = `
      <h3>Well done 🙏</h3>
      <div class="sub">${mins} min of ${({meditation:'meditation',reading:'reading',listening:'listening'})[s.mode]}</div>
      <div class="row">${MOODS.map(x => `<button class="chip ${ui.mood === x ? 'on' : ''}" data-mood="${x}">${x}</button>`).join('')}</div>
      <textarea placeholder="${reading ? 'One idea worth keeping from the book (optional)' : 'What did you notice? (optional)'}"></textarea>
      <button class="big" data-act="save">Save ${mins} min</button>
      <div class="row"><button class="chip" data-act="back">Back to timer</button></div>`;
    const ta = root.querySelector('textarea');
    root.querySelectorAll('[data-mood]').forEach(b => b.onclick = () => {
      ui.mood = ui.mood === b.dataset.mood ? null : b.dataset.mood;
      root.querySelectorAll('[data-mood]').forEach(x => x.classList.toggle('on', x.dataset.mood === ui.mood)); });
    root.querySelector('[data-act=back]').onclick = () => {
      const st = load(); st.pausedTotal += Date.now() - st.pausedAt; st.pausedAt = null; st.finishing = false; save(st); wake(true); running(); };
    root.querySelector('[data-act=save]').onclick = () => {
      setTriggerValue('done', { habit: s.mode, minutes: mins, start: s.startedAt, mood: ui.mood, note: ta.value.trim() });
      save(null); ui.mood = null;
      root.innerHTML = `<h3>Saved ✓</h3><div class="sub">${mins} min logged</div>`;
      setTimeout(idle, 2500);
    };
  }

  const s = load();
  if (!s) idle(); else if (s.pausedAt && s.finishing) done(); else running();
  return () => clearInterval(timerId);
}
"""

_timer = st.components.v2.component("lifeos_timer", html=HTML, css=CSS, js=JS)


def session_timer(today: dict, book: str | None, listen_book: str | None):
    """Render the timer; returns the finished session dict once, else None."""
    res = _timer(data={"today": today, "book": book, "listen_book": listen_book},
                 key="lifeos_timer", on_done_change=lambda: None)
    return getattr(res, "done", None)
