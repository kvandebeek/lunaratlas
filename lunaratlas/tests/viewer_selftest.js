/* Viewer self-test: served only at /selftest; drives the real page with synthetic input and writes results
   into <pre id="selftest">. Run: lunaratlas.py view IMAGE --no-open, then headless Chrome --dump-dom /selftest.

   With no query string it runs the whole set. /selftest?group=NAME runs one group on its own, which is how
   tests/test_e2e_journeys.py drives a single journey and reports its result quickly. Every group leaves the
   sidecar as it found it, so the groups can run in any order. */
(async () => {
  const out = [], ok = (c, m) => { out.push((c ? 'PASS ' : 'FAIL ') + m); console.log('selftest ' + (c ? 'PASS ' : 'FAIL ') + String(m).slice(0, 80)); };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const until = async (fn, ms = 10000) => { for (let i = 0; i < ms / 50 && !fn(); i++) await wait(50); return !!fn(); };
  for (let i = 0; i < 200 && !window.__atlas; i++) await wait(50);      // boot.js fetches the data, then starts the page
  const cv = document.getElementById('map'), T = window.__atlas;
  const ev = (type, x, y, extra = {}) => cv.dispatchEvent(new PointerEvent(type, { bubbles: true, clientX: x, clientY: y, button: 0, pointerId: 1, ...extra }));
  const key = (k, extra = {}) => document.body.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true, ...extra }));
  const drag = async (x0, y0, x1, y1) => { ev('pointerdown', x0, y0); for (let i = 1; i <= 6; i++) { ev('pointermove', x0 + (x1 - x0) * i / 6, y0 + (y1 - y0) * i / 6); await wait(20); } ev('pointerup', x1, y1); await wait(60); };
  const click = async (x, y) => { ev('pointerdown', x, y); ev('pointerup', x, y); await wait(60); };
  const type = (id, text) => { const el = document.getElementById(id); el.value = text; el.dispatchEvent(new Event('input', { bubbles: true })); };

  // where the page stood, for a failure message: slow machines have failed here with nothing placed
  const diag = () => `fonts ${document.fonts.status}, edits ${T.edits ? 'loaded' : 'missing'}, ${T.placed.length} placed, zoom ${T.view.s.toFixed(2)}, window ${innerWidth}x${innerHeight}`;

  const GROUPS = {
    // what the page has once it has loaded: the whole gazetteer, one label per name, all on the canvas
    async load() {
      ok(!!T, 'the page exposes its state for the tests');
      ok(window.ATLAS.features.length > 1000, `the gazetteer reached the page (${window.ATLAS.features.length} features)`);
      // the names are laid out after the edits have been fetched, so wait for that rather than for a fixed time
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      ok(T.placed.length > 20, `${T.placed.length} names placed`);
      ok(T.placed.some((p) => p.f.c === 'crater'), 'craters are named too');
      ok(T.placed.every((p) => Number.isFinite(p.x) && Number.isFinite(p.y)), 'every label has a finite place');
      ok(T.placed.every((p) => p.x >= 0 && p.x <= innerWidth && p.y >= 0 && p.y <= innerHeight), 'every label is on the canvas');
      const names = new Set(T.placed.map((p) => p.f.n));
      ok(names.size === T.placed.length, `no name is placed twice (${names.size} distinct of ${T.placed.length})`);
      ok(T.edits && Array.isArray(T.edits.shapes), 'the edits are loaded');
      ok(T.edits.shapes.length === 0, 'a fresh image starts with no drawings');
    },

    // the search box: a real name is offered, a name that does not exist is not
    async search() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      type('q', 'Tycho'); await wait(400);
      const hits = document.getElementById('results').textContent;
      ok(/Tycho/i.test(hits), `the search box offers Tycho ("${hits.trim().slice(0, 40)}")`);
      type('q', 'No Such Crater'); await wait(400);
      ok(!/Tycho/i.test(document.getElementById('results').textContent), 'an unknown name is not offered');
      ok(T.edits && Array.isArray(T.edits.shapes), 'searching does not disturb the drawings');
      ok(T.edits.shapes.length === 0, 'and none were made by searching');
      type('q', ''); await wait(200);
    },

    // zooming and the layers panel: names follow the zoom, a layer off really removes its names, and the
    // choice is kept in the edits for the export
    async layers() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      // the page re-fits once its fonts have loaded; zoom only after that, or the late fit undoes the zoom
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(500);
      const before = T.placed.length;
      key('+'); key('+'); key('+'); await wait(300); T.render();
      ok(T.view.s > 1, `zoomed in (${T.view.s.toFixed(2)}x)`);
      ok(T.placed.length >= before, `no names are lost when zooming in (${before} then ${T.placed.length})`);
      const box = document.getElementById('l-lettered');
      box.checked = false; box.dispatchEvent(new Event('change', { bubbles: true }));
      await wait(300); T.render();
      ok(!T.placed.some((p) => p.f.c === 'lettered'), 'turning a layer off removes its names');
      key('f'); await wait(300); T.render();
      ok(T.placed.length > 0, 'fitting the whole disk brings the names back');
      ok(T.edits.style && Array.isArray(T.edits.style.layers) && !T.edits.style.layers.includes('lettered'),
         'the layer choice is kept in the edits');
      box.checked = true; box.dispatchEvent(new Event('change', { bubbles: true })); await wait(200);
    },

    // a measurement end to end: drawn, undone, redone, undone, and the sidecar left as it was
    async measure() {
      const n0 = T.edits.shapes.length;
      key('m'); await click(600, 500); await click(900, 540);
      const m = T.edits.shapes.at(-1);
      ok(m && m.kind === 'measure' && m.a && m.b, 'a measurement was made');
      const span = m && m.a && m.b ? Math.hypot(m.b.x - m.a.x, m.b.y - m.a.y) : 0;
      ok(span > 100, `it spans the disk (${span.toFixed(0)} px)`);
      key('v'); await wait(50);
      key('z', { metaKey: true }); await wait(100);
      ok(T.edits.shapes.length === n0, 'undo removes it');
      key('z', { metaKey: true, shiftKey: true }); await wait(100);
      ok(T.edits.shapes.length === n0 + 1, 'redo brings it back');
      key('z', { metaKey: true }); await wait(500);
      const saved = await (await fetch('/edits')).json();
      ok(saved.shapes.length === n0, `the sidecar holds ${saved.shapes.length} drawings after the undo`);
      ok(document.getElementById('n-mine').textContent === String(n0), 'the counter in the page agrees');
    },

    // Alt/⌥ picks several names (click toggles one, a drag takes a box); Delete hides them all as one undo step
    async picks() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      key('v'); T.render();
      const alt = { altKey: true };
      const altClick = async (x, y) => { ev('pointerdown', x, y, alt); ev('pointerup', x, y, alt); await wait(60); T.render(); };
      const [a, b] = [T.placed[0], T.placed.find((p) => Math.hypot(p.x - T.placed[0].x, p.y - T.placed[0].y) > 60)];
      ok(!!a && !!b, 'two names apart to pick');
      await altClick(a.x, a.y); await altClick(b.x, b.y);
      ok(T.picks.size === 2 && T.picks.has(a.f.n) && T.picks.has(b.f.n), `Alt-click: two names picked (${[...T.picks.keys()].join(', ')})`);
      await altClick(a.x, a.y);
      ok(T.picks.size === 1 && !T.picks.has(a.f.n), 'a second Alt-click takes a name out again');
      await altClick(a.x, a.y);
      const bar = document.getElementById('picks');
      ok(!bar.hidden && /2 selected/.test(bar.textContent), `the bar says "${bar.textContent.trim().split('\n')[0]}"`);
      const h0 = T.hidden.size;
      key('Delete'); await wait(60); T.render();
      ok(T.hidden.size === h0 + 2 && T.hidden.has(a.f.n) && T.hidden.has(b.f.n), 'Delete hides both');
      ok(T.picks.size === 0 && getComputedStyle(bar).display === 'none', 'and clears the selection, the bar gone from the screen');
      ok(!T.placed.some((p) => p.f.n === a.f.n || p.f.n === b.f.n), 'hidden names are no longer drawn');
      key('z', { metaKey: true }); await wait(60); T.render();
      ok(T.hidden.size === h0, 'one undo brings both back');
      ev('pointerdown', 5, 5, alt);
      for (let i = 1; i <= 6; i++) { ev('pointermove', 5 + (innerWidth - 10) * i / 6, 5 + (innerHeight - 10) * i / 6, alt); await wait(20); }
      ev('pointerup', innerWidth - 5, innerHeight - 5, alt); await wait(60); T.render();
      ok(T.placed.length > 0 && T.placed.every((p) => T.picks.has(p.f.n)), `an Alt-drag over everything picks every placed name (${T.picks.size} picked, ${T.placed.length} placed)`);
      key('Escape'); await wait(60);
      ok(T.picks.size === 0 && bar.hidden, 'Escape clears the selection');
      ok(T.hidden.size === h0, 'and hides nothing');
    },

    // the switch itself turns a layer off and on, not only its label
    async switches() {
      // not just T.placed.length === 0: if names are placed incrementally, the first few on screen may all be
      // non-craters, and the very next line needs a crater specifically to be among them
      for (let i = 0; i < 60 && !T.placed.some((p) => p.f.c === 'crater'); i++) await wait(200);
      const inp = document.getElementById('l-crater'), pill = inp.nextElementSibling;
      // the state is in the message because this has failed on CI (macOS) with the later checks, which assert the
      // same crater condition, passing -- and nothing said whether the switch was off or no crater was placed yet
      const nCrater = T.placed.filter((p) => p.f.c === 'crater').length;
      ok(inp.checked && nCrater > 0, `craters are on and named (switch ${inp.checked ? 'on' : 'off'}, ${nCrater} crater names of ${T.placed.length} placed; ${diag()})`);
      pill.click(); await wait(60); T.render();
      ok(!inp.checked, 'a click on the switch turns craters off');
      ok(!T.placed.some((p) => p.f.c === 'crater'), 'and their names go');
      pill.click(); await wait(60); T.render();
      ok(inp.checked && T.placed.some((p) => p.f.c === 'crater'), 'a second click turns them on again');
    },

    // the crater card never covers the layers panel: in a short window the panel folds while the card is open,
    // and unfolds when it closes; a panel the user folded stays folded
    async card() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      key('v'); T.render();
      const lay = document.getElementById('layers'), card = document.getElementById('info');
      const p = T.placed.find((q) => q.x < innerWidth - 420 && q.x > 120 && q.y > 100 && q.y < innerHeight - 100);
      ok(!!p, 'a name away from the panels to click');
      const covers = () => { const a = lay.getBoundingClientRect(), b = card.getBoundingClientRect();
        return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom; };
      await click(p.x, p.y);
      ok(!card.hidden, `a click on ${p.f.n} opens its card`);
      ok(!covers(), `the card does not cover the layers panel (panel ${lay.classList.contains('collapsed') ? 'folded' : 'open'})`);
      document.getElementById('infoClose').click(); await wait(60);
      ok(card.hidden && !lay.classList.contains('collapsed'), 'closing the card brings the layers panel back');
      document.getElementById('layersHead').click(); await wait(60);
      await click(p.x, p.y);
      document.getElementById('infoClose').click(); await wait(60);
      ok(lay.classList.contains('collapsed'), 'a panel the user folded stays folded');
      document.getElementById('layersHead').click(); await wait(60);
    },

    // issue #1: Large and Extra large on a name's card made the name vanish instead of grow. The most crowded
    // name is the one that used to go: larger, it found no free spot among its neighbours
    async sizes() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300); T.render();
      const near = (p) => Math.min(...T.placed.filter((q) => q !== p).map((q) => Math.hypot(q.x - p.x, q.y - p.y)));
      const p = T.placed.filter((q) => q.f.c === 'crater' && q.x < innerWidth - 420 && q.x > 120 && q.y > 100 && q.y < innerHeight - 100)
        .sort((a, b) => near(a) - near(b))[0];
      ok(!!p, 'a crowded crater name to click');
      const name = p.f.n, size0 = p.size;
      await click(p.x, p.y);
      const sel = document.getElementById('lSize');
      ok(!!sel, `a click on ${name} opens its card with the size menu`);
      for (const [label, v] of [['Large', '1.3'], ['Extra large', '1.7']]) {
        sel.value = v; sel.dispatchEvent(new Event('change', { bubbles: true })); await wait(60); T.render();
        const q = T.placed.find((q) => q.f.n === name);
        ok(!!q && q.size > size0, `${label}: ${name} is still shown, and larger (${size0} then ${q ? q.size : 'gone'})`);
      }
      key('z', { metaKey: true }); key('z', { metaKey: true }); await wait(500);
      ok(!T.edits.labels[name], 'two undos put the size back');
      document.getElementById('infoClose').click(); await wait(60);
    },

    // issue #1 at every zoom: zoomed in all the way (8x), at the fit and zoomed out past it, and with the Label size
    // and Detail sliders at their ends, a name shown at Normal stays shown at every other size, the crowded ones above all. ?names=N checks N names per zoom (6 by default)
    async sizesweep() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300);
      const per = +new URLSearchParams(location.search).get('names') || 6, card = document.getElementById('info');
      const at = (name) => { T.render(); return T.placed.find((q) => q.f.n === name); };
      const near = (p) => Math.min(Infinity, ...T.placed.filter((q) => q !== p).map((q) => Math.hypot(q.x - p.x, q.y - p.y)));
      // keys, or the Label size (80-160 %) and Detail (10-70) sliders; a step with no name to it is only passed through
      const slider = (id, v) => { const el = document.getElementById(id); el.value = v; el.dispatchEvent(new Event('input', { bubbles: true })); };
      const steps = [['f', 'the fit'], ['+', 'zoomed in'], ['+', 'zoomed in twice'], ['+', 'zoomed in three times'],
                     ['+', ''], ['+', ''], ['+', 'zoomed in all the way'], ['f', ''], ['-', ''], ['-', ''], ['-', 'zoomed out past the fit'],
                     ['fs:1.6', 'Label size 160 %, zoomed out'], ['f', 'Label size 160 %, the fit'],
                     ['+', ''], ['+', 'Label size 160 %, zoomed in'], ['fs:0.8', 'Label size 80 %, zoomed in'], ['f', 'Label size 80 %, the fit'],
                     ['mp:10', 'Detail 10, Label size 80 %, the fit'], ['+', ''], ['+', 'Detail 10, zoomed in'],
                     ['fs:1.6', 'Detail 10, Label size 160 %, zoomed in'], ['mp:70', 'Detail 70, Label size 160 %, zoomed in'],
                     ['f', 'Detail 70, Label size 160 %, the fit'], ['fs:0.8', 'Detail 70, Label size 80 %, the fit']];
      const lost = [];
      let tried = 0, zooms = 0, deepest = 0;
      for (const [k, where] of steps) {
        if (k.startsWith('fs:')) slider('fs', k.slice(3)); else if (k.startsWith('mp:')) slider('minPx', k.slice(3)); else key(k);
        await wait(900); T.render();
        if (!where) continue;
        zooms++; deepest = Math.max(deepest, T.view.s);
        const cand = T.placed.filter((q) => q.x < innerWidth - 420 && q.x > 120 && q.y > 100 && q.y < innerHeight - 100)
          .sort((a, b) => near(a) - near(b)).slice(0, per).map((q) => q.f.n);
        for (const name of cand) {
          const p = at(name); if (!p) continue;
          await click(p.x, p.y);
          const sel = document.getElementById('lSize');
          if (card.hidden || !sel || !at(name)) { if (!card.hidden) document.getElementById('infoClose').click(); await wait(60); continue; }  // under the card
          tried++;
          const size1 = at(name).size;
          for (const [label, v] of [['Small', '0.8'], ['Large', '1.3'], ['Extra large', '1.7'], ['Normal', '1']]) {
            sel.value = v; sel.dispatchEvent(new Event('change', { bubbles: true })); await wait(40);
            const q = at(name);
            if (!q) lost.push(`${name} at ${label}, ${where} (zoom ${T.view.s.toFixed(2)})`);
            else if ((+v > 1 && q.size <= size1) || (+v < 1 && q.size > size1)) lost.push(`${name} at ${label} did not change size, ${where}`);
            else if (q.box[0] < 0 || q.box[1] < 0 || q.box[2] > innerWidth || q.box[3] > innerHeight) lost.push(`${name} at ${label} crosses the edge, ${where}`);
          }
          document.getElementById('infoClose').click(); await wait(60);
        }
      }
      ok(zooms === 17 && tried >= zooms * 2, `names tried at ${zooms} zooms, label sizes and detail levels (${tried} in all, deepest zoom ${deepest.toFixed(2)})`);
      ok(lost.length === 0, `no name vanished, kept its size or crossed the edge at any zoom or size${lost.length ? ': ' + lost.slice(0, 6).join('; ') : ''}`);
      ok(Object.keys(T.edits.labels).length === 0, 'Normal again leaves no style behind');
      slider('fs', '1'); slider('minPx', '24'); key('f'); await wait(600);
    },

    // the fixes from BUGS_AND_DESIGN_CHOICES.md: lettered craters follow the craters, a moved name keeps its line,
    // a dashed arrow keeps a solid head, a click on a saved measurement with the Measure tool picks it up
    async fixes() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const strokes = [], P = CanvasRenderingContext2D.prototype, stroke0 = P.stroke;
      P.stroke = function () { strokes.push({ dash: this.getLineDash().join(','), style: String(this.strokeStyle) }); return stroke0.apply(this, arguments); };
      try {
        const cr = document.getElementById('l-crater'), le = document.getElementById('l-lettered');
        cr.checked = false; cr.dispatchEvent(new Event('change', { bubbles: true })); await wait(60); T.render();
        ok(le.disabled && le.closest('.row').classList.contains('off'), 'craters off: the lettered switch is greyed out');
        ok(le.checked && !T.placed.some((p) => p.f.c === 'lettered'), 'its own setting is kept, but no lettered names are drawn');
        cr.checked = true; cr.dispatchEvent(new Event('change', { bubbles: true })); await wait(60); T.render();
        ok(!le.disabled && !le.closest('.row').classList.contains('off'), 'craters on: the lettered switch works again');

        key('v'); await wait(50); T.render();
        const lab = T.placed.find((p) => p.f.c === 'crater' && !T.edits.labels[p.f.n] && p.x > 150 && p.x < innerWidth - 450 && p.y > 150 && p.y < innerHeight - 150);
        ok(!!lab, 'a crater name to move');
        if (lab) {
          await drag(lab.x, lab.y, lab.x + 60, lab.y + 50);
          strokes.length = 0; T.render();
          ok(strokes.some((s) => s.dash === '4,3'), 'after letting go, the moved name keeps its dashed line to the feature');
          key('z', { metaKey: true }); await wait(50);
        }

        const arrow = { kind: 'arrow', x0: 0, y0: 0, x1: 0, y1: 0, colour: '#123456', size: 1, dash: true };
        const [ix, iy] = [T.view.x, T.view.y]; Object.assign(arrow, { x0: ix - 50, y0: iy, x1: ix + 50, y1: iy });
        T.edits.shapes.push(arrow); strokes.length = 0; T.render();
        const mine = strokes.filter((s) => s.style === '#123456');
        ok(mine.some((s) => s.dash !== '') && mine.some((s) => s.dash === ''), `a dashed arrow: dashed shaft, solid head (${mine.map((s) => s.dash || 'solid').join(' / ')})`);
        T.edits.shapes.pop(); T.render();

        const n0 = T.edits.shapes.length;
        key('m'); await click(600, 500); await click(900, 540);
        ok(T.edits.shapes.length === n0 + 1, 'a measurement was made');
        await click(750, 520);
        const pan = document.querySelector('#tools button[data-tool="pan"]');
        ok(pan.getAttribute('aria-pressed') === 'true', 'a click on it with the Measure tool switches to Pan and select');
        ok(T.edits.shapes.length === n0 + 1, 'and starts no new measurement');
        key('Escape'); await wait(50);
        key('z', { metaKey: true }); await wait(500);
        ok(T.edits.shapes.length === n0, 'undo removes the measurement again');
      } finally { P.stroke = stroke0; }
    },

    // a colour of your own: the last swatch of each colour row opens the system picker, for one name, a whole
    // layer and a drawing; a colour once used is offered again, and one undo puts a name's colour back
    async colours() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300);
      key('v'); T.render();
      const pickIn = (root, c, final = true) => {
        const inp = root.querySelector('.own input'); inp.value = c;
        inp.dispatchEvent(new Event('input', { bubbles: true })); if (final) inp.dispatchEvent(new Event('change', { bubbles: true }));
      };
      const p = T.placed.find((q) => q.f.c === 'crater' && !T.edits.labels[q.f.n] && q.x > 150 && q.x < innerWidth - 450 && q.y > 150 && q.y < innerHeight - 150);
      ok(!!p, 'a crater name to recolour');
      if (!p) return;
      const name = p.f.n, undo0 = T.edits.labels[name];
      await click(p.x, p.y);
      const card = document.getElementById('info');
      ok(!!card.querySelector('.own input[type=color]'), `${name}'s card ends its colours with your own`);
      pickIn(card, '#a1b2c3', false); T.render();
      ok((T.placed.find((q) => q.f.n === name) || {}).colour === '#a1b2c3', 'the name follows the picker while it moves');
      pickIn(card, '#123abc'); await wait(60); T.render();
      ok(T.edits.labels[name] && T.edits.labels[name].colour === '#123abc', 'closing the picker keeps the colour with the photo');
      ok(!!document.querySelector('#info .colours button[data-c="#123abc"]'), 'and the card offers it as a swatch from then on');
      key('z', { metaKey: true }); await wait(300); T.render();
      ok(!T.edits.labels[name] || T.edits.labels[name].colour === (undo0 || {}).colour, 'one undo puts the colour back, however long the picker was open');
      document.getElementById('infoClose').click(); await wait(60);

      const dot = document.querySelector('[data-colour="crater"]');
      dot.click(); await wait(60);
      const row = document.getElementById('layerCol');
      ok(!!row && !!row.querySelector('.own input'), 'a layer\'s colour row has your own colour too');
      pickIn(row, '#00ff99'); await wait(60); T.render();
      const craters = T.placed.filter((q) => q.f.c === 'crater' && !T.edits.labels[q.f.n]);
      ok(craters.length > 0 && craters.every((q) => q.colour === '#00ff99'), `every crater name takes it (${craters.length})`);
      row.querySelector('button').click(); await wait(60); T.render();          // the first swatch: the default again
      ok(T.placed.filter((q) => q.f.c === 'crater').every((q) => q.colour !== '#00ff99'), 'the first swatch puts the layer back');
      dot.click(); await wait(60);

      const n0 = T.edits.shapes.length, cx = innerWidth / 2 - 120, cy = innerHeight / 2;
      key('c'); await drag(cx, cy, cx + 50, cy); await wait(60);
      const ed = document.getElementById('annot');
      ok(T.edits.shapes.length === n0 + 1 && !ed.hidden && !!ed.querySelector('.own input'), 'a new circle\'s editor offers your own colour');
      if (T.edits.shapes.length === n0 + 1) {
        pickIn(ed, '#fedcba'); await wait(60);
        ok(T.edits.shapes[n0].colour === '#fedcba', 'the circle takes it');
        document.getElementById('aDel').click(); await wait(300);
      }
      ok(T.edits.shapes.length === n0, 'and is deleted again');
      key('v');
    },

    // names you hid: the Layers panel counts them and lists them, and brings one or all of them back
    async hidden() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300);
      key('v'); T.render();
      const row = document.getElementById('hiddenRow'), list = document.getElementById('hiddenList');
      ok(row.hidden, 'nothing hidden: no hidden-names row');
      const two = T.placed.filter((q) => q.f.c === 'crater' && q.x > 150 && q.x < innerWidth - 450 && q.y > 150 && q.y < innerHeight - 150).slice(0, 2);
      ok(two.length === 2, 'two crater names to hide');
      if (two.length < 2) return;
      for (const name of two.map((q) => q.f.n)) {
        T.render();                               // a hidden neighbour frees room: a label may move to a better spot
        const q = T.placed.find((p) => p.f.n === name);
        if (q) await click(q.x, q.y);
        const btn = document.getElementById('infoHide');
        ok(!!q && !document.getElementById('info').hidden && !!btn, `a click on ${name} opens its card`);
        if (q && btn) btn.click();
        await wait(60);
      }
      T.render();
      ok(!row.hidden && document.getElementById('n-hidden').textContent === '2', 'the panel counts 2 hidden names');
      document.getElementById('hiddenOpen').click(); await wait(60);
      const shows = [...list.querySelectorAll('.show[data-n]')].map((b) => b.dataset.n);
      ok(!list.hidden && two.every((q) => shows.includes(q.f.n)), `the list names them (${shows.join(', ')})`);
      list.querySelector(`.show[data-n="${CSS.escape(two[0].f.n)}"]`).click(); await wait(60); T.render();
      ok(!T.hidden.has(two[0].f.n) && T.placed.some((q) => q.f.n === two[0].f.n), `Show brings ${two[0].f.n} back`);
      ok(document.getElementById('n-hidden').textContent === '1', 'and the count follows');
      T.hidden.add(two[0].f.n); document.getElementById('hiddenOpen').click(); document.getElementById('hiddenOpen').click(); await wait(60);
      document.getElementById('hiddenAll').click(); await wait(60); T.render();
      ok(T.hidden.size === 0 && row.hidden, 'Show all brings every one back, and the row goes away');
      key('z', { metaKey: true }); await wait(100);
      ok(T.hidden.size === 2, 'one undo hides both again');
      list.querySelector('.go').click(); await wait(900);
      ok(!document.getElementById('info').hidden && /Show label/.test(document.getElementById('infoHide').textContent),
         'a hidden name in the list opens its card, with Show label');
      document.getElementById('infoHide').click(); await wait(60);
      document.getElementById('hiddenAll').click(); await wait(300);
      ok(T.hidden.size === 0, 'and the journey leaves nothing hidden');
      document.getElementById('infoClose') && document.getElementById('infoClose').click();
    },

    // a name's own text: typed in its card, or the diameter added in one click; one undo per edit
    async retext() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300);
      key('v'); T.render();
      const p = T.placed.find((q) => q.f.c === 'crater' && q.f.d > 0 && q.x > 150 && q.x < innerWidth - 450 && q.y > 150 && q.y < innerHeight - 150);
      ok(!!p, 'a crater with a diameter');
      if (!p) return;
      const name = p.f.n;
      await click(p.x, p.y);
      const inp = document.getElementById('lText');
      ok(!!inp && inp.placeholder === name, `${name}'s card has a text field, its name as the placeholder`);
      inp.focus(); inp.value = 'My'; inp.dispatchEvent(new Event('input', { bubbles: true }));
      inp.value = 'My crater'; inp.dispatchEvent(new Event('input', { bubbles: true }));
      inp.dispatchEvent(new Event('change', { bubbles: true })); T.render();
      ok((T.placed.find((q) => q.f.n === name) || {}).text === 'My crater', 'the label says what was typed');
      ok(T.edits.labels[name] && T.edits.labels[name].text === 'My crater', 'and it is kept with the photo');
      key('z', { metaKey: true }); await wait(300); T.render();
      ok(!T.edits.labels[name] && (T.placed.find((q) => q.f.n === name) || {}).text === name, 'one undo for all the typing');
      await click(T.placed.find((q) => q.f.n === name).x, T.placed.find((q) => q.f.n === name).y);
      document.getElementById('lDiam').click(); await wait(60); T.render();
      const t = (T.placed.find((q) => q.f.n === name) || {}).text || '';
      ok(t.startsWith(name + ' · ') && / km$/.test(t), `one click adds the diameter ("${t}")`);
      document.getElementById('lName').click(); await wait(60); T.render();
      ok(!T.edits.labels[name], 'and "The IAU name" puts it back');
      document.getElementById('infoClose').click(); await wait(300);
    },

    // a drawing copied: Duplicate (button or ⌘D) puts a copy beside it, ⌘C then ⌘V puts one at the pointer
    async duplicate() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, cx = innerWidth / 2 - 150, cy = innerHeight / 2;
      key('c'); await drag(cx, cy, cx + 40, cy); await wait(60);
      ok(T.edits.shapes.length === n0 + 1, 'a circle to copy');
      const s0 = T.edits.shapes[n0];
      document.getElementById('aLabel').value = s0.label = 'copy me'; s0.colour = '#fedcba';
      document.getElementById('aDup').click(); await wait(60);
      const s1 = T.edits.shapes[n0 + 1];
      ok(!!s1 && s1.r === s0.r && s1.label === 'copy me' && s1.colour === '#fedcba', 'Duplicate makes the same circle, with its label and colour');
      ok(!!s1 && s1.cx > s0.cx && s1.cy > s0.cy, 'beside the original, not on top of it');
      ok(!document.getElementById('annot').hidden, 'and opens the copy to edit');
      key('d', { metaKey: true }); await wait(60);
      ok(T.edits.shapes.length === n0 + 3, '⌘D duplicates too');
      key('c', { metaKey: true }); await wait(60);
      ev('pointermove', cx - 80, cy + 120); await wait(30);
      key('v', { metaKey: true }); await wait(60);
      const s3 = T.edits.shapes[n0 + 3], [ix, iy] = [T.view.x + (cx - 80 - innerWidth / 2) / T.view.s, T.view.y + (cy + 120 - innerHeight / 2) / T.view.s];
      ok(!!s3 && Math.hypot(s3.cx - ix, s3.cy - iy) < 2, '⌘C then ⌘V pastes it where the pointer is');
      for (let i = 0; i < 4; i++) { key('Escape'); key('z', { metaKey: true }); await wait(40); }
      await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes the copies and the circle away again');
    },

    // the arrow keys move the open drawing: one screen pixel, ten with Shift, all of it one undo step
    async nudge() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, cx = innerWidth / 2 - 150, cy = innerHeight / 2;
      key('r'); await drag(cx, cy, cx + 60, cy + 40); await wait(60);
      const s = T.edits.shapes[n0];
      ok(!!s, 'a rectangle to move');
      if (!s) return;
      document.getElementById('aLabel').blur();
      const x0 = s.x0, y0 = s.y0, px = 1 / T.view.s;
      key('ArrowRight'); key('ArrowRight'); key('ArrowDown', { shiftKey: true }); await wait(30);
      ok(Math.abs(s.x0 - x0 - 2 * px) < 1e-6 && Math.abs(s.y0 - y0 - 10 * px) < 1e-6, 'two to the right, ten down with Shift');
      key('ArrowLeft'); key('ArrowUp'); await wait(30);
      ok(Math.abs(s.x0 - x0 - px) < 1e-6 && Math.abs(s.y0 - y0 - 9 * px) < 1e-6, 'and back by one each way');
      key('Escape'); await wait(30);
      const x1 = s.x0, y1 = s.y0;
      key('v'); const [ex, ey] = [(s.x0 - T.view.x) * T.view.s + innerWidth / 2, ((s.y0 + s.y1) / 2 - T.view.y) * T.view.s + innerHeight / 2];
      await click(ex, ey);                       // a click on its left edge opens it again
      ok(!document.getElementById('annot').hidden, 'a click on the rectangle opens it again');
      key('ArrowRight', { shiftKey: true }); key('ArrowRight', { shiftKey: true }); await wait(30);
      key('Escape'); await wait(30);
      ok(Math.abs(s.x0 - x1 - 20 * px) < 1e-6, 'nudged 20 px');
      key('z', { metaKey: true }); await wait(60);
      const t = T.edits.shapes[n0];
      ok(!!t && Math.abs(t.x0 - x1) < 1e-6 && Math.abs(t.y0 - y1) < 1e-6, 'one undo puts back both nudges');
      key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'and the next takes the rectangle away');
      key('v');
    },

    // several drawings at once: Alt-click or Alt-drag picks them; they move, recolour, copy and go together
    async shapepicks() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, cy = innerHeight / 2, xs = [innerWidth / 2 - 260, innerWidth / 2 - 140];
      for (const x of xs) { key('c'); await drag(x, cy, x + 30, cy); await wait(40); key('Escape'); await wait(30); }
      key('v');
      ok(T.edits.shapes.length === n0 + 2, 'two circles to pick');
      const [a, b] = T.edits.shapes.slice(n0), alt = { altKey: true };
      const altClick = async (x, y) => { ev('pointerdown', x, y, alt); ev('pointerup', x, y, alt); await wait(60); T.render(); };
      await altClick(xs[0] + 30, cy); await altClick(xs[1] + 30, cy);    // on each circle's rim
      const bar = document.getElementById('picks');
      ok(T.shapePicks.size === 2 && !bar.hidden && /2 drawings/.test(bar.textContent), `Alt-click on their outlines picks both ("${bar.querySelector('.what').textContent}")`);
      const ax = a.cx, bx = b.cx;
      await drag(xs[0] + 30, cy, xs[0] + 30, cy + 50);
      ok(Math.abs(a.cy - b.cy) < 1e-6 && a.cy > cy && Math.abs(a.cx - ax) < 2 && Math.abs(b.cx - bx) < 2, 'dragging one moves both');
      const ay = a.cy;
      key('ArrowUp', { shiftKey: true }); key('ArrowUp', { shiftKey: true }); await wait(30);
      ok(Math.abs(a.cy - (ay - 20 / T.view.s)) < 1e-6 && Math.abs(b.cy - a.cy) < 1e-6, 'the arrow keys move both');
      const inp = bar.querySelector('.own input'); inp.value = '#0a0b0c';
      inp.dispatchEvent(new Event('input', { bubbles: true })); inp.dispatchEvent(new Event('change', { bubbles: true })); await wait(40);
      ok(a.colour === '#0a0b0c' && b.colour === '#0a0b0c', 'one colour for both');
      key('d', { metaKey: true }); await wait(60);
      ok(T.edits.shapes.length === n0 + 4 && T.shapePicks.size === 2 && !T.shapePicks.has(a), '⌘D copies both, and picks the copies');
      key('Delete'); await wait(60);
      ok(T.edits.shapes.length === n0 + 2 && T.shapePicks.size === 0 && bar.hidden, 'Delete deletes the picked copies, in one step');
      key('z', { metaKey: true }); await wait(60);
      ok(T.edits.shapes.length === n0 + 4, 'one undo brings both copies back');
      ev('pointerdown', 5, 5, alt);
      for (let i = 1; i <= 6; i++) { ev('pointermove', 5 + (innerWidth - 10) * i / 6, 5 + (innerHeight - 10) * i / 6, alt); await wait(20); }
      ev('pointerup', innerWidth - 5, innerHeight - 5, alt); await wait(60);
      ok(T.shapePicks.size === n0 + 4, `an Alt-drag over everything picks every drawing (${T.shapePicks.size})`);
      document.getElementById('pDel').click(); await wait(60);
      ok(T.edits.shapes.length === 0 && T.picks.size > 0, 'Delete drawings leaves the picked names picked');
      key('Escape'); await wait(400);
      ok(T.edits.shapes.length === 0 && T.picks.size === 0, 'and the journey leaves no drawings behind');
    },

    // a closed drawing can be filled, and any drawing made fainter
    async fill() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, cx = innerWidth / 2 - 150, cy = innerHeight / 2;
      key('e'); await drag(cx, cy, cx + 80, cy + 50); await wait(60);
      const s = T.edits.shapes[n0], fillBox = document.getElementById('aFill'), op = document.getElementById('aOp');
      ok(!!s && !!fillBox && !!op, 'an ellipse\'s editor offers Filled and Opacity');
      if (!s || !fillBox || !op) return;
      const fills = [], P = CanvasRenderingContext2D.prototype, fill0 = P.fill;
      P.fill = function () { fills.push({ style: String(this.fillStyle), a: this.globalAlpha }); return fill0.apply(this, arguments); };
      try {
        fillBox.checked = true; fillBox.dispatchEvent(new Event('change', { bubbles: true }));
        op.value = '0.5'; op.dispatchEvent(new Event('input', { bubbles: true }));
        fills.length = 0; T.render();
        ok(s.fill === true && s.opacity === 0.5, 'the ellipse keeps both');
        ok(fills.some((f) => f.style === s.colour && Math.abs(f.a - 0.125) < 1e-6), `its inside is painted at a quarter of half (${fills.map((f) => f.a).join(', ')})`);
      } finally { P.fill = fill0; }
      key('a'); await drag(cx, cy + 120, cx + 80, cy + 150); await wait(60);
      ok(!document.getElementById('aFill') && !!document.getElementById('aOp'), 'an arrow has Opacity but nothing to fill');
      key('Escape'); key('z', { metaKey: true }); key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes both away');
      key('v');
    },

    // a pin marks a spot with a click; it keeps its place with no label, takes a name from nearby, and moves
    async pin() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, x = innerWidth / 2 - 150, y = innerHeight / 2;
      key('p'); await click(x, y);
      const s = T.edits.shapes[n0];
      ok(!!s && s.kind === 'pin' && !document.getElementById('annot').hidden, 'P, then a click, places a pin and opens it');
      if (!s) return;
      const chip = document.querySelector('#annot .chip');
      ok(!!chip, 'the names nearby are offered as its label');
      if (chip) chip.click();
      key('Escape'); await wait(60);
      ok(T.edits.shapes[n0] === s && s.label === (chip ? chip.dataset.n : ''), `it keeps its label (${s.label})`);
      key('v'); const x0 = s.x;
      await drag(x, y, x + 40, y); await wait(60);
      ok(Math.abs(s.x - x0 - 40 / T.view.s) < 1, 'dragging the pin moves it');
      key('p'); await click(x, y + 80); key('Escape'); await wait(60);
      ok(T.edits.shapes.length === n0 + 2 && T.edits.shapes[n0 + 1].kind === 'pin', 'a pin with no label is kept, unlike an empty text');
      for (let i = 0; i < 4; i++) { key('z', { metaKey: true }); await wait(40); }
      await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes both pins away');
      key('v');
    },

    // what a drawing measures on the Moon: in its editor, on the picture when asked; an open outline is a path
    async kmsize() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, G = window.ATLAS.geometry, sx = (x) => (x - T.view.x) * T.view.s + innerWidth / 2, sy = (y) => (y - T.view.y) * T.view.s + innerHeight / 2;
      const cx = sx(G.t[0]), cy = sy(G.t[1]), r = 40;
      key('c'); await drag(cx, cy, cx + r, cy); await wait(60);
      const c = T.edits.shapes[n0], v = document.getElementById('aSizeV');
      ok(!!c && !!v && / km across · [\d ]+ km²$/.test(v.textContent), `a circle's editor says its size ("${v ? v.textContent : 'none'}")`);
      if (!c) return;
      const want = 2 * c.r * window.ATLAS.km_per_px, got = parseFloat(v.textContent.replace(/ (?=\d)/g, ''));
      ok(Math.abs(got / want - 1) < 0.02, `about twice its radius in km near the middle (${got} for ${want.toFixed(1)})`);
      ok(true, 'viewer size ' + JSON.stringify({ shape: { kind: 'circle', cx: c.cx, cy: c.cy, r: c.r }, text: T.sizeText(c) }));
      const texts = [], P = CanvasRenderingContext2D.prototype, ft0 = P.fillText;
      P.fillText = function (t) { texts.push(String(t)); return ft0.apply(this, arguments); };
      try {
        const box = document.getElementById('aShowSize'); box.checked = true; box.dispatchEvent(new Event('change', { bubbles: true }));
        texts.length = 0; T.render();
        ok(c.showSize === true && texts.includes(T.sizeText(c)), 'Show it on the picture draws the size under the circle');
      } finally { P.fillText = ft0; }
      key('Escape'); await wait(30);
      key('o'); await click(cx + 80, cy); await click(cx + 160, cy); await click(cx + 160, cy + 60); key('Enter'); await wait(60);
      const o = T.edits.shapes[n0 + 1];
      ok(!!o && o.closed && /km around · [\d ]+ km²$/.test(document.getElementById('aSizeV').textContent), 'a closed outline: around, and its area');
      const cl = document.getElementById('aClosed'); cl.checked = false; cl.dispatchEvent(new Event('change', { bubbles: true })); await wait(30);
      ok(o && !o.closed && /^[\d .]+ km long$/.test(document.getElementById('aSizeV').textContent), `Closed off: a path, its length ("${document.getElementById('aSizeV').textContent}")`);
      key('Escape'); key('z', { metaKey: true }); key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes both away');
      key('v');
    },

    // a measurement marked as a shadow gives the height that casts it (the photo has a capture time)
    async shadow() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, G = window.ATLAS.geometry;
      const cx = (G.t[0] - T.view.x) * T.view.s + innerWidth / 2, cy = (G.t[1] - T.view.y) * T.view.s + innerHeight / 2;
      ok(!!window.ATLAS.sun, 'the page knows where the Sun was');
      key('m'); await click(cx - 30, cy); await click(cx + 30, cy); key('v'); await wait(60);
      const m = T.edits.shapes[n0];
      await click(cx, cy); await wait(60);                      // on the line: opens it
      const box = document.getElementById('aShadow');
      ok(!!m && !!box && !box.disabled, 'its editor offers "It is a shadow"');
      if (!m || !box) return;
      box.checked = true; box.dispatchEvent(new Event('change', { bubbles: true })); await wait(30); T.render();
      const t = document.getElementById('aMeasV').textContent, hs = T.shadowHeight(m);
      ok(m.shadow === true && !!hs && /^≈ [\d ]+ m high · shadow /.test(t), `it says the height ("${t}", Sun ${hs ? hs.elev.toFixed(1) : '?'}°)`);
      ok(true, 'viewer height ' + JSON.stringify({ shape: { kind: 'measure', a: m.a, b: m.b }, text: t }));
      key('Escape'); key('z', { metaKey: true }); key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes it away');
    },

    // heights along a measurement, from the LOLA elevation model on this computer
    async profile() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, G = window.ATLAS.geometry;
      const cx = (G.t[0] - T.view.x) * T.view.s + innerWidth / 2, cy = (G.t[1] - T.view.y) * T.view.s + innerHeight / 2;
      key('m'); await click(cx - 60, cy); await click(cx + 60, cy); key('v'); await wait(60);
      await click(cx, cy); await wait(60);
      const btn = document.getElementById('aProf');
      ok(!!btn, 'a measurement\'s editor offers its elevation profile');
      if (btn) btn.click();
      for (let i = 0; i < 50 && !document.querySelector('#aProfV svg'); i++) await wait(100);
      const v = document.getElementById('aProfV');
      ok(!!v && !!v.querySelector('svg polyline') && /from lowest to highest/.test(v.textContent), `the chart is drawn ("${v ? v.textContent.replace(/\s+/g, ' ').trim().slice(0, 60) : ''}")`);
      key('Escape'); key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes it away');
    },

    // the export's title: typed in the export dialog, kept with the photo, greyed out without the info block
    async title() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      document.getElementById('exportBtn').click(); await wait(100);
      const t = document.getElementById('xTitle'), info = document.getElementById('xInfo');
      ok(!!t, 'the export dialog has a title field');
      if (!t) return;
      t.value = '  Moon  from the garden '; t.dispatchEvent(new Event('input', { bubbles: true })); await wait(500);
      ok(T.edits.title === 'Moon from the garden', `it is kept with the photo ("${T.edits.title}")`);
      const saved = await fetch('/edits').then((r) => r.json());
      ok(saved.title === 'Moon from the garden', 'and saved in the sidecar, for the command line too');
      info.checked = false; info.dispatchEvent(new Event('change', { bubbles: true }));
      ok(t.disabled, 'no info block: no title to give');
      info.checked = true; info.dispatchEvent(new Event('change', { bubbles: true }));
      t.value = ''; t.dispatchEvent(new Event('input', { bubbles: true })); await wait(500);
      ok(!('title' in T.edits) && !('title' in await fetch('/edits').then((r) => r.json())), 'emptied, it is gone again');
      key('Escape'); await wait(60);
    },

    // a mare's real outline: clicking its name draws it (from the LROC mare map), not a small circle
    async mare() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      await Promise.race([document.fonts.ready, wait(5000)]); await wait(300); key('v'); T.render();
      const outl = window.ATLAS.outlines || {};
      ok(Object.keys(outl).length > 5, `the page has the maria's outlines (${Object.keys(outl).length})`);
      const p = T.placed.find((q) => q.f.c === 'area' && outl[q.f.n] && q.x > 150 && q.x < innerWidth - 450 && q.y > 120 && q.y < innerHeight - 150);
      ok(!!p, 'a mare name with an outline to click');
      if (!p) return;
      let n = 0; const P = CanvasRenderingContext2D.prototype, lt0 = P.lineTo;
      P.lineTo = function () { n++; return lt0.apply(this, arguments); };
      try {
        T.render(); const before = n;
        await click(p.x, p.y); n = 0; T.render();
        const pts = outl[p.f.n].reduce((a, r) => a + r.length, 0);
        ok(n - before >= pts - outl[p.f.n].length - 2, `${p.f.n} selected: its outline is drawn (${pts} points)`);
      } finally { P.lineTo = lt0; }
      document.getElementById('infoClose').click(); await wait(60);
    },

    // the export preview shows the info block, and the turn of North up with its larger canvas
    async preview() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const texts = [], P = CanvasRenderingContext2D.prototype, ft0 = P.fillText;
      P.fillText = function (t) { texts.push(String(t)); return ft0.apply(this, arguments); };
      try {
        document.getElementById('exportBtn').click(); await wait(300);
        const cv = document.getElementById('xPrev'), info = document.getElementById('xInfo'), north = document.getElementById('xNorth');
        info.checked = true; info.dispatchEvent(new Event('input', { bubbles: true })); await wait(300);
        ok(texts.some((t) => / km\/px$/.test(t)) && texts.includes('N') && texts.includes('E'), 'with the info block on, the preview draws it: scale, N and E');
        const w0 = cv.width, h0 = cv.height;
        texts.length = 0;
        north.checked = true; north.dispatchEvent(new Event('input', { bubbles: true })); await wait(300);
        const cap = cv.parentNode.querySelector('span').textContent;
        ok(/turned/.test(cap), `North up: the preview says it is turned ("${cap}")`);
        ok(cv.width !== w0 || cv.height !== h0, `and its shape follows the turn (${w0}×${h0} then ${cv.width}×${cv.height})`);
        ok(texts.some((t) => / km\/px$/.test(t)), 'the info block is drawn on the turned picture too');
        north.checked = false; north.dispatchEvent(new Event('input', { bubbles: true })); await wait(300);
        ok(cv.width === w0 && cv.height === h0, 'unticked, it is back as it was');
      } finally { P.fillText = ft0; }
      key('Escape'); await wait(60);
    },

    // how the photo was positioned: a chip with the matches and their rms, details on a click
    async fitchip() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const chip = document.getElementById('fitchip'), q = window.ATLAS.quality || {};
      ok(!chip.hidden && chip.textContent.includes(String(q.matches)), `the status bar says how it was positioned ("${chip.textContent.trim()}")`);
      chip.click(); await wait(60);
      const pop = document.getElementById('fitPop');
      ok(!pop.hidden && /patches of terrain|placed from landmarks/.test(pop.textContent), 'a click explains it');
      key('Escape'); await wait(60);
      ok(pop.hidden, 'Escape closes it');
    },

    // the keyboard alone: names and drawings on the canvas, drawing without a pointer, the list of keys
    async keyboard() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      key('v'); T.render();
      const sr = document.getElementById('srstatus');
      key('n'); await wait(60);
      const card = document.getElementById('info'), first = card.querySelector('h2') && card.querySelector('h2').textContent;
      ok(!card.hidden && !!first && sr.textContent.startsWith(first), `N opens the card of a name on screen, and says it ("${sr.textContent}")`);
      key('n'); await wait(60);
      const second = card.querySelector('h2').textContent;
      ok(second !== first, `N again: the next one (${second})`);
      key('N', { shiftKey: true }); await wait(60);
      ok(card.querySelector('h2').textContent === first, 'Shift+N: back to the first');
      key('Escape'); await wait(30);
      const n0 = T.edits.shapes.length;
      key('c'); key('Enter'); await wait(60);
      const s = T.edits.shapes[n0];
      ok(!!s && s.kind === 'circle' && Math.abs(s.cx - T.view.x) < 1 && !document.getElementById('annot').hidden,
         'C then Enter: a circle in the middle of the view, open to edit');
      document.getElementById('aLabel').blur(); key('ArrowRight', { shiftKey: true }); await wait(30);
      ok(s && s.cx > T.view.x + 5 / T.view.s, 'the arrow keys move it');
      key('Escape'); key('v'); await wait(30);
      key(']'); await wait(60);
      ok(!document.getElementById('annot').hidden && /Circle/.test(sr.textContent), `] opens the drawing ("${sr.textContent}")`);
      key('Escape'); await wait(30);
      key('?'); await wait(60);
      const keys = document.getElementById('keys');
      ok(!keys.hidden && /Next \/ previous name/.test(keys.textContent), '? lists the keys');
      keys.querySelector('.dialog').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(30);
      ok(keys.hidden, 'and Escape closes the list');
      for (let i = 0; i < 3 && T.edits.shapes.length > n0; i++) { key('z', { metaKey: true }); await wait(60); }
      await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes the circle away');
    },

    // no capture time: the shadow choice is there, but says why it cannot be used
    async noshadow() {
      for (let i = 0; i < 60 && T.placed.length === 0; i++) await wait(200);
      const n0 = T.edits.shapes.length, G = window.ATLAS.geometry;
      const cx = (G.t[0] - T.view.x) * T.view.s + innerWidth / 2, cy = (G.t[1] - T.view.y) * T.view.s + innerHeight / 2;
      key('m'); await click(cx - 30, cy); await click(cx + 30, cy); key('v'); await wait(60);
      await click(cx, cy); await wait(60);
      const box = document.getElementById('aShadow');
      ok(!!box && box.disabled, 'with no capture time the shadow choice is greyed out');
      ok(/needs the capture time/i.test(document.getElementById('annot').textContent), 'and it says it needs the capture time');
      key('Escape'); key('z', { metaKey: true }); await wait(300);
      ok(T.edits.shapes.length === n0, 'undo takes it away');
    },

    // feature knowledge (lunaratlas/knowledge): the card's Explore action and indicators, the side panel's order,
    // sources and mission views, a landing site, an ID the snapshot lacks, hostile data, a late answer, and the
    // loading, error, offline and closed-elsewhere states. Uses the real bundle through the real route; the hostile,
    // late and failing answers are stood in for by wrapping fetch for IDs the bundle does not have.
    async knowledge() {
      const K = T.knowledge, FE = window.ATLAS.features, byK = (k) => FE.find((f) => f.k === k);
      const $id = (id) => document.getElementById(id), panel = $id('kpanel');
      const sid = encodeURIComponent(window.ATLAS.tiles_v);
      const direct = async (id) => (await fetch(`/knowledge/feature/${id}?sid=${sid}`)).json();
      const chips = () => ($id('infoKn') || { textContent: '' }).textContent;
      const body = () => $id('kpBody'), stateText = () => $id('kpState').textContent;
      const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
      const day = (s) => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(s); return m ? `${+m[3]} ${MON[+m[2] - 1]} ${m[1]}` : s; };
      const km = (d) => `${d >= 100 ? d.toFixed(0) : d.toFixed(1)} km`;
      const dd = (root, label) => { const dt = [...root.querySelectorAll('dt')].find((x) => x.textContent === label); return dt ? dt.nextElementSibling.textContent : null; };
      const realFetch = window.fetch;
      const fake = {};                                        // IAU ID -> a function giving the stand-in answer
      window.fetch = (u, ...rest) => {
        const m = /\/knowledge\/feature\/(\d+)/.exec(String(u));
        return m && fake[m[1]] ? fake[m[1]]() : realFetch(u, ...rest);
      };
      const json = (o, status = 200) => Promise.resolve(new Response(JSON.stringify(o), { status, headers: { 'Content-Type': 'application/json' } }));
      try {
        ok(K.knId('1296') === 1296 && ['', '0', '12a', '²', ' 12', '1.5', '1234567890', null, 1296].every((k) => K.knId(k) === null),
           'only a non-empty, all-digit k names an IAU ID');

        // Copernicus: the full article and curated images
        const cop = byK('1296');
        ok(!!cop, 'Copernicus (IAU 1296) is on the page');
        T.select(cop);
        ok(!!$id('infoExplore'), 'its card has an "Explore feature" action');
        ok(chips() === '', 'no indicator before its record has been fetched (/data.json has none)');
        ok(await until(() => K.state === 'ok'), `its record arrives (${K.state})`);
        ok(/Researched article/.test(chips()) && /mission view/.test(chips()), `the card shows the article and mission-view indicators (${chips()})`);
        const rec = await direct(1296), v = rec.facts.values;
        ok(dd($id('info'), 'Diameter') === km(cop.d), `the compact card keeps the app's own diameter (${dd($id('info'), 'Diameter')})`);
        const before = { s: T.view.s, x: T.view.x, y: T.view.y };
        $id('infoExplore').click(); await wait(60);
        ok(!panel.hidden, 'Explore feature opens the panel');
        ok(document.activeElement === $id('kpTitle') && $id('kpTitle').textContent === v.name, 'focus moves to the panel title, the feature name');
        ok($id('infoExplore').getAttribute('aria-expanded') === 'true' && panel.getAttribute('aria-labelledby') === 'kpTitle', 'the button and the panel say so to a screen reader');
        ok(T.view.s === before.s && T.view.x === before.x && T.view.y === before.y, 'the photo stays where it was');
        const heads = [...body().querySelectorAll('h3')].map((h) => h.textContent);
        ok(heads.slice(0, 6).join('|') === 'Official facts|Overview|Geology|History|Did you know?|Mission views', `Gazetteer facts first, then the article in order (${heads.join(', ')})`);
        const factsSec = body().querySelector('section');
        ok(dd(factsSec, 'Diameter') === km(v.diameter_km), `the panel gives the snapshot's diameter (${dd(factsSec, 'Diameter')})`);
        ok(factsSec.textContent.includes(`knowledge snapshot of ${day(rec.facts.snapshot)}`), 'and names the snapshot date');
        const factLink = factsSec.querySelector('a');
        ok(factLink && factLink.href === rec.facts.source.url && factsSec.textContent.includes(rec.facts.source.publisher), 'the facts have their Gazetteer source link and publisher');
        const differs = Math.abs(v.diameter_km - cop.d) > 0.006;
        ok(!!factsSec.querySelector('.note') === differs, differs ? 'where the app list differs, a note says which values and names both dates' : 'no difference note where the two lists agree');
        if (differs) ok(factsSec.querySelector('.note').textContent.includes(km(cop.d)), 'the note gives the app list’s own value');
        const claims = [...body().querySelectorAll('li.claim')];
        const want = ['overview', 'geology', 'history', 'did_you_know'].flatMap((s) => rec.article.sections[s]);
        ok(claims.length === want.length && claims.every((li, i) => li.querySelector('p').textContent === want[i].text), `every claim, in order (${claims.length} of ${want.length})`);
        ok(claims.every((li, i) => want[i].sources.every((s) => [...li.querySelectorAll('a')].some((a) => a.href === s.url) && li.textContent.includes(s.publisher))),
           'every claim has its source links and publishers');
        const views = [...body().querySelectorAll('li.view')], nc = rec.curated_images.length, nm = rec.location_matches.length;
        ok(views.length === nc + nm && nc > 0, `curated views and location matches listed (${nc} + ${nm})`);
        ok(views.slice(0, nc).every((li, i) => li.querySelector('b').textContent === rec.curated_images[i].title), 'curated views first');
        const near = [...body().querySelectorAll('h4')].find((h) => h.textContent === 'Nearby LROC observations');
        ok(!!near && /not portraits/.test(near.nextElementSibling.textContent) && /footprint/.test(near.nextElementSibling.textContent), 'then "Nearby LROC observations", explained as location matches in a footprint');
        ok(views.slice(nc).every((li) => /Location match/.test(li.textContent)), 'each one labelled a location match');
        ok(views.every((li) => li.textContent.includes('Owner/reuse rights unverified') && /Credit: \S/.test(li.textContent) && li.querySelector('a[href^="https://"]')),
           'every view: credit, "Owner/reuse rights unverified" and a source link');
        const all = [...rec.curated_images, ...rec.location_matches];
        ok(views.every((li, i) => li.textContent.includes(all[i].mission) && (all[i].date_precision === 'year' ? li.textContent.includes(`${all[i].acquired_on.slice(0, 4)} (year only)`) : li.textContent.includes(day(all[i].acquired_on)))),
           'every view: mission and date at its precision');
        const obs = rec.curated_images.filter((c) => c.observation_url);
        ok(obs.every((c) => [...body().querySelectorAll('a')].some((a) => a.href === c.observation_url)), `observation links (${obs.length})`);
        ok(panel.querySelectorAll('img').length === 0, 'no image previews');
        ok([...panel.querySelectorAll('a')].every((a) => a.protocol === 'https:' && a.target === '_blank' && /noopener/.test(a.rel)), 'every link is https and opens outside the app');
        ok(await until(() => K.about), 'the bundle version and dates come from /knowledge/about');
        const about = body().querySelector('section.about');
        ok(about && about.textContent.includes(K.about.bundle_version) && about.textContent.includes(day(K.about.catalogue_snapshot)), 'About this data: snapshot date and bundle version');
        ok(about.textContent.includes(window.ATLAS.names_date ? day(window.ATLAS.names_date) : 'not on this computer yet'), 'next to the app’s own IAU names date');
        $id('kpTitle').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(30);
        ok(panel.hidden && document.activeElement === $id('infoExplore') && !$id('info').hidden, 'Escape closes the panel, back to the card’s button');

        // only Gazetteer facts
        const ald = byK('172');
        T.select(ald); await until(() => K.state === 'ok' && K.id === 172);
        ok(chips() === '', `a facts-only feature has no indicator (${chips()})`);
        key('k'); await wait(60);
        ok(!panel.hidden && $id('kpTitle').textContent === 'Aldrin', 'K opens the panel for the selected feature');
        ok(body().querySelectorAll('li.claim').length === 0 && [...body().querySelectorAll('.none')].filter((p) => p.textContent === 'No researched entry yet').length === 5,
           'each article section and the curated views say "No researched entry yet"');
        ok(body().querySelector('section').querySelector('a') !== null, 'its official facts are still cited');

        // only location matches
        const abe = byK('16'), recA = await direct(16);
        T.select(abe); await until(() => K.state === 'ok' && K.id === 16);
        ok(/LROC location match/.test(chips()) && !/mission view|Researched/.test(chips()), `location matches only: one indicator (${chips()})`);
        ok($id('kpTitle').textContent === 'Abetti', 'the open panel follows the selection');
        ok(body().querySelectorAll('li.view').length === recA.location_matches.length && recA.location_matches.length > 0, 'its location matches are listed');

        // a landing site: no ID, no knowledge, nothing fetched
        let asked = 0; const counting = window.fetch;
        window.fetch = (u, ...r) => { if (/\/knowledge\//.test(String(u))) asked++; return counting(u, ...r); };
        const site = FE.find((f) => f.c === 'landing');
        ok(!!site && site.k === '', 'a landing site has an empty k');
        T.select(site); await wait(100); key('k'); await wait(100);
        ok(!$id('infoExplore') && !$id('infoKn') && panel.hidden && K.state === 'none', 'its card has no knowledge and the panel closes');
        ok(asked === 0, 'and nothing is fetched for it');
        window.fetch = counting;

        // an ID the snapshot lacks (a newer Gazetteer in the app's own cache)
        const newer = { ...cop, k: '999999999', n: 'Newer Crater', o: 'Someone new.' };
        T.select(newer); await until(() => K.state === 'missing');
        ok(/Not in the knowledge snapshot/.test(chips()), 'its card says the snapshot has no entry');
        key('k'); await wait(60);
        ok(stateText().includes('Knowledge snapshot has no entry'), 'the panel says "Knowledge snapshot has no entry"');
        ok(dd(body(), 'Name') === 'Newer Crater' && dd(body(), 'Named after') === 'Someone new.' && body().querySelector('a').href === 'https://planetarynames.wr.usgs.gov/Feature/999999999',
           'and shows the app’s own facts and Gazetteer link');
        ok(!/Overview|Mission views/.test(body().textContent), 'nothing else is made up for it');

        // hostile data: HTML and script-like URLs are shown as text, never run or linked
        window.__pwned = 0;
        const evil = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>';
        fake['424242'] = () => json({ iau_id: 424242, status: 'ok', snapshot: rec.snapshot,
          facts: { values: { ...v, name: evil }, refs: {}, snapshot: rec.facts.snapshot, source: { publisher: evil, title: evil, url: 'javascript:window.__pwned=1' } },
          article: { reviewed_on: '2026-11-29', sections: { overview: [{ id: 'c424242-ov-1', text: evil, sources: [{ publisher: 'P', title: 'T', url: 'https://example.org/"><img src=x onerror=window.__pwned=1>' }, { publisher: 'P2', title: 'Plain http', url: 'http://example.org/' }] }], geology: [], history: [], did_you_know: [] } },
          curated_images: [{ id: 'i424242-1', kind: 'curated', title: evil, mission: evil, acquired_on: '1972', date_precision: 'year', credit_line: evil, rights_status: 'unverified', view_note: evil,
                             image_url: 'https://example.org/x.png', source: { title: evil, url: 'data:text/html,<script>window.__pwned=1</script>' } }],
          location_matches: [] });
        T.select({ ...cop, k: '424242', n: 'Hostile' }); await until(() => K.state === 'ok' && K.id === 424242);
        await wait(200);
        ok(panel.querySelectorAll('img, script, iframe, object, embed').length === 0, 'no element is made from the data');
        ok($id('kpTitle').textContent === evil && body().querySelector('li.claim p').textContent === evil, 'the text is shown as it is, as text');
        ok([...panel.querySelectorAll('a')].every((a) => a.protocol === 'https:'), 'only https addresses become links');
        // the https address with quotes and angle brackets too: a link follows the one rule the fact cards and the bundle have
        ok((body().textContent.match(/\(no secure link\)/g) || []).length === 4, 'javascript:, data:, http and malformed https addresses are shown unlinked');
        ok(window.__pwned === 0, 'nothing in the data ran');

        // a late answer for an earlier selection is ignored
        let releaseA, lateArrived = false;
        fake['515151'] = () => new Promise((res) => { releaseA = () => { lateArrived = true; res(json({ iau_id: 515151, status: 'missing', snapshot: rec.snapshot }).then((r) => r)); }; });
        fake['525252'] = () => json({ iau_id: 525252, status: 'missing', snapshot: rec.snapshot });
        T.select({ ...cop, k: '515151', n: 'Slow' }); await wait(50);
        ok(K.state === 'loading' && stateText().includes('Loading') && body().getAttribute('aria-busy') === 'true', 'while it loads, the panel says so');
        T.select({ ...cop, k: '525252', n: 'Quick' }); await until(() => K.state === 'missing' && K.id === 525252);
        releaseA(); await wait(200);
        ok(lateArrived && K.id === 525252 && $id('kpTitle').textContent === 'Quick' && dd(body(), 'Name') === 'Quick', 'the late answer for the earlier selection changes nothing');

        // the server cannot be reached, then can again
        fake['535353'] = () => Promise.reject(new TypeError('Failed to fetch'));
        T.select({ ...cop, k: '535353', n: 'Unreachable' }); await until(() => K.state === 'error');
        ok(/Could not load/.test(stateText()) && !!$id('kpState').querySelector('button'), `an error says so, with a way to try again (${stateText().slice(0, 60)})`);
        fake['535353'] = () => json({ iau_id: 535353, status: 'missing', snapshot: rec.snapshot });
        $id('kpState').querySelector('button').click(); await until(() => K.state === 'missing');
        ok(K.state === 'missing' && /no entry/.test(stateText()), 'and Try again loads it');

        // offline: what is stored still shows; the panel says the source links need the internet
        Object.defineProperty(navigator, 'onLine', { configurable: true, get: () => false });   // over the prototype's
        dispatchEvent(new Event('offline')); await wait(60);
        ok(/offline/.test(stateText()) && body().querySelector('section'), 'offline: the stored entry stays, with a note about the links');
        delete navigator.onLine;
        dispatchEvent(new Event('online')); await wait(60);
        ok(!/offline/.test(stateText()), 'and the note goes when the computer is back online');

        // the image was closed in another window
        fake['545454'] = () => json({ error: 'this image is no longer open here', gone: true }, 409);
        T.select({ ...cop, k: '545454', n: 'Gone' }); await until(() => K.state === 'gone');
        ok(/closed in another window/.test(stateText()), 'a closed image says so');
      } finally {
        window.fetch = realFetch;
        if (!panel.hidden) document.getElementById('kpClose').click();
        T.select(null); await wait(30);
      }
      ok(panel.hidden && T.edits.shapes.length === 0, 'the panel is closed again and no edit was made');
    },

    // the bundle is damaged (the test's server points at a broken copy): only the knowledge panel is off
    async kunavailable() {
      const K = T.knowledge, $id = (id) => document.getElementById(id), panel = $id('kpanel');
      const cop = window.ATLAS.features.find((f) => f.k === '1296');
      T.select(cop);
      ok(await until(() => K.state === 'unavailable'), `the knowledge route answers 503 (${K.state})`);
      ok(/Feature knowledge unavailable/.test($id('infoKn').textContent), 'the card says the knowledge is unavailable');
      $id('infoExplore').click(); await wait(60);
      const msg = $id('kpState').textContent;
      ok(!panel.hidden && /unavailable/.test(msg) && /still work/.test(msg) && /damaged|missing|match/.test(msg), `the panel gives the reason (${msg.slice(0, 120)})`);
      ok($id('kpBody').children.length === 0, 'and shows nothing else');
      $id('kpClose').click(); T.select(null); await wait(30);
      ok(T.placed.length > 0, 'the photo and its names still work');
      const r = await fetch('/edits');
      ok(r.ok, 'and the edits can still be read');
    },

    // fact cards (edits.knowledge_cards): "Add to photo" on an official fact and on claims, On photo (drag, resize,
    // pointer) and Next to photo (an ordered list), the card editor, undo/redo of each, and what is saved. Every card
    // it adds is removed again, so the sidecar ends with none.
    async cards() {
      const K = T.knowledge, KC = T.cards, $id = (id) => document.getElementById(id);
      const undoKey = async () => { key('z', { metaKey: true }); await wait(80); }, redoKey = async () => { key('z', { metaKey: true, shiftKey: true }); await wait(80); };
      const saved = async () => { await wait(700); return (await fetch('/edits')).json(); };
      const cop = window.ATLAS.features.find((f) => f.k === '1296');
      const rec = await (await fetch(`/knowledge/feature/1296?sid=${encodeURIComponent(window.ATLAS.tiles_v)}`)).json();
      const n0 = KC.list.length, shapes0 = T.edits.shapes.length;
      try {
        T.select(cop); await until(() => K.state === 'ok' && K.id === 1296);
        $id('infoExplore').click(); await wait(60);
        const factsSec = $id('kpBody').querySelector('section');
        const dt = [...factsSec.querySelectorAll('dt')].find((x) => x.textContent === 'Diameter');
        const cell = dt.nextElementSibling.nextElementSibling;
        ok(dt.nextElementSibling.textContent !== '' && cell.classList.contains('kaddcell') && cell.querySelector('.kaddbtn'), 'each official fact has an "Add to photo" control, beside its value');
        ok($id('kpBody').querySelectorAll('li.claim .kaddbtn').length === $id('kpBody').querySelectorAll('li.claim').length, 'and so does each researched claim');
        cell.querySelector('.kaddbtn').click(); await wait(30);
        const choice = cell.querySelector('.kaddchoice');
        ok(!choice.hidden && cell.querySelector('.kaddbtn').getAttribute('aria-expanded') === 'true' && [...choice.querySelectorAll('button')].map((b) => b.textContent).join('|') === 'On photo|Next to photo',
           'it offers On photo and Next to photo');
        [...choice.querySelectorAll('button')].find((b) => b.textContent === 'On photo').click(); await wait(120);
        const a = KC.list.at(-1);
        ok(KC.list.length === n0 + 1 && a.placement === 'photo' && a.ref === 'iau:1296:diameter_km' && a.iau_id === 1296, `an On photo card for the IAU fact (${a && a.ref})`);
        ok(a.text === dt.nextElementSibling.textContent && a.value === rec.facts.values.diameter_km && a.snapshot === rec.facts.snapshot,
           `it says what the panel says, from the snapshot, and names the snapshot (${a.text}, ${a.snapshot})`);
        ok(a.sources.length === 1 && a.sources[0].url === rec.facts.source.url && a.sources[0].publisher === rec.facts.source.publisher && a.bundle === rec.snapshot.bundle_version,
           'with a frozen copy of its source and the bundle version');
        ok(a.pointer && Math.abs(a.pointer.x - cop.x) < 1e-6 && Math.abs(a.pointer.y - cop.y) < 1e-6 && Number.isFinite(a.x) && a.w === 280, 'anchored beside the feature, pointing at it');
        ok(KC.editing === a && !$id('cardEd').hidden && /Fact card/.test($id('cardEd').textContent), 'its editor opens');
        T.render();
        const L = KC.layout(a), lines = (tone) => L.groups.filter((g) => g.tone === tone).flatMap((g) => g.lines);
        ok(lines('head').join(' ') === `${a.feature} · Diameter` && lines('text').join(' ') === a.text, 'the card shows the feature, the fact and its value');
        ok(lines('cite').join(' ').includes(rec.facts.source.publisher) && lines('cite').join(' ').includes('planetarynames.wr.usgs.gov') && /snapshot of/.test(lines('cite').join(' ')),
           'and its citation: publisher, title, snapshot date and source site');
        const edCite = $id('cardEd').querySelector('p.cite'), bare = (t) => t.replace(/\s/g, '');
        ok(edCite && bare(edCite.textContent) === bare(lines('cite').join('')) && edCite.querySelector('a[href^="https://"]'),
           'its editor cites the source as the card and the export print it, the title a link');
        ok(Math.abs(KC.layout({ ...a, placement: 'next', size: 26 }, 1).W - 560) < 1e-6 && KC.layout({ ...a, placement: 'next' }, 1).W === 280,
           'next to the photo a card is as wide as the export makes it for its text size');
        ok(!!KC.box(a.id), 'it is drawn on the photo');
        ok(KC.state(a) === 'current', 'a card just added is current');
        await undoKey();
        ok(KC.list.length === n0 && $id('cardEd').hidden, 'undo takes the card away (and closes its editor)');
        await redoKey();
        const a2 = KC.list.at(-1);
        ok(KC.list.length === n0 + 1 && a2.id === a.id, 'redo brings it back');
        // drag the card: its anchor moves, its pointer stays on the feature
        T.render(); let b = KC.box(a.id);
        const x0 = a2.x, y0 = a2.y, s = T.view.s;
        await drag((b[0] + b[2]) / 2, (b[1] + b[3]) / 2, (b[0] + b[2]) / 2 + 50, (b[1] + b[3]) / 2 + 30);
        const a3 = KC.list.at(-1);
        ok(Math.abs((a3.x - x0) * s - 50) < 3 && Math.abs((a3.y - y0) * s - 30) < 3, `dragged by 50, 30 screen px (${((a3.x - x0) * s).toFixed(1)}, ${((a3.y - y0) * s).toFixed(1)})`);
        ok(Math.abs(a3.pointer.x - cop.x) < 1e-6, 'its pointer stays on the feature');
        // resize by its corner (the editor is open, so the handle is there)
        if (KC.editing !== a3) await click((b[0] + b[2]) / 2 + 50, (b[1] + b[3]) / 2 + 30);
        T.render(); b = KC.box(a.id);
        const w0 = a3.w, fs = (b[2] - b[0]) / w0;
        await drag(b[2], b[3], b[2] + 60, b[3]);
        ok(Math.abs(KC.list.at(-1).w - (w0 + 60 / fs)) < 2, `resized by its corner (${w0} -> ${KC.list.at(-1).w})`);
        // and aim the pointer elsewhere
        const [px, py] = [(a3.pointer.x - T.view.x) * s + innerWidth / 2, (a3.pointer.y - T.view.y) * s + innerHeight / 2];
        await drag(px, py, px - 20, py + 15);
        ok(Math.abs((KC.list.at(-1).pointer.x - cop.x) * s + 20) < 3, 'the pointer can be aimed by its end');
        await undoKey();
        ok(Math.abs(KC.list.at(-1).pointer.x - cop.x) < 1e-6, 'undo puts the pointer back');
        await undoKey();
        ok(KC.list.at(-1).w === w0, 'undo puts the width back');
        await undoKey();
        ok(Math.abs(KC.list.at(-1).x - x0) < 1e-9, 'undo puts the card back where it was');
        await redoKey();
        ok(Math.abs((KC.list.at(-1).x - x0) * s - 50) < 3, 'redo moves it again');
        // two claims Next to photo, then reordered
        const claims = [...$id('kpBody').querySelectorAll('li.claim')];
        const addNext = async (li) => { li.querySelector('.kaddbtn').click(); await wait(20); [...li.querySelectorAll('.kaddchoice button')].find((x) => x.textContent === 'Next to photo').click(); await wait(80); };
        await addNext(claims[0]); await addNext(claims[1]);
        const [c1, c2] = KC.list.slice(-2), want = ['overview', 'geology', 'history', 'did_you_know'].flatMap((k) => rec.article.sections[k]);
        ok(c1.placement === 'next' && c2.placement === 'next' && c1.ref === want[0].id && c2.ref === want[1].id, `two Next to photo cards for the claims (${c1.ref}, ${c2.ref})`);
        ok(c1.text === want[0].text && c1.sources.every((x, i) => x.url === want[0].sources[i].url && x.publisher === want[0].sources[i].publisher) && !('x' in c1),
           'each with its claim’s text and sources, and no place on the photo');
        ok(KC.order.slice(-2).join() === [c1.id, c2.id].join() && KC.nextCards().map((c) => c.id).join() === [c1.id, c2.id].join(), 'listed in the order they were added');
        ok(!$id('cardList').hidden && $id('cardList').querySelectorAll('ol li').length === 2, 'the Layers panel lists them');
        $id('cardList').querySelector(`[data-card="${c2.id}"] [data-move="-1"]`).click(); await wait(60);
        ok(KC.nextCards().map((c) => c.id).join() === [c2.id, c1.id].join(), 'moved up: the order changes');
        await undoKey();
        ok(KC.nextCards().map((c) => c.id).join() === [c1.id, c2.id].join(), 'undo restores the order');
        await redoKey();
        // the editor: placement, pointer, style
        const photo = KC.list.find((c) => c.id === a.id);
        $id('cardList').querySelector(`[data-card="${a.id}"] button[aria-label^="Edit"]`).click(); await wait(60);
        ok(KC.editing && KC.editing.id === a.id, 'Edit in the list opens the card');
        [...$id('cardEd').querySelectorAll('.seg button')].find((x) => x.textContent === 'Light').click(); await wait(40);
        ok(KC.list.find((c) => c.id === a.id).style === 'light', 'the style can be changed');
        const box = $id('cardEd').querySelector('input[type=checkbox]');
        ok(box && box.checked && /Point at Copernicus/.test(box.parentNode.textContent), 'the pointer is optional');
        box.click(); await wait(40);
        ok(!KC.list.find((c) => c.id === a.id).pointer, 'and can be turned off');
        [...$id('cardEd').querySelectorAll('.seg button')].find((x) => x.textContent === 'Next to photo').click(); await wait(40);
        const moved = KC.list.find((c) => c.id === a.id);
        ok(moved.placement === 'next' && !('x' in moved) && KC.nextCards().at(-1).id === a.id, 'On photo becomes Next to photo, at the end of the list');
        await undoKey();
        const back = KC.list.find((c) => c.id === a.id);
        ok(back.placement === 'photo' && Number.isFinite(back.x) && !KC.order.includes(a.id), 'undo puts it back on the photo');
        ok(KC.editing && KC.editing.id === a.id, 'the open editor follows its card through undo');
        key('Escape'); await wait(40);
        ok($id('cardEd').hidden && !KC.editing, 'Escape closes the editor');
        // saved, as the export and a reopened photo will read them
        const e = await saved();
        ok(e.schema === 'lunaratlas.edits/2', `saved under ${e.schema}`);
        const mine = (e.knowledge_cards || []).slice(-3);
        ok(mine.map((c) => c.id).join() === [a.id, c1.id, c2.id].join() && e.knowledge_layout.next_order.slice(-2).join() === [c2.id, c1.id].join(),
           'the sidecar keeps the cards and the Next to photo order');
        ok(Math.abs(mine[0].x - KC.list.find((c) => c.id === a.id).x) < 1e-6 && mine[0].sources[0].url === rec.facts.source.url, 'with the card’s place and its sources');
        const canon = (o) => JSON.stringify(o, (k, v) => (v && typeof v === 'object' && !Array.isArray(v) ? Object.fromEntries(Object.entries(v).sort()) : v));
        const differs = mine.filter((c) => canon(c) !== canon(KC.list.find((x) => x.id === c.id)));
        ok(differs.length === 0, `every card the viewer made is saved field for field (${differs.map((c) => c.id).join(', ') || 'all equal'})`);
        // removed one by one from the list
        for (const id of [a.id, c1.id, c2.id]) { $id('cardList').querySelector(`[data-card="${id}"] button[aria-label^="Remove"]`).click(); await wait(40); }
        ok(KC.list.length === n0, 'Remove takes each card away');
        await undoKey();
        ok(KC.list.length === n0 + 1 && KC.list.at(-1).id === c2.id && KC.order.includes(c2.id), 'undo brings a removed card back, in its list');
        $id('cardList').querySelector(`[data-card="${c2.id}"] button[aria-label^="Remove"]`).click(); await wait(40);
        const e2 = await saved();
        ok((e2.knowledge_cards || []).length === n0 && T.edits.shapes.length === shapes0, 'and the sidecar holds no card of this test');
      } finally {
        if (!$id('kpanel').hidden) $id('kpClose').click();
        key('Escape'); T.select(null); await wait(30);
      }
    },

    // a sidecar saved with cards (tests/test_knowledge.py writes it): they come back where they were, and a card
    // whose claim ID the bundle lacks, or whose official value has since changed, keeps its frozen text and sources
    // and is marked as no longer current. Nothing is changed or saved.
    async cardsload() {
      const KC = T.cards, $id = (id) => document.getElementById(id);
      window.__pwned = 0;
      const byRef = (r) => KC.list.find((c) => c.ref === r);
      ok(KC.list.length === 4, `the saved cards are loaded, and the damaged ones left out (${KC.list.length})`);
      ok(await until(() => KC.status.size >= 4), 'and checked against the knowledge database');
      const changed = byRef('iau:1296:diameter_km'), retired = byRef('c1296-geo-99'), current = byRef('c1296-ov-1'), shown = byRef('iau:1296:name');
      ok(KC.state(changed) === 'stale' && KC.state(retired) === 'stale', 'a revised official value and a claim ID the bundle lacks: no longer current');
      ok(KC.state(current) === 'current' && KC.state(shown) === 'current', 'the others are current');
      ok(retired.text.startsWith('<img') && changed.text === '95.0 km', 'their frozen text is kept as it was saved');
      T.render();
      const tones = (c) => KC.layout(c).groups.map((g) => g.tone);
      ok(tones(changed).includes('stale') && tones(retired).includes('stale') && !tones(shown).includes('stale'), 'the picture marks them “No longer current”');
      ok(!!KC.box(changed.id) && !!KC.box(shown.id) && !KC.box(current.id), 'On photo cards are drawn where they were saved; Next to photo ones are not on the photo');
      const b = KC.box(shown.id), want = [(shown.x - T.view.x) * T.view.s + innerWidth / 2, (shown.y - T.view.y) * T.view.s + innerHeight / 2];
      ok(Math.abs(b[0] - want[0]) < 1 && Math.abs(b[1] - want[1]) < 1, 'anchored at its saved image position');
      $id('cardsOpen').click(); await wait(40);
      const items = [...$id('cardList').querySelectorAll('li')];
      ok(items.length === 4 && items.filter((li) => /no longer current/.test(li.textContent)).length === 2, 'the list marks the same two');
      ok(await until(() => KC.list.every((c) => c.checked && typeof c.checked.current === 'boolean')), 'what the check found is recorded in each card, for the export');
      ok(KC.list.filter((c) => c.checked.current === false).map((c) => c.id).sort().join() === [changed.id, retired.id].sort().join(), 'as not current for the same two');
      await click((b[0] + b[2]) / 2, (b[1] + b[3]) / 2);
      ok(KC.editing && KC.editing.id === shown.id, 'clicking a card opens it');
      [...$id('cardList').querySelectorAll('button')].find((x) => x.getAttribute('aria-label') === `Edit the card ${retired.feature} · ${retired.label}`).click(); await wait(40);
      ok(/No longer current in the knowledge database: it shows the text and sources as they were/.test($id('cardEd').textContent), 'its editor says so, and why');
      ok($id('cardEd').querySelector('.kctext').textContent === retired.text, 'and shows the saved text, as text');
      ok(document.querySelectorAll('#cardEd img, #cardList img, #cardEd script, #cardList script').length === 0 && window.__pwned === 0, 'nothing in a card’s text runs');
      ok([...$id('cardEd').querySelectorAll('a')].every((a) => a.protocol === 'https:'), 'its source links are https');
      key('Escape'); await wait(30);
      $id('cardsOpen').click(); await wait(800);
    },

    // the card editor beside the drawing editor, the keyboard, focus, the layer switch, a card the server drops, and a
    // currency check that fails. Every card and drawing it makes is removed again.
    async cardseditors() {
      const K = T.knowledge, KC = T.cards, $id = (id) => document.getElementById(id);
      const undoKey = async () => { key('z', { metaKey: true }); await wait(80); }, redoKey = async () => { key('z', { metaKey: true, shiftKey: true }); await wait(80); };
      const keyOn = (el, k) => el.dispatchEvent(new KeyboardEvent('keydown', { key: k, bubbles: true }));
      const cop = window.ATLAS.features.find((f) => f.k === '1296');
      const n0 = KC.list.length, shapes0 = T.edits.shapes.length, realFetch = window.fetch;
      const addOn = async (label, where) => {
        const sec = $id('kpBody').querySelector('section'), dt = [...sec.querySelectorAll('dt')].find((x) => x.textContent === label);
        const cell = dt.nextElementSibling.nextElementSibling; cell.querySelector('.kaddbtn').click(); await wait(20);
        [...cell.querySelectorAll('.kaddchoice button')].find((b) => b.textContent === where).click(); await wait(120);
        return KC.list.at(-1);
      };
      const centre = (id) => { T.render(); const b = KC.box(id); return [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2]; };
      try {
        T.select(cop); await until(() => K.state === 'ok' && K.id === 1296);
        $id('infoExplore').click(); await wait(60);
        const a = await addOn('Diameter', 'On photo');
        ok(KC.editing && KC.editing.id === a.id, 'a card is added and its editor is open');
        // a drawing's editor closes the card editor (one editor at a time)
        key('c'); await wait(30); key('Enter'); await wait(120);
        const circle = T.edits.shapes.at(-1);
        ok(T.edits.shapes.length === shapes0 + 1 && !$id('annot').hidden && $id('cardEd').hidden && !KC.editing, 'opening a drawing’s editor closes the card editor');
        $id('aOk').click(); await wait(40); key('v'); await wait(30);
        await click(...centre(a.id));
        ok(KC.editing && KC.editing.id === a.id, 'clicking the card opens it again');
        key(']'); await wait(80);
        ok(!$id('annot').hidden && $id('cardEd').hidden, '] opens the drawing and closes the card');
        // pressing on a card closes the drawing editor first: the drawing's change and the card's move are two undo steps
        const before = circle.colour;
        $id('annot').querySelector('.colours button[data-c]:not(.on)').click(); await wait(40);
        const changed = T.edits.shapes.find((s) => s.kind === 'circle').colour;
        ok(changed !== before, `the drawing’s colour is changed in its editor (${before} -> ${changed})`);
        const x0 = KC.list.find((c) => c.id === a.id).x, [cx, cy] = centre(a.id);
        await drag(cx, cy, cx + 40, cy);
        ok($id('annot').hidden, 'pressing on a card closes the drawing editor');
        const cardX = () => KC.list.find((c) => c.id === a.id).x, colour = () => T.edits.shapes.find((s) => s.kind === 'circle').colour;
        ok(cardX() > x0, 'and the card is dragged');
        await undoKey();
        ok(Math.abs(cardX() - x0) < 1e-9 && colour() === changed, 'the first undo puts only the card back');
        await undoKey();
        ok(colour() === before, 'the second undo takes the colour back');
        await redoKey(); await redoKey();
        ok(colour() === changed && cardX() > x0, 'and redo replays both, in order');
        // keys reach the card only from the canvas or the page
        await click(...centre(a.id));
        const y0 = KC.list.find((c) => c.id === a.id).y;
        keyOn($id('kpBody'), 'ArrowDown'); keyOn($id('cardEd').querySelector('.seg button'), 'ArrowDown');
        ok(KC.list.find((c) => c.id === a.id).y === y0, 'an arrow key in the knowledge panel or on the editor’s buttons does not move the card');
        $id('cardsOpen').click(); await wait(30);
        keyOn($id('cardList').querySelector('button'), 'Delete'); keyOn($id('kpBody'), 'Backspace');
        ok(KC.list.some((c) => c.id === a.id), 'Delete in the list or the panel does not remove it');
        key('ArrowDown'); await wait(30);
        ok(KC.list.find((c) => c.id === a.id).y > y0, 'an arrow key on the canvas moves it');
        await wait(900); await undoKey();
        ok(KC.list.find((c) => c.id === a.id).y === y0, 'one undo puts the nudge back');
        // focus survives every change in the editor, and goes somewhere sensible after Remove
        if (!KC.editing) await click(...centre(a.id));
        const light = [...$id('cardEd').querySelectorAll('.seg button')].find((x) => x.textContent === 'Light');
        light.focus(); light.click(); await wait(40);
        ok(KC.list.find((c) => c.id === a.id).style === 'light' && $id('cardEd').contains(document.activeElement) && document.activeElement.textContent === 'Light',
           `focus stays on the control that was used (${document.activeElement.textContent})`);
        const sel = $id('cardEd').querySelector('select'); sel.focus(); sel.value = '16'; sel.dispatchEvent(new Event('change')); await wait(40);
        ok(KC.list.find((c) => c.id === a.id).size === 16 && document.activeElement.tagName === 'SELECT', 'and on a select');
        // the layer switch off closes the editor
        $id('l-cards').click(); await wait(40);
        ok($id('cardEd').hidden && !KC.editing && !KC.box(a.id), 'turning Fact cards off hides them and closes the editor');
        $id('l-cards').click(); await wait(40);
        // a card the server does not keep is taken off the page, and that is said
        const b2 = await addOn('Name', 'Next to photo');
        window.fetch = async (u, o, ...r) => {
          const res = await realFetch(u, o, ...r);
          if (String(u) !== '/edits' || !o || o.method !== 'POST' || !res.ok) return res;
          const j = await res.json(); j.knowledge_cards = j.knowledge_cards.filter((c) => c.id !== b2.id);
          return new Response(JSON.stringify(j), { status: 200, headers: { 'Content-Type': 'application/json' } });
        };
        key('g'); await wait(50); key('g'); await wait(900);
        window.fetch = realFetch;
        ok(!KC.list.some((c) => c.id === b2.id) && !KC.order.includes(b2.id) && /could not be saved/.test($id('toast').textContent),
           `a card the server dropped is removed, and the page says so (${$id('toast').textContent})`);
        // a currency check that fails is not repeated on every undo, and can be asked for again
        let asked = 0;
        window.fetch = (u, ...r) => { if (/\/knowledge\/refs/.test(String(u))) { asked++; return Promise.resolve(new Response('{"error":"x","unavailable":true}', { status: 503 })); } return realFetch(u, ...r); };
        KC.status.clear();
        await undoKey(); await wait(150); await redoKey(); await wait(150); await undoKey(); await wait(150);
        ok(asked === 1, `a failed check is asked once, not on every undo (${asked})`);
        await redoKey();
        if (!KC.editing) await click(...centre(a.id));
        const again = [...$id('cardEd').querySelectorAll('button')].find((x) => x.textContent === 'Check again');
        ok(!!again && /Not checked/.test($id('cardEd').textContent), 'the editor says it is not checked, with Check again');
        window.fetch = realFetch;
        again.click();
        ok(await until(() => KC.state(KC.list.find((c) => c.id === a.id)) !== 'unknown'), 'Check again asks, and gets an answer');
        // removed from the editor: focus on the canvas
        $id('cardEd').querySelector('[data-k="remove"]').click(); await wait(60);
        ok(!KC.list.some((c) => c.id === a.id) && document.activeElement === cv, 'Remove in the editor leaves the focus on the photo');
      } finally {
        window.fetch = realFetch;
        while (KC.list.length > n0) KC.list.pop();      // straight from the edit record, then saved below
        const s = T.edits.shapes; while (s.length > shapes0) s.pop();
        key('g'); await wait(50); key('g'); await wait(900);
        if (!$id('kpanel').hidden) $id('kpClose').click();
        key('Escape'); T.select(null); await wait(30);
      }
      const e = await (await fetch('/edits')).json();
      ok((e.knowledge_cards || []).length === n0 && e.shapes.length === shapes0, 'the sidecar is left as it was found');
    },

    // a pending unsaved snapshot is never replayed over a newer LunarAtlas's edits (tests/test_knowledge.py writes them):
    // the page reloads once to load with the snapshot in place
    async cardspending() {
      const KC = T.cards, PENDING = 'lunaratlas.pending.' + window.ATLAS.tiles_v;
      if (!sessionStorage.getItem('cardspending')) {
        sessionStorage.setItem('cardspending', '1');
        localStorage.setItem(PENDING, JSON.stringify({ shapes: [{ kind: 'pin', x: 10, y: 10 }], hidden: [], labels: {}, style: {}, knowledge_cards: [], rev: Date.now() + 1e9 }));
        location.reload();
        await new Promise(() => {});                 // this page is gone; the reloaded one runs the checks below
      }
      sessionStorage.removeItem('cardspending');
      ok(/newer LunarAtlas/.test(KC.newer), 'after the reload the page knows the edits are newer');
      ok(T.edits.shapes.length === 0 && KC.list.length === 1, 'and shows the sidecar’s edits, not the pending snapshot');
      ok(/last unsaved changes here were not kept/.test(document.getElementById('toast').textContent), `and says the pending changes were not kept (${document.getElementById('toast').textContent})`);
      ok(localStorage.getItem(PENDING) === null, 'the snapshot is not replayed later either');
    },

    // the export dialog with fact cards (tests/test_knowledge.py prepares them): the option and why it is not there for
    // SVG and overlays, the Card panel, the size from the exporter's own plan (POST /export/plan), and the card it
    // would leave out. Nothing is exported.
    async cardsexport() {
      const $id = (id) => document.getElementById(id), KC = T.cards;
      const pick = (sel) => { const r = document.querySelector(sel); r.checked = true; r.dispatchEvent(new Event('input', { bubbles: true })); };
      const out = () => $id('outSize').textContent;
      let posted = 0; const real = window.fetch, order = [];
      window.fetch = (u, o, ...r) => {
        if (String(u) === '/export') posted++;
        if (String(u) === '/export/plan' || (String(u).startsWith('/edits') && o && o.method === 'POST')) order.push(String(u).split('?')[0]);
        return real(u, o, ...r);
      };
      try {
        key('g'); key('g');                          // a change still waiting for its save when the dialog opens
        $id('exportBtn').click(); await wait(100);
        ok(await until(() => order.includes('/export/plan')) && order.indexOf('/edits') > -1 && order.indexOf('/edits') < order.indexOf('/export/plan'),
           `the plan is asked for after the waiting change is saved (${order.join(', ')})`);
        const box = $id('xCards');
        ok(box && !box.disabled && box.checked && $id('xCardsWhy').textContent === '(2 on the photo, 2 next to it)', `the Fact cards option, with what it holds (${$id('xCardsWhy').textContent})`);
        ok(!$id('xPanelRow').hidden && document.querySelector('[name=cp]:checked').value === 'auto', 'the Card panel setting, on Auto');
        ok(await until(() => /cards? below it/.test(out())), `the size comes from the exporter’s plan (${out()})`);
        const sid = window.ATLAS.tiles_v, ask = async (o) => (await real('/export/plan', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ...o, sid }) })).json();
        const p1 = await ask({ format: 'tiff', knowledge_cards: true, card_panel: 'auto', layers: [], names: false });
        ok(out().startsWith(`${p1.width} × ${p1.height} px · photo ${p1.photo[0]} × ${p1.photo[1]} px`), `and says the whole size and the photo’s (${p1.width} × ${p1.height})`);
        ok(/“Copernicus · Name” will be left out: part of it falls outside this view/.test($id('xCardWarn').textContent) && !$id('xCardWarn').hidden,
           'the card off the picture is named before exporting');
        ok(KC.list.filter((c) => c.placement === 'photo').length === 2, 'two On photo cards in the edits');
        // the preview draws the On photo cards where the exporter's plan puts them: also in the turned picture
        const kept = KC.list.find((c) => c.placement === 'photo' && c.label !== 'Name'), cv = $id('xPrev'), tick = (el, on) => { el.checked = on; el.dispatchEvent(new Event('input', { bubbles: true })); };
        ok(await until(() => KC.preview && KC.preview.at.has(kept.id)) && KC.preview.at.size === 1, 'the preview has the kept card’s place from the plan, and not the card left out');
        tick($id('xNorth'), true);
        ok(await until(() => KC.preview && KC.preview.at.has(kept.id) && /turned/.test(cv.parentNode.querySelector('span').textContent)),
           `north up: the plan places the card in the turned picture (${cv.parentNode.querySelector('span').textContent})`);
        await wait(250);                                               // the preview is drawn again once the plan has answered
        const at = KC.preview.at.get(kept.id), f = cv.width / KC.preview.photo[0], L = KC.layout(kept, 1);
        const shade = () => {                                          // how bright the preview is where that card goes
          const d = cv.getContext('2d').getImageData(Math.round((at.x + 4) * f), Math.round((at.y + 4) * f), Math.max(2, Math.round((L.W - 8) * f)), Math.max(2, Math.round((L.H - 8) * f))).data;
          let sum = 0; for (let i = 0; i < d.length; i += 4) sum += d[i] + d[i + 1] + d[i + 2];
          return sum / (d.length / 4 * 3);
        };
        const withCard = shade();
        tick(box, false); await wait(300);
        const without = shade();
        ok(Math.abs(withCard - without) > 12, `the turned preview shows the card, upright at the exporter’s place (${withCard.toFixed(0)} with, ${without.toFixed(0)} without)`);
        ok(!/not shown here/.test(cv.parentNode.querySelector('span').textContent), 'and no longer says that cards are missing from it');
        tick(box, true); tick($id('xNorth'), false);
        ok(await until(() => KC.preview && KC.preview.at.size === 1 && /cards? below it/.test(out())), 'back to the picture as taken');
        pick('[name=sc][value=max]'); $id('maxSide').value = '700'; $id('maxSide').dispatchEvent(new Event('input', { bubbles: true }));
        ok(await until(() => /% of its resolution/.test(out()) || /^\d+ × \d+ px · photo/.test(out()) && +out().split(' ')[0] <= 700), `Longest side: the panel is inside the limit (${out()})`);
        const [w, h] = out().split(' px')[0].split(' × ').map(Number);
        ok(Math.max(w, h) <= 700, `${w} × ${h} is within 700 px`);
        pick('[name=cp][value=beside]');
        ok(await until(() => /beside it|taller than the photo/.test(out() + $id('xCardWarn').textContent)), `Beside, or below with a note (${out()})`);
        pick('[name=fmt][value=svg]'); await wait(200);
        ok(box.disabled && /not in an SVG/.test($id('xCardsWhy').textContent) && $id('xPanelRow').hidden && $id('xCardWarn').hidden, 'SVG: no cards, and the dialog says why');
        pick('[name=fmt][value=png]'); $id('xOver').checked = true; $id('xOver').dispatchEvent(new Event('input', { bubbles: true })); await wait(200);
        ok(box.disabled && /transparent overlay/.test($id('xCardsWhy').textContent), 'a transparent overlay: no cards, and why');
        $id('xOver').checked = false; $id('xOver').dispatchEvent(new Event('input', { bubbles: true }));
        box.checked = false; box.dispatchEvent(new Event('input', { bubbles: true })); await wait(200);
        ok($id('xPanelRow').hidden && !/card/.test(out()), 'Fact cards off: no panel, no card in the size');
        ok(posted === 0, 'nothing was exported');
      } finally {
        window.fetch = real;
        key('Escape'); await wait(50);
      }
    },

    // mission-view previews (the Python side marks i1296-2 and i1296-3 as display-allowed; i1296-3's source fails)
    async kpreview() {
      const K = T.knowledge, $id = (id) => document.getElementById(id);
      const entry = (id) => $id('kpBody').querySelector(`li.view[data-image="${id}"]`);
      T.select(window.ATLAS.features.find((f) => f.k === '1296'));
      ok(await until(() => K.state === 'ok'), `Copernicus's record arrives (${K.state})`);
      $id('infoExplore').click();
      ok(await until(() => !!entry('i1296-2')), 'its curated views are listed');
      const img = () => entry('i1296-2').querySelector('figure.kprev img');
      ok(!!img() && await until(() => img().complete && img().naturalWidth > 0), 'a reviewed, display-allowed image has a preview, and it loads');
      ok(img() && new URL(img().src).pathname === '/knowledge/preview/i1296-2' && new URL(img().src).origin === location.origin,
         `from LunarAtlas itself, by the image's ID (${img() && img().src})`);
      ok(img() && img().naturalWidth <= 640 && img().naturalHeight <= 640, `a small copy (${img() && img().naturalWidth} × ${img() && img().naturalHeight})`);
      ok(img() && /Copernicus|crater|view/i.test(img().alt + entry('i1296-2').textContent) && img().alt.length > 3, `it has a text alternative (${img() && img().alt})`);
      const r2 = entry('i1296-2').querySelector('.rights');
      ok(/^Preview allowed, reuse in an exported photo not reviewed: Test terms/.test(r2.textContent) && /reviewed 29 Nov 2026/.test(r2.textContent),
         `its rights line says what was reviewed (${r2.textContent})`);
      ok(r2.querySelector('a') && r2.querySelector('a').href === 'https://www.nasa.gov/nasa-brand-center/images-and-media/', 'and links the terms read');
      ok(await until(() => /Preview unavailable: the source could not be reached/.test(entry('i1296-3').textContent)),
         `a source that fails leaves a note, not a broken image (${entry('i1296-3').textContent.slice(0, 80)})`);
      ok(!entry('i1296-3').querySelector('img') && /Credit:/.test(entry('i1296-3').textContent) && entry('i1296-3').querySelector('.links a'),
         'and the entry is still there to read, with its credit and source link');
      ok(!entry('i1296-4').querySelector('img') && entry('i1296-4').querySelector('.rights').textContent === 'Owner/reuse rights unverified',
         'an image nobody has reviewed: no preview, rights unverified');
      const all = [...$id('kpBody').querySelectorAll('img')];
      ok(all.length === 1 && all.every((i) => new URL(i.src).origin === location.origin), `the only image in the panel is the one preview (${all.length})`);
      const matches = [...$id('kpBody').querySelectorAll('li.view:not([data-image])')];
      ok(matches.length > 0 && matches.every((li) => !li.querySelector('img') && /Owner\/reuse rights unverified/.test(li.textContent)),
         `location matches never have previews (${matches.length})`);
      key('Escape'); await wait(50);
    },

    // the sidecar's edits are from a newer LunarAtlas (lunaratlas.edits/3): they are shown, and never saved over
    async cardsnewer() {
      const KC = T.cards, $id = (id) => document.getElementById(id);
      let posted = 0; const real = window.fetch;
      window.fetch = (u, o, ...r) => { if (String(u).startsWith('/edits') && o && o.method === 'POST') posted++; return real(u, o, ...r); };
      try {
        ok(/newer LunarAtlas/.test(KC.newer), `the page knows (${KC.newer.slice(0, 60)})`);
        ok(/newer LunarAtlas/.test($id('saveState').textContent), `and says so in the status bar (${$id('saveState').textContent})`);
        ok(KC.list.length === 1, 'their card is still shown');
        key('g'); await wait(50); key('g'); await wait(500);
        ok(posted === 0, 'a change is not sent to be saved');
        const r = await real('/edits', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ shapes: [], sid: window.ATLAS.tiles_v }) });
        const j = await r.json();
        ok(r.status === 409 && j.newer === true && /newer LunarAtlas/.test(j.error), `and the server refuses one anyway (${r.status})`);
        await wait(4200);                            // the notice is not repeated within 4 s of the last one
        key('g'); await wait(50);
        ok(/Not saved: these edits are from a newer LunarAtlas/.test($id('toast').textContent), `a change made anyway says it is not saved (${$id('toast').textContent})`);
        key('g'); await wait(50);
        let exported = 0; const counting = window.fetch;
        window.fetch = (u, ...rest) => { if (String(u) === '/export') exported++; return counting(u, ...rest); };
        $id('exportBtn').click(); await wait(200);
        $id('xGo').click(); await wait(200);
        ok(exported === 0 && /Not exported: these edits are from a newer LunarAtlas/.test($id('toast').textContent), `Export says why it does not start (${$id('toast').textContent})`);
        key('Escape'); await wait(50);
      } finally { window.fetch = real; }
    },
  };

  const only = new URLSearchParams(location.search).get('group');
  console.log('selftest start ' + (only || 'all') + ' (' + (window.__atlas ? 'page ready' : 'page not ready') + ')');
  try {
    // names are laid out after the edits have been fetched, so wait for that rather than for a fixed time (a
    // loaded CI machine can still be laying labels out well past a blind 1.5s, unlike GROUPS.load()'s own wait)
    await Promise.race([document.fonts.ready, wait(5000)]);
    // the page draws from a requestAnimationFrame; where no frame ever comes (or one throws), nothing is placed
    // however long this waits, so say whether frames come and ask for a drawing directly
    let frames = 0, drawError = '';
    const tick = () => { frames++; requestAnimationFrame(tick); }; requestAnimationFrame(tick);
    for (let i = 0; i < 60 && T.placed.length === 0; i++) {
      await wait(200);
      if (i % 5 === 4 && T.placed.length === 0) { try { T.render(); } catch (e) { drawError = String(e && e.stack || e).slice(0, 300); } }
    }
    if (T.placed.length === 0) ok(false, `no name was placed at the start (${diag()}, ${frames} animation frames, render ${drawError ? 'threw ' + drawError : 'did not throw'})`);
    if (only) {
      if (GROUPS[only]) await GROUPS[only](); else ok(false, `unknown group ${only}`);
    } else {
    const n0 = T.edits.shapes.length;
    key('c'); await drag(700, 480, 760, 480);
    ok(T.edits.shapes.length === n0 + 1 && T.edits.shapes.at(-1).kind === 'circle', `circle drawn (${T.edits.shapes.length} shapes)`);
    document.getElementById('aOk').click(); await wait(50);
    key('z', { metaKey: true }); await wait(50);
    ok(T.edits.shapes.length === n0, `undo removes it (${T.edits.shapes.length})`);
    key('z', { metaKey: true, shiftKey: true }); await wait(50);
    ok(T.edits.shapes.length === n0 + 1, `redo brings it back (${T.edits.shapes.length})`);
    key('z', { metaKey: true }); await wait(50);
    key('v'); await wait(50);
    const lab = T.placed.find((p) => p.f.c === 'crater' && !T.edits.labels[p.f.n]);
    if (lab) {
      await drag(lab.x, lab.y, lab.x + 40, lab.y + 25);
      // the offset is kept from the label's first spot (home), which is not where it sat if that spot was taken
      const o = T.edits.labels[lab.f.n], wx = lab.x + 40 - lab.home[0], wy = lab.y + 25 - lab.home[1];
      ok(o && Math.abs(o.dx * T.view.s - wx) < 3 && Math.abs(o.dy * T.view.s - wy) < 3, `label ${lab.f.n} moved by 40, 25 screen px (offset from its home ${o && (o.dx * T.view.s).toFixed(1)}, ${o && (o.dy * T.view.s).toFixed(1)}; expected ${wx.toFixed(1)}, ${wy.toFixed(1)})`);
      T.render();
      const again = T.placed.find((p) => p.f === lab.f);
      ok(again && Math.abs(again.x - lab.x - 40) < 3 && Math.abs(again.y - lab.y - 25) < 3,
         `moved label is drawn at the new place (${again ? (again.x - lab.x).toFixed(1) + ', ' + (again.y - lab.y).toFixed(1) : 'not placed'})`);
      key('z', { metaKey: true }); await wait(50);
      ok(!T.edits.labels[lab.f.n], 'undo puts the label back');
    } else ok(false, `no crater label to drag (${diag()})`);
    key('m'); await click(600, 520); await click(900, 540);
    const m = T.edits.shapes.at(-1);
    ok(m && m.kind === 'measure' && m.b, `measurement saved (${T.edits.shapes.length} shapes)`);
    key('v'); await wait(50);
    // drag the measurement's line: it moves
    // grab the line where no name or crater sits on it: a label there takes the drag instead (the fonts differ
    // by platform, so the names fall on different spots)
    const at = (t) => [600 + 300 * t, 520 + 20 * t];
    const free = [0.5, 0.4, 0.6, 0.3, 0.7, 0.35, 0.65, 0.45, 0.55, 0.25, 0.75].find((t) => !T.hitFeature(...at(t)));
    const [mx, my] = at(free ?? 0.5), ay = m.a.y;
    // upwards, towards the middle of the disk: a measurement is only moved while both its ends stay on the Moon, and a
    // sideways drag stopped two thirds of the way on Windows (20.0 of 30 px), where the window is a little smaller
    await drag(mx, my, mx, my - 30);
    const dy = (m.a.y - ay) * T.view.s;
    ok(Math.abs(dy + 30) < 3,
       `measurement dragged along (moved ${dy.toFixed(1)} of -30 px, grabbed at ${mx.toFixed(0)},${my.toFixed(0)}, ${free === undefined ? 'no free spot on the line' : 'a free spot'})`);
    key('z', { metaKey: true }); await wait(50); key('z', { metaKey: true }); await wait(50);
    ok(T.edits.shapes.length === n0, `two undos remove drag and measurement (${T.edits.shapes.length})`);
    await wait(500);
    const saved = await (await fetch('/edits')).json();
    ok(saved.shapes.length === n0, `sidecar holds ${saved.shapes.length} shapes after saving`);
    }
  } catch (e) { ok(false, 'exception ' + e.message + ' ' + String(e.stack || '').split('\n').slice(1, 3).join(' | ')); }
  const pre = document.createElement('pre'); pre.id = 'selftest'; pre.textContent = out.join('\n'); document.body.appendChild(pre);
})();
