/* Viewer self-test: served only at /selftest; drives the real page with synthetic input and writes results
   into <pre id="selftest">. Run: lunaratlas.py view IMAGE --no-open, then headless Chrome --dump-dom /selftest.

   With no query string it runs the whole set. /selftest?group=NAME runs one group on its own, which is how
   tests/test_e2e_journeys.py drives a single journey and reports its result quickly. Every group leaves the
   sidecar as it found it, so the groups can run in any order. */
(async () => {
  const out = [], ok = (c, m) => { out.push((c ? 'PASS ' : 'FAIL ') + m); console.log('selftest ' + (c ? 'PASS ' : 'FAIL ') + String(m).slice(0, 80)); };
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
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
  } catch (e) { ok(false, 'exception ' + e.message); }
  const pre = document.createElement('pre'); pre.id = 'selftest'; pre.textContent = out.join('\n'); document.body.appendChild(pre);
})();
