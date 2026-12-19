/* Place it by hand: landmarks a person clicks and names; the server fits the Moon to them (POST /app/align) and says
   how far each is from where the fit puts it. Coordinates sent are the photo's own px; the picture shown is at most
   ALIGN_SIDE px (atlas_app), so a click is scaled by k = photo width / picture width. */
(() => {
  'use strict';
  const $ = (s) => document.querySelector(s);
  const path = new URLSearchParams(location.search).get('path') || '';
  const post = (url, obj) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(obj || {}) });
  const cv = $('#cv'), ctx = cv.getContext('2d'), pic = new Image();
  let info = null, k = 1, marks = [], fit = null, active = -1, drag = null, fitT = null, seq = 0;
  const known = new Set();

  async function start() {
    const r = await fetch('/app/align/info?path=' + encodeURIComponent(path));
    info = await r.json();
    if (!r.ok) { $('#msg').textContent = info.error || 'This photo cannot be opened here.'; return; }
    $('#pname').textContent = info.name;
    $('#taken').textContent = info.taken ? `Taken ${info.taken}: the Moon's tilt follows from it.`
      : 'No capture time: give four landmarks or more, and the tilt is worked out from them.';
    const dl = $('#names');
    for (const [n] of info.names) { known.add(n); const o = document.createElement('option'); o.value = n; dl.append(o); }
    pic.onload = () => { cv.width = pic.naturalWidth; cv.height = pic.naturalHeight; k = info.width / pic.naturalWidth; draw(); };
    pic.src = '/app/align/image?path=' + encodeURIComponent(path);
  }

  // ---- drawing: the photo, the fit's big craters (amber), the landmarks (numbered)
  function draw() {
    if (!pic.complete) return;
    ctx.drawImage(pic, 0, 0);
    const s = cv.width / Math.max(cv.getBoundingClientRect().width, 1);      // picture px per screen px: marks stay readable
    if (fit && $('#showfit').checked) {
      ctx.save(); ctx.strokeStyle = 'rgba(245,167,66,0.85)'; ctx.fillStyle = 'rgba(245,167,66,0.95)'; ctx.lineWidth = 1.2 * s;
      ctx.font = `${Math.round(11 * s)}px "IBM Plex Sans", sans-serif`; ctx.textAlign = 'center';
      for (const c of fit.overlay) {
        const x = c.x / k, y = c.y / k, r = c.r / k;
        if (x < -r || y < -r || x > cv.width + r || y > cv.height + r) continue;
        if (c.area) { ctx.fillText(c.name.toUpperCase(), x, y); continue; }
        ctx.beginPath(); ctx.arc(x, y, Math.max(r, 2 * s), 0, 2 * Math.PI); ctx.stroke();
        if (r > 14 * s) ctx.fillText(c.name, x, y + r + 12 * s);
      }
      ctx.restore();
    }
    marks.forEach((m, i) => {
      const x = m.x / k, y = m.y / k, bad = fit && fit.residuals[i] > fit.limit;
      ctx.save(); ctx.lineWidth = 2 * s; ctx.strokeStyle = i === active ? '#fff' : bad ? '#ff967d' : '#8fd8ec';
      ctx.beginPath(); ctx.arc(x, y, 7 * s, 0, 2 * Math.PI); ctx.moveTo(x - 12 * s, y); ctx.lineTo(x + 12 * s, y); ctx.moveTo(x, y - 12 * s); ctx.lineTo(x, y + 12 * s); ctx.stroke();
      ctx.fillStyle = ctx.strokeStyle; ctx.font = `600 ${Math.round(13 * s)}px "IBM Plex Sans", sans-serif`;
      ctx.fillText(String(i + 1), x + 10 * s, y - 10 * s);
      ctx.restore();
    });
  }
  window.addEventListener('resize', draw);
  $('#showfit').onchange = draw;

  // ---- the list of landmarks
  function renderList() {
    const ol = $('#marks'); ol.textContent = '';
    marks.forEach((m, i) => {
      const li = document.createElement('li'); if (i === active) li.className = 'on';
      const row = document.createElement('div'); row.className = 'm';
      const inp = document.createElement('input'); inp.setAttribute('list', 'names'); inp.value = m.name;
      inp.placeholder = 'its name, e.g. Tycho'; inp.setAttribute('aria-label', `Name of landmark ${i + 1}`);
      inp.oninput = () => { m.name = inp.value; schedule(); };
      inp.onfocus = () => { active = i; draw(); };
      const res = document.createElement('span'); res.className = 'res';
      if (fit && fit.residuals[i] != null) { res.textContent = fit.residuals[i].toFixed(1) + ' px'; if (fit.residuals[i] > fit.limit) res.classList.add('bad'); }
      const x = document.createElement('button'); x.className = 'x'; x.textContent = '×'; x.setAttribute('aria-label', `Remove landmark ${i + 1}`);
      x.onclick = () => { marks.splice(i, 1); active = -1; fit = null; renderList(); schedule(); draw(); };
      row.append(inp, res, x); li.append(row); ol.append(li);
    });
    $('#empty').hidden = marks.length > 0;
  }
  const named = () => marks.filter((m) => known.has(m.name.trim()));
  function schedule() { seq++; fit = null; $('#use').disabled = true; clearTimeout(fitT); fitT = setTimeout(refit, 350); }
  async function refit() {
    const ms = named();
    if (ms.length < 3 || ms.length !== marks.length) {
      fit = null; $('#fit').hidden = true; $('#use').disabled = true;
      $('#msg').textContent = marks.length && ms.length !== marks.length ? 'Give every landmark a name from the list.' :
        marks.length < 3 ? `${3 - marks.length} more landmark${marks.length === 2 ? '' : 's'} to go.` : '';
      renderList(); draw(); return;
    }
    const my = ++seq;
    const r = await post('/app/align', { path, marks: ms.map((m) => ({ name: m.name.trim(), x: m.x, y: m.y })) });
    const j = await r.json().catch(() => ({}));
    if (my !== seq) return;                                      // a later change already asked again
    if (!r.ok) { fit = null; $('#fit').hidden = true; $('#use').disabled = true; $('#msg').textContent = j.error || 'No fit.'; renderList(); draw(); return; }
    fit = j;
    const f = $('#fit'); f.hidden = false; f.className = 'fit ' + (j.ok ? 'good' : 'bad');
    f.innerHTML = `They agree within <b>${j.rms.toFixed(1)} px</b> rms (${j.rms_km.toFixed(1)} km)` +
      (j.ok ? ', which is close enough to keep.' : `: more than ${j.limit.toFixed(1)} px. Look for a landmark in the wrong place or with the wrong name.`) +
      `<br><span class="hint">North ${j.north.toFixed(0)}° from up${j.mirrored ? ', mirrored' : ''}; ${j.time ? 'tilt from the capture time' : ms.length === 3 ? 'tilt assumed zero (add a fourth landmark to measure it)' : `tilt ${j.libration[0]}°, ${j.libration[1]}° worked out`}.</span>`;
    $('#use').disabled = false; $('#use').textContent = j.ok ? 'Use this fit' : 'Use it anyway';
    $('#msg').textContent = 'Check that the amber circles sit on their craters before you use it.';
    renderList(); draw();
  }

  // ---- pointer: a click adds a landmark, a drag moves one
  const at = (e) => { const b = cv.getBoundingClientRect(); return [(e.clientX - b.left) * cv.width / b.width * k, (e.clientY - b.top) * cv.height / b.height * k]; };
  function hit(x, y) {
    const s = cv.width / Math.max(cv.getBoundingClientRect().width, 1) * k;
    return marks.findIndex((m) => Math.hypot(m.x - x, m.y - y) < 12 * s);
  }
  cv.addEventListener('pointerdown', (e) => {
    e.preventDefault();                          // a press on the canvas must not take the focus back from the name field
    const [x, y] = at(e), i = hit(x, y);
    cv.setPointerCapture(e.pointerId);
    if (i >= 0) { drag = i; active = i; renderList(); draw(); return; }
    marks.push({ x, y, name: '' }); active = marks.length - 1; fit = null;
    renderList(); draw();
    setTimeout(() => { const inputs = document.querySelectorAll('#marks input'); inputs[inputs.length - 1].focus(); }, 0);
    schedule();
  });
  cv.addEventListener('pointermove', (e) => { if (drag == null) return; const [x, y] = at(e); marks[drag].x = x; marks[drag].y = y; draw(); });
  cv.addEventListener('pointerup', () => { if (drag != null) { drag = null; schedule(); } });

  // ---- keep it: saved as placed by hand, then the viewer opens
  $('#use').onclick = async () => {
    if (!fit) return;
    if (!fit.ok && !confirm(`The landmarks disagree by ${fit.rms.toFixed(1)} px. Keep this fit anyway? The photo is marked as placed by hand.`)) return;
    $('#use').disabled = true; $('#msg').textContent = 'Keeping it…';
    const r = await post('/app/align', { path, marks: named().map((m) => ({ name: m.name.trim(), x: m.x, y: m.y })), save: true, force: !fit.ok });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { $('#use').disabled = false; $('#msg').textContent = j.error || 'Not kept.'; return; }
    $('#msg').textContent = 'Kept. Opening the viewer…';
    for (let i = 0; i < 600; i++) {
      const s = await (await fetch('/app/status')).json().catch(() => ({}));
      if (s.phase === 'ready') { location.href = '/'; return; }
      if (s.phase === 'failed') { $('#msg').textContent = s.error || 'The viewer could not open it.'; return; }
      await new Promise((res) => setTimeout(res, 300));
    }
  };
  setInterval(() => fetch('/app/ping').catch(() => {}), 20000);
  start().catch((e) => { $('#msg').textContent = 'Could not open this photo: ' + e.message; });
})();
