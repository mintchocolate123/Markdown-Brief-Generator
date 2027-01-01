// 播放器：翻頁、逐步出現、總覽、講者模式、畫筆、雷射筆、放大圖、換風格、列印
(() => {
  const data = JSON.parse(document.getElementById('data').textContent);
  const $ = id => document.getElementById(id);
  const root = document.documentElement;
  const deck = $('deck');
  const slides = [...deck.querySelectorAll(':scope > .slide')];
  const params = new URLSearchParams(location.search);
  const isPresenter = params.has('presenter');
  const state = {index: 0, step: 0};
  const last = slides.length - 1;
  let other = isPresenter ? window.opener : null;   // 講者視窗與投影視窗互相同步
  let onShow = () => {};

  const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
  const stepsOf = index => [...slides[index].querySelectorAll('.step')];
  const showSteps = (slide, count) => slide.querySelectorAll('.step').forEach((el, k) => el.classList.toggle('shown', k < count));

  // --- 換頁 ---
  function show(index, step = 0, fromOther = false) {
    if (!slides.length) return;
    const moved = index !== state.index || !slides[state.index].classList.contains('active');
    if (moved && index < state.index) deck.dataset.back = ''; else delete deck.dataset.back;
    state.index = clamp(index, 0, last);
    state.step = clamp(step, 0, stepsOf(state.index).length);
    const slide = slides[state.index];
    slides.forEach(s => s.classList.toggle('active', s === slide));
    showSteps(slide, state.step);
    if (moved && !root.classList.contains('overviewing')) {
      fitSlide(slide);
      slide.querySelector('.body').scrollTop = 0;
    }
    $('count').textContent = `${state.index + 1} / ${slides.length}`;
    $('bar').style.width = `${(state.index + 1) / slides.length * 100}%`;
    history.replaceState(null, '', `#${state.index + 1}`);
    if (!fromOther) send({type: 'show', ...state});
    onShow();
  }
  const next = () => state.step < stepsOf(state.index).length ? show(state.index, state.step + 1)
    : state.index < last && show(state.index + 1);
  const prev = () => state.step > 0 ? show(state.index, state.step - 1)
    : state.index > 0 && show(state.index - 1, Infinity);

  // 內容太長而需要捲動的頁面，先捲完再翻頁
  function scrollOr(direction) {
    const body = slides[state.index].querySelector('.body');
    const room = direction > 0 ? body.scrollHeight - body.clientHeight - body.scrollTop : body.scrollTop;
    if (body.classList.contains('scrolls') && room > 2) body.scrollBy({top: direction * body.clientHeight * .85});
    else direction > 0 ? next() : prev();
  }

  function resize() {
    const scale = Math.min(innerWidth / 1280, innerHeight / 720);
    deck.style.transform = `translate(${(innerWidth - 1280 * scale) / 2}px, ${(innerHeight - 720 * scale) / 2}px) scale(${scale})`;
    deck.style.setProperty('--thumb', (Math.max(280, (innerWidth - 64) / Math.max(1, Math.floor((innerWidth - 40) / 304)) - 24) / 1280).toFixed(4));
  }

  // --- 視窗同步 ---
  const send = message => { try { other && !other.closed && other.postMessage({briefgen: 1, ...message}, '*'); } catch { /* 視窗已關閉 */ } };
  window.addEventListener('message', event => {
    if (!event.data?.briefgen || event.source !== other) return;
    if (event.data.type === 'hello') send({type: 'show', ...state, theme: deck.dataset.theme});
    else if (event.data.type === 'black') toggleBlack(event.data.on, true);
    else if (event.data.type === 'show') {
      if (event.data.theme) setTheme(event.data.theme, true);
      show(event.data.index, event.data.step, true);
    }
  });

  // --- 工具 ---
  function toggleBlack(on = $('black').hidden, fromOther = false) {
    $('black').hidden = isPresenter || !on;
    if (!fromOther) send({type: 'black', on});
  }
  function setTheme(id, fromOther = false) {
    document.querySelectorAll('.deck').forEach(d => d.dataset.theme = id);
    fitSlide(slides[state.index]);
    if (!fromOther) send({type: 'show', ...state, theme: id});
    onShow();
  }
  function openPanel(name, html) {
    const panel = $('panel');
    const same = !panel.hidden && panel.dataset.name === name;
    panel.hidden = same;
    panel.dataset.name = name;
    if (!same) panel.innerHTML = html;
  }
  const KEYS = [['→ ←', '下一步、上一步'], ['空白 PageDown', '下一步（頁面較長時先捲動）'], ['Home End', '第一頁、最後一頁'],
    ['數字 Enter', '跳到那一頁'], ['O', '總覽'], ['P', '講者模式（講稿、下一頁、計時）'], ['D', '畫筆，C 清除'], ['L', '雷射筆'],
    ['T', '換風格'], ['B', '黑畫面'], ['F', '全螢幕'], ['Ctrl+P', '列印或存成 PDF'], ['Esc', '關閉目前的工具']];
  const press = (name, on) => document.querySelector(`[data-do="${name}"]`).setAttribute('aria-pressed', on);

  const actions = {
    prev, next,
    fullscreen: () => document.fullscreenElement ? document.exitFullscreen() : root.requestFullscreen(),
    overview(force) {
      const on = root.classList.toggle('overviewing', typeof force === 'boolean' ? force : undefined);
      press('overview', on);
      slides.forEach(slide => on && fitSlide(slide));
      if (on) slides[state.index].scrollIntoView({block: 'center'});
      else { scrollTo(0, 0); show(state.index, state.step); fitSlide(slides[state.index]); }
    },
    presenter() {
      if (isPresenter) return;
      other = window.open(`${location.pathname}?presenter#${state.index + 1}`, 'briefgen-presenter', 'width=1280,height=760');
    },
    laser() {
      const on = root.classList.toggle('lasering');
      $('laser').hidden = !on;
      press('laser', on);
    },
    pen() {
      const on = root.classList.toggle('drawing');
      if (on && root.classList.contains('lasering')) actions.laser();
      press('pen', on);
      if (on) inkOf(slides[state.index]);
    },
    clear: () => slides[state.index].querySelector('.ink')?.remove(),
    themes() {
      openPanel('themes', `<h2>換風格（只影響這次播放）</h2><div class="themes">${data.themes.map(t =>
        `<button data-theme-id="${t.id}" aria-pressed="${t.id === deck.dataset.theme}">${t.name}</button>`).join('')}</div>`);
    },
    help: () => openPanel('help', `<h2>快速鍵</h2><dl>${KEYS.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`),
    escape() {
      $('panel').hidden = true;
      $('zoombox').hidden = true;
      for (const name of ['overviewing', 'lasering', 'drawing']) if (root.classList.contains(name)) actions[{overviewing: 'overview', lasering: 'laser', drawing: 'pen'}[name]]();
    },
  };

  // --- 畫筆 ---
  function inkOf(slide) {
    let canvas = slide.querySelector('.ink');
    if (canvas) return canvas;
    canvas = Object.assign(document.createElement('canvas'), {className: 'ink', width: 2560, height: 1440});
    const pen = canvas.getContext('2d');
    Object.assign(pen, {strokeStyle: '#ff3b3b', lineWidth: 9, lineCap: 'round', lineJoin: 'round'});
    const at = e => { const r = canvas.getBoundingClientRect(); return [(e.clientX - r.left) / r.width * 2560, (e.clientY - r.top) / r.height * 1440]; };
    canvas.addEventListener('pointerdown', e => { canvas.setPointerCapture(e.pointerId); pen.beginPath(); pen.moveTo(...at(e)); });
    canvas.addEventListener('pointermove', e => { if (e.buttons) { pen.lineTo(...at(e)); pen.stroke(); } });
    slide.append(canvas);
    return canvas;
  }

  // --- 放大圖片與節點圖 ---
  function zoomOpen(source) {
    const box = $('zoombox');
    const copy = source.cloneNode(true);
    copy.removeAttribute('style');
    const ratio = source.viewBox?.baseVal?.width ? source.viewBox.baseVal.width / source.viewBox.baseVal.height
      : (source.naturalWidth || 16) / (source.naturalHeight || 9);
    const width = Math.min(innerWidth * .94, innerHeight * .88 * ratio);
    copy.style.width = `${width}px`;
    copy.style.height = `${width / ratio}px`;
    const view = {x: (innerWidth - width) / 2, y: (innerHeight - width / ratio) / 2, k: 1};
    const apply = () => {
      // 用實際尺寸縮放，向量圖放大後仍然清楚
      copy.style.width = `${width * view.k}px`;
      copy.style.height = `${width / ratio * view.k}px`;
      copy.style.transform = `translate(${view.x}px, ${view.y}px)`;
    };
    box.replaceChildren(copy);
    box.hidden = false;
    apply();
    box.onwheel = e => {
      e.preventDefault();
      const k = clamp(view.k * (e.deltaY < 0 ? 1.18 : 1 / 1.18), .5, 14);
      view.x = e.clientX - (e.clientX - view.x) * k / view.k;
      view.y = e.clientY - (e.clientY - view.y) * k / view.k;
      view.k = k;
      apply();
    };
    box.onpointerdown = e => box.setPointerCapture(e.pointerId);
    box.onpointermove = e => { if (e.buttons) { view.x += e.movementX; view.y += e.movementY; apply(); } };
    box.ondblclick = () => box.hidden = true;
  }

  // --- 事件 ---
  let typed = '';
  const keys = {
    ArrowRight: next, ArrowLeft: prev, ArrowDown: () => scrollOr(1), ArrowUp: () => scrollOr(-1), PageDown: () => scrollOr(1),
    PageUp: () => scrollOr(-1), ' ': () => scrollOr(1), Home: () => show(0), End: () => show(last), f: actions.fullscreen,
    b: () => toggleBlack(), '.': () => toggleBlack(), o: actions.overview, p: actions.presenter, l: actions.laser, d: actions.pen,
    c: actions.clear, t: actions.themes, '?': actions.help, h: actions.help, Escape: actions.escape,
  };
  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey) return;
    const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
    if (/^\d$/.test(key)) { typed += key; return; }
    if (key === 'Enter' && root.classList.contains('overviewing')) { actions.overview(false); return; }
    if (key === 'Enter' && typed) { show(clamp(+typed, 1, slides.length) - 1); typed = ''; return; }
    typed = '';
    if (!(key in keys)) return;
    event.preventDefault();   // 焦點在按鈕上時，空白鍵不要再觸發一次點擊
    if (!$('black').hidden && !'b.'.includes(key)) toggleBlack(false);   // 黑畫面時任何翻頁鍵只恢復畫面
    else keys[key]();
    if (root.classList.contains('overviewing')) slides[state.index].scrollIntoView({block: 'nearest'});
  });
  document.addEventListener('click', event => {
    const action = event.target.closest('[data-do]');
    const theme = event.target.closest('[data-theme-id]');
    const zoom = event.target.closest('.zoomable');
    if (action) { actions[action.dataset.do](); action.blur(); }
    else if (theme) { setTheme(theme.dataset.themeId); $('panel').hidden = true; }
    else if (root.classList.contains('overviewing')) {
      const index = slides.indexOf(event.target.closest('.slide'));
      if (index >= 0) { show(index); actions.overview(false); }
    } else if (zoom) zoomOpen(zoom.matches('img') ? zoom : zoom.querySelector('svg, img'));
    else if (!event.target.closest('#panel')) $('panel').hidden = true;
  });
  let idle;
  document.addEventListener('pointermove', event => {
    $('laser').style.left = `${event.clientX}px`;
    $('laser').style.top = `${event.clientY}px`;
    $('controls').classList.add('on');
    clearTimeout(idle);
    idle = setTimeout(() => $('controls').classList.remove('on'), 2200);
  });
  let touch = null;
  deck.addEventListener('touchstart', e => touch = e.touches.length === 1 ? [e.touches[0].clientX, e.touches[0].clientY] : null, {passive: true});
  deck.addEventListener('touchend', e => {
    if (!touch || root.classList.contains('drawing')) return;
    const dx = e.changedTouches[0].clientX - touch[0], dy = e.changedTouches[0].clientY - touch[1];
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) dx < 0 ? next() : prev();
  }, {passive: true});
  addEventListener('resize', resize);
  addEventListener('hashchange', () => show(fromHash()));
  const fromHash = () => clamp((parseInt(location.hash.slice(1), 10) || 1) - 1, 0, Math.max(0, last));

  // --- 列印 ---
  function layoutForPrint() {
    root.classList.add('printing');
    slides.forEach(fitSlide);
  }
  addEventListener('beforeprint', layoutForPrint);
  addEventListener('afterprint', () => { root.classList.remove('printing'); show(state.index, state.step); fitSlide(slides[state.index]); });

  // --- 講者視窗 ---
  function buildPresenter() {
    root.classList.add('presenting');
    document.body.insertAdjacentHTML('afterbegin', `<div class="desk"><div class="view" id="now"></div>
      <div class="aside"><div class="label">下一頁</div><div class="view next" id="soon"></div></div><div class="notes" id="notes"></div>
      <div class="status"><span id="clock">00:00</span><button id="reset">計時歸零</button><span class="gap"></span>
      <button data-do="prev">上一步</button><span id="where"></span><button data-do="next">下一步</button></div></div>`);
    $('controls').style.display = 'none';
    $('now').append(deck);
    const soon = deck.cloneNode(false);
    soon.removeAttribute('id');
    $('soon').append(soon);
    const place = (view, el) => {
      const scale = Math.min(view.clientWidth / 1280, view.clientHeight / 720);
      el.style.transform = `scale(${scale})`;
    };
    onShow = () => {
      place($('now'), deck);
      const following = slides[state.index + 1];
      soon.replaceChildren();
      if (following) {
        const copy = following.cloneNode(true);
        copy.classList.add('active');
        copy.querySelectorAll('.step').forEach(s => s.classList.add('shown'));
        soon.append(copy);
        fitSlide(copy);
      }
      place($('soon'), soon);
      $('notes').textContent = data.notes[state.index] || '';
      const total = stepsOf(state.index).length;
      $('where').textContent = `${state.index + 1} / ${slides.length}${total ? `（${state.step}/${total}）` : ''}`;
    };
    let began = Date.now();
    $('reset').onclick = () => { began = Date.now(); tick(); };
    const tick = () => {
      const s = Math.floor((Date.now() - began) / 1000);
      $('clock').textContent = [s / 3600, s / 60 % 60, s % 60].map(v => String(Math.floor(v)).padStart(2, '0')).slice(s < 3600 ? 1 : 0).join(':');
    };
    setInterval(tick, 500);
    addEventListener('resize', onShow);
  }

  // --- 啟動 ---
  deck.dataset.transition = data.transition;
  document.querySelectorAll('.image img').forEach(img => img.classList.add('zoomable'));
  if (isPresenter) buildPresenter(); else resize();
  show(fromHash(), 0, true);
  if (isPresenter) send({type: 'hello'});
  if (params.has('print')) layoutForPrint();
  const refit = () => root.classList.contains('printing') || root.classList.contains('overviewing') ? slides.forEach(fitSlide) : (fitSlide(slides[state.index]), onShow());
  document.fonts.ready.then(refit);
  addEventListener('load', refit);

  // 即時預覽：檔案存檔後自動重新載入，停在同一頁
  if (data.live) {
    let version = null;
    setInterval(async () => {
      try {
        const now = (await (await fetch(data.live, {cache: 'no-store'})).json()).version;
        if (version !== null && now !== version) location.reload();
        version = now;
      } catch { /* 伺服器已結束 */ }
    }, 700);
  }
})();
