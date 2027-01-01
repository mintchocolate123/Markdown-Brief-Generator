// Studio：左邊縮圖、中間 Markdown、右邊預覽。所有設定都寫回 .md，這裡不另外存任何狀態
const $ = id => document.getElementById(id);
const pageId = Math.random().toString(36).slice(2);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};

// --- 和本機程式溝通 ---
async function api(name, data = {}) {
  let response;
  try {
    response = await fetch(`api/${name}`, {method: 'POST', body: data instanceof Blob ? data : JSON.stringify(data)});
  } catch {
    throw Object.assign(new Error('連不到 briefgen，程式可能已經關閉'), {offline: true});
  }
  const result = await response.json();
  if (!response.ok) throw Object.assign(new Error(result.error), {status: response.status});
  return result;
}
function toast(message, action, run) {
  const box = $('toast');
  box.replaceChildren(message);
  if (action) box.append(el('button', {className: 's-link', textContent: action, onclick: () => { box.hidden = true; run(); }}));
  box.hidden = false;
  clearTimeout(box.timer);
  box.timer = setTimeout(() => box.hidden = true, action ? 9000 : 4200);
}
const attempt = run => async (...args) => { try { return await run(...args); } catch (error) { toast(error.message); } };

// --- 縮小顯示的投影片 ---
const sizes = new ResizeObserver(entries => entries.forEach(({target}) => target.style.setProperty('--k', target.clientWidth / 1280)));
function mini(html, look) {
  const box = el('div', {className: 's-mini'}, el('div', {className: 'deck'}));
  box.inert = true;
  sizes.observe(box);
  dress(box.firstChild, look);
  if (html) fill(box, html);
  return box;
}
function fill(box, html) {
  box.firstChild.innerHTML = html;
  box.html = html;
}
function dress(deck, {theme, accent}) {
  deck.dataset.theme = theme;
  deck.toggleAttribute('data-accent', !!accent);
  deck.style.setProperty('--accent-user', accent || '');
}
const fitBox = box => { const slide = box.querySelector('.slide'); return slide && fitSlide(slide); };

// --- 狀態 ---
let themes = [];
let doc = null;       // {path, name, stamp, clean, legacy}
let deck = {slides: [], ranges: [], notes: [], meta: {}, warnings: [], theme: 'night'};
let current = 0;
let pending = null, latest = 0;

const editor = new MarkdownEditor($('editor'), {
  onChange: () => { showSaved(); schedule(); },
  onCursor: followCursor,
});
const text = () => editor.value;
const dirty = () => !!doc && text() !== doc.clean;
const look = () => ({theme: deck.theme, accent: /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.test(deck.meta.accent || '') ? deck.meta.accent : ''});

// --- 預覽 ---
const stage = mini('', {theme: 'night'});
stage.inert = false;
$('stage').append(stage);

function schedule() {
  clearTimeout(pending);
  pending = setTimeout(render, 130);
  if (doc) localStorage.setItem(`draft:${doc.path}`, JSON.stringify({text: text(), stamp: doc.stamp}));
}
async function render() {
  clearTimeout(pending);
  pending = null;
  const ticket = ++latest, path = doc.path;
  let result;
  try { result = await api('render', {path, text: text()}); } catch (error) { showSaved(error); return; }
  if (ticket !== latest || !doc || doc.path !== path) return;
  const restyled = JSON.stringify([result.theme, result.meta.accent]) !== JSON.stringify([deck.theme, deck.meta.accent]);
  deck = result;
  $('look-name').textContent = themes.find(t => t.id === deck.theme)?.name || deck.theme;
  drawThumbs(restyled);
  current = Math.min(current, Math.max(0, deck.slides.length - 1));
  followCursor(true);
}
const flush = async () => { if (pending) await render(); };   // 動到投影片順序之前，先確定行號是最新的

function drawThumbs(restyled) {
  const list = $('thumbs');
  while (list.children.length > deck.slides.length) list.lastChild.remove();
  deck.slides.forEach((html, k) => {
    let item = list.children[k];
    if (!item) {
      const box = mini('', look());
      const button = el('button', {className: 's-thumb', draggable: true, onclick: () => goSlide(k)}, el('span', {textContent: k + 1}), box);
      button.setAttribute('aria-label', `第 ${k + 1} 頁`);
      const more = el('button', {className: 's-more', textContent: '⋯', title: '這一頁的選項', onclick: () => slideMenu(more, k)});
      item = el('li', {className: 's-item'}, button, more);
      item.box = box;
      list.append(item);
    }
    if (item.box.html === html && !restyled) return;
    dress(item.box.firstChild, look());
    if (item.box.html !== html) fill(item.box, html);
    item.overflow = fitBox(item.box)?.overflow;
  });
}
// 圖片載入後內容高度會變，要重新調整
document.addEventListener('load', event => {
  const box = event.target.closest?.('.s-mini');
  if (!box) return;
  const result = fitBox(box);
  const item = box.closest('.s-item');
  if (item) item.overflow = result?.overflow;
}, true);

function followCursor(force = false) {
  const line = editor.line;
  let index = deck.ranges.findIndex(([, last]) => line <= last);
  if (index < 0) index = deck.ranges.length - 1;
  if (index < 0) index = 0;
  const moved = index !== current;
  current = index;
  if (moved || force) showCurrent(moved);
}
function showCurrent(moved) {
  const html = deck.slides[current] || '';
  dress(stage.firstChild, look());
  if (stage.html !== html) fill(stage, html);
  fitBox(stage);
  [...$('thumbs').children].forEach((item, k) => item.firstChild.setAttribute('aria-current', k === current));
  if (moved) $('thumbs').children[current]?.scrollIntoView({block: 'nearest'});
  $('where').textContent = deck.slides.length ? `${current + 1} / ${deck.slides.length}` : '沒有投影片';
  $('layout').value = slideText(current).match(/<!--\s*layout:\s*([\w-]+)\s*-->/)?.[1] ?? '';
  const note = deck.notes[current];
  $('note').textContent = note || '';
  $('edit-note').textContent = note ? '編輯' : '加上講稿';
  showProblems();
}
function showProblems() {
  const found = deck.warnings.map(w => [w.line, `第 ${w.line} 行：${w.message}`]);
  [...$('thumbs').children].forEach((item, k) => item.overflow && found.push([deck.ranges[k][0], `第 ${k + 1} 頁內容太多，播放時要往下捲。建議用 --- 拆成兩頁`]));
  $('problems').replaceChildren(...found.map(([line, message]) => el('li', {}, el('button', {textContent: message, onclick: () => editor.goto(line)}))));
}
function goSlide(index, focus = true) {
  if (!deck.ranges[index]) return;
  current = index;
  let line = deck.ranges[index][0];
  const lines = text().split('\n');
  while (line < deck.ranges[index][1] && !lines[line - 1].trim()) line++;
  editor.goto(line, focus);
  showCurrent(true);
}

// --- 修改整頁：重新排列 .md 裡用 --- 分開的段落 ---
const slideText = index => deck.ranges[index] ? text().split('\n').slice(deck.ranges[index][0] - 1, deck.ranges[index][1]).join('\n') : '';
async function editSlides(change, goto) {
  await flush();
  const lines = text().split('\n');
  const parts = deck.ranges.map(([first, last]) => lines.slice(first - 1, last).join('\n').replace(/^\s*\n|\s+$/g, ''));
  const head = deck.ranges.length ? lines.slice(0, deck.ranges[0][0] - 1).join('\n') : text().trimEnd();
  const next = change(parts);
  editor.rewrite(`${head ? `${head}\n` : ''}${next.join('\n\n---\n\n')}\n`);
  await render();
  goSlide(Math.max(0, Math.min(goto, deck.slides.length - 1)));
}
const moveSlide = (from, to) => from !== to && editSlides(parts => { parts.splice(to, 0, ...parts.splice(from, 1)); return parts; }, to);
const addSlide = (after, snippet) => editSlides(parts => { parts.splice(after + 1, 0, snippet); return parts; }, after + 1);
const removeSlide = index => editSlides(parts => { parts.splice(index, 1); return parts; }, index).then(() => toast(`已刪除第 ${index + 1} 頁`, '復原', () => { editor.area.focus(); document.execCommand('undo'); }));

let dragged = null;
$('thumbs').addEventListener('dragstart', event => {
  dragged = [...$('thumbs').children].indexOf(event.target.closest('.s-item'));
  event.dataTransfer.effectAllowed = 'move';
  event.dataTransfer.setData('text/x-slide', String(dragged));
});
const dropPlace = event => {
  const item = event.target.closest('.s-item');
  if (!item) return null;
  const box = item.getBoundingClientRect();
  return {item, after: event.clientY > box.top + box.height / 2};
};
const clearMarks = () => document.querySelectorAll('.s-before, .s-after').forEach(item => item.classList.remove('s-before', 's-after'));
$('thumbs').addEventListener('dragover', event => {
  if (dragged === null) return;
  event.preventDefault();
  clearMarks();
  const place = dropPlace(event);
  place?.item.classList.add(place.after ? 's-after' : 's-before');
});
$('thumbs').addEventListener('drop', event => {
  const place = dropPlace(event);
  if (dragged === null || !place) return;
  event.preventDefault();
  let to = [...$('thumbs').children].indexOf(place.item) + (place.after ? 1 : 0);
  if (to > dragged) to--;
  moveSlide(dragged, to);
});
$('thumbs').addEventListener('dragend', () => { dragged = null; clearMarks(); });
$('thumbs').addEventListener('keydown', event => {
  const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
  if (!step || !deck.slides[current + step]) return;
  event.preventDefault();
  const focus = () => $('thumbs').children[current]?.firstChild.focus();
  if (event.altKey) moveSlide(current, current + step).then(focus);
  else { goSlide(current + step, false); focus(); }
});

// --- 檔頭設定（風格、主色…）：直接改 .md 最上面的 --- 區塊 ---
function setMeta(key, value) {
  const lines = text().split('\n');
  let end = -1;
  if (lines[0].trim() === '---') {
    for (let k = 1; k < lines.length; k++) {
      const line = lines[k].trim();
      if (line === '---') { if (lines.slice(1, k).some(one => /^\s*[A-Za-z][\w-]*\s*:/.test(one))) end = k; break; }
      if (line && !line.startsWith('#') && !/^[A-Za-z][\w-]*\s*:/.test(line)) break;
    }
  }
  if (end < 0) {
    if (!value) return;
    lines.unshift('---', `${key}: ${value}`, '---');
  } else {
    const at = lines.findIndex((line, k) => k > 0 && k < end && new RegExp(`^\\s*${key}\\s*:`, 'i').test(line));
    if (at > 0) lines.splice(at, 1, ...(value ? [`${key}: ${value}`] : []));
    else if (value) lines.splice(end, 0, `${key}: ${value}`);
  }
  const {selectionStart: a} = editor.area;
  const before = text().length;
  editor.rewrite(lines.join('\n'));
  const at = Math.max(0, a + text().length - before);
  editor.area.setSelectionRange(at, at);
}

// --- 風格 ---
function themePicker(host, html, chosen, pick, accent = '') {
  host.replaceChildren(...themes.map(theme => {
    const box = mini(html, {theme: theme.id, accent});
    const button = el('button', {type: 'button', className: 's-pick', onclick: () => pick(theme.id)}, box, el('b', {textContent: theme.name}), el('small', {textContent: theme.about}));
    button.setAttribute('aria-pressed', theme.id === chosen);
    button.dataset.id = theme.id;
    return button;
  }));
  host.querySelectorAll('.s-mini').forEach(fitBox);
}
function drawGallery() {
  const first = $('look-page').querySelector('[data-page="first"]').getAttribute('aria-pressed') === 'true';
  themePicker($('gallery'), deck.slides[first ? 0 : current] || '', deck.theme, async id => {
    setMeta('theme', id);
    await render();
    $('gallery').querySelectorAll('.s-pick').forEach(b => b.setAttribute('aria-pressed', b.dataset.id === id));
  }, look().accent);
}
$('look').onclick = async () => {
  await flush();
  const {meta} = deck;
  $('accent-on').checked = !!look().accent;
  $('accent').value = look().accent.length === 7 ? look().accent : '#2b62d9';
  $('transition').value = meta.transition || 'fade';
  $('footer').value = meta.footer || '';
  $('page').checked = !/^(off|no|false)$/i.test(meta.page || '');
  $('look-dialog').showModal();
  drawGallery();
  $('gallery').querySelector('[aria-pressed="true"]')?.scrollIntoView({block: 'nearest'});
};
$('look-page').onclick = event => {
  if (!event.target.dataset.page) return;
  for (const button of $('look-page').children) button.setAttribute('aria-pressed', button === event.target);
  drawGallery();
};
$('accent').onchange = $('accent-on').onchange = async event => {
  if (event.target === $('accent')) $('accent-on').checked = true;
  setMeta('accent', $('accent-on').checked ? `"${$('accent').value}"` : '');
  await render();
  drawGallery();
};
$('transition').onchange = () => setMeta('transition', $('transition').value === 'fade' ? '' : $('transition').value);
$('footer').onchange = () => setMeta('footer', $('footer').value.trim());
$('page').onchange = () => setMeta('page', $('page').checked ? '' : 'off');
document.addEventListener('click', event => {
  if (event.target.matches('[data-close]') || event.target.matches('dialog')) event.target.closest('dialog').close();
});

// --- 選單 ---
function openMenu(anchor, items) {
  const menu = $('menu');
  menu.replaceChildren(...items.map(item => item === '-' ? el('hr') : el('button', {role: 'menuitem', onclick: () => { closeMenu(); item.run(); }},
    ...(item.color ? [el('span', {className: 's-dot', style: `background:${item.color}`})] : []), item.label, ...(item.hint ? [el('small', {textContent: item.hint})] : []))));
  menu.hidden = false;
  menu.anchor = anchor;
  const at = anchor.getBoundingClientRect(), size = menu.getBoundingClientRect();
  menu.style.left = `${Math.max(8, Math.min(at.left, innerWidth - size.width - 8))}px`;
  menu.style.top = `${at.bottom + size.height + 8 < innerHeight ? at.bottom + 4 : Math.max(8, at.top - size.height - 4)}px`;
  menu.querySelector('button').focus();
}
function closeMenu() { if (!$('menu').hidden) { $('menu').hidden = true; $('menu').anchor?.focus(); } }
document.addEventListener('pointerdown', event => { if (!event.target.closest('#menu')) $('menu').hidden = true; });
$('menu').addEventListener('keydown', event => {
  const buttons = [...$('menu').querySelectorAll('button')];
  const step = {ArrowDown: 1, ArrowUp: -1}[event.key];
  if (step) buttons[(buttons.indexOf(document.activeElement) + step + buttons.length) % buttons.length].focus();
  else if (event.key === 'Escape' || event.key === 'Tab') closeMenu();
  else return;
  event.preventDefault();
  event.stopPropagation();
});

const SLIDES = [
  ['一般', '標題和重點', '# 標題\n\n- 第一點\n- 第二點\n- 第三點'],
  ['章節', '只有大標題', '# 章節名稱\n## 說明'],
  ['圖片和文字', '自動左右並排', '# 標題\n\n- 第一點\n- 第二點\n\n![](圖片.png)'],
  ['兩欄', '左右各一塊', '# 標題\n\n### 左邊\n\n- 內容\n\n<!-- col -->\n\n### 右邊\n\n- 內容'],
  ['卡片', '二到四個重點', '# 標題\n\n- 名稱：說明\n- 名稱：說明\n- 名稱：說明'],
  ['程式碼', '', '# 標題\n\n```py\nprint("你好")\n```\n\n> [!重點] 說明'],
  ['引言', '一句話', '> 想強調的一句話\n> — 出處'],
  ['圖表', '由表格產生', '# 標題\n\n<!-- chart: bar -->\n| 月份 | 數量 |\n|---|---|\n| 一月 | 12 |\n| 二月 | 18 |\n| 三月 | 9 |'],
];
const BLOCKS = [
  ['小標題', '###', '### ⟦小標題⟧'], ['清單', '-', '- ⟦第一點⟧\n- 第二點'], ['逐步出現的清單', '* 按一下出現一項', '* ⟦第一點⟧\n* 第二點'],
  ['編號清單', '1.', '1. ⟦第一步⟧\n2. 第二步'], ['待辦清單', '- [ ]', '- [x] ⟦完成的⟧\n- [ ] 還沒做的'], '-',
  ['提示框', '重點、技巧、注意…', '> [!重點] ⟦想強調的事⟧'], ['表格', '', '| ⟦欄位⟧ | 欄位 |\n|---|---|\n| 內容 | 內容 |'],
  ['程式碼', '自動上色', '```py\n⟦print("你好")⟧\n```'], ['引言', '>', '> ⟦引用的話⟧\n> — 出處'], '-',
  ['圖表', 'bar、hbar、line、pie', '<!-- chart: bar -->\n| 月份 | ⟦數量⟧ |\n|---|---|\n| 一月 | 12 |\n| 二月 | 18 |'],
  ['卡片', '', '<!-- cards -->\n- ⟦名稱⟧：說明\n- 名稱：說明'], ['流程', '', '<!-- flow -->\n1. ⟦第一步⟧\n2. 第二步\n3. 第三步'],
  ['時間軸', '', '<!-- timeline -->\n- ⟦2025⟧：發生的事\n- 2026：發生的事'], ['樹狀圖', '', '<!-- tree -->\n- ⟦根⟧\n  - 左\n  - 右'], '-',
  ['分成兩欄', '之後的內容放右邊', '<!-- col -->'], ['按一下才出現', '之後的內容', '<!-- step -->'], ['背景圖或顏色', '', '<!-- bg: ⟦圖片.png⟧ -->'],
  ['講稿', '只有講者看得到', '<!-- note: ⟦講稿⟧ -->'],
];
const COLORS = [['紅', 'red', '#d0393f'], ['橘', 'orange', '#e07b24'], ['黃', 'yellow', '#d9a900'], ['綠', 'green', '#2f9e57'], ['青', 'cyan', '#1595a8'], ['藍', 'blue', '#3a72e0'], ['紫', 'purple', '#8b55d6'], ['粉紅', 'pink', '#d8508f'], ['灰', 'gray', '#808892']];
$('add-slide').onclick = () => openMenu($('add-slide'), SLIDES.map(([label, hint, snippet]) => ({label, hint, run: () => addSlide(deck.slides.length ? current : -1, snippet)})));
$('insert').onclick = () => openMenu($('insert'), BLOCKS.map(item => item === '-' ? item : {label: item[0], hint: item[1], run: () => editor.insertBlock(item[2])}));
$('color').onclick = () => openMenu($('color'), COLORS.map(([label, name, color]) => ({label, color, run: () => {
  const {selectionStart: a, selectionEnd: b} = editor.area;
  const chosen = text().slice(a, b) || '文字';
  editor.replace(a, b, `[${chosen}]{${name}}`, a + 1, a + 1 + chosen.length);
}})));
$('tools').addEventListener('mousedown', event => { if (event.target.closest('button')) event.preventDefault(); });   // 不要讓編輯區失去選取
$('tools').addEventListener('click', event => { const mark = event.target.closest('[data-wrap]')?.dataset.wrap; if (mark) editor.wrap(mark); });
function slideMenu(anchor, k) {
  openMenu(anchor, [
    {label: '複製一份', run: () => addSlide(k, slideText(k).trim())},
    ...(k > 0 ? [{label: '往前移', hint: 'Alt+↑', run: () => moveSlide(k, k - 1)}] : []),
    ...(k < deck.slides.length - 1 ? [{label: '往後移', hint: 'Alt+↓', run: () => moveSlide(k, k + 1)}] : []),
    '-', {label: '刪除', run: () => removeSlide(k)},
  ]);
}
$('layout').onchange = async () => {
  const value = $('layout').value;
  const index = current;
  await flush();
  const old = slideText(index);
  const directive = value && `<!-- layout: ${value} -->`;
  const found = /<!--\s*layout:.*?-->[ \t]*\n?/;
  const fresh = found.test(old) ? old.replace(found, directive && `${directive}\n`) : directive ? `${directive}\n${old.replace(/^\s*\n/, '')}` : old;
  const from = editor.startOf(deck.ranges[index][0]);
  editor.replace(from, from + old.length, fresh, from);
  await render();
};
$('edit-note').onclick = async () => {
  await flush();
  const lines = text().split('\n');
  const [first, last] = deck.ranges[current] || [1, 1];
  for (let line = first; line <= last; line++) if (/<!--\s*note\s*:/.test(lines[line - 1])) { editor.goto(line); return; }
  let end = last;
  while (end > first && !lines[end - 1].trim()) end--;
  editor.insertBlock('<!-- note: ⟦講稿⟧ -->', editor.startOf(end) + lines[end - 1].length);
};
$('prev').onclick = () => goSlide(current - 1, false);
$('next').onclick = () => goSlide(current + 1, false);

// --- 圖片：貼上、拖進來、選檔案都走同一條路 ---
async function addImages(files) {
  const images = [...files].filter(file => file.type.startsWith('image/'));
  if (!images.length) { toast(files.length && [...files].some(f => /\.md$/i.test(f.name)) ? '要開啟簡報，請回到「我的簡報」按「開啟檔案」' : '這不是圖片'); return; }
  const marks = [];
  for (const file of images) {
    const params = new URLSearchParams({path: doc.path, name: file.name || 'image.png'});
    marks.push(`![](${(await api(`image?${params}`, file)).path})`);
  }
  editor.insertBlock(marks.join('\n'));
  toast(`已存進 images 資料夾並插入${images.length > 1 ? ` ${images.length} 張圖片` : ''}`);
}
$('pick-image').onclick = () => $('image-file').click();
$('image-file').onchange = attempt(async event => { const files = [...event.target.files]; event.target.value = ''; await addImages(files); });
document.addEventListener('paste', attempt(async event => {
  if (!doc || $('app').hidden || document.querySelector('dialog[open]')) return;
  const files = [...event.clipboardData.files];
  const plain = event.clipboardData.getData('text/plain');
  // 從 Word、Excel 複製時也會附一張圖，有文字就以文字為主
  if (files.length && !plain) { event.preventDefault(); await addImages(files); return; }
  if (event.target !== editor.area || editor.inCode(editor.area.selectionStart)) return;
  if (/^\s*Begin Object /.test(plain)) {   // Unreal 藍圖節點
    event.preventDefault();
    editor.insertBlock(`\`\`\`BP\n${plain.replace(/\r/g, '').trim()}\n\`\`\``);
  } else if (/<table/i.test(event.clipboardData.getData('text/html')) && plain.includes('\t')) {   // 試算表的儲存格
    event.preventDefault();
    const rows = plain.replace(/\r/g, '').replace(/\n+$/, '').split('\n').map(row => row.split('\t').map(cell => cell.trim().replace(/\|/g, '\\|')));
    const width = Math.max(...rows.map(row => row.length));
    const line = cells => `| ${Array.from({length: width}, (_, k) => cells[k] ?? '').join(' | ')} |`;
    editor.insertBlock([line(rows[0]), `|${'---|'.repeat(width)}`, ...rows.slice(1).map(line)].join('\n'));
  }
}));
const hasFiles = event => !!doc && !$('app').hidden && event.dataTransfer?.types.includes('Files');
document.addEventListener('dragover', event => { if (hasFiles(event)) { event.preventDefault(); $('drop').hidden = false; } });
document.addEventListener('dragleave', event => { if (!event.relatedTarget) $('drop').hidden = true; });
document.addEventListener('drop', attempt(async event => {
  $('drop').hidden = true;
  if (!hasFiles(event)) return;
  event.preventDefault();
  await addImages(event.dataTransfer.files);
}));

// --- 開啟與儲存 ---
function showSaved(error) {
  const label = $('saved');
  label.className = error ? 's-bad' : '';
  label.textContent = error ? error.message : dirty() ? '還沒儲存' : '已儲存';
  document.title = doc ? `${dirty() ? '● ' : ''}${doc.name}` : '我的簡報';
}
function banner(message, ...buttons) {
  const box = $('banner');
  box.hidden = !message;
  box.replaceChildren(message || '', ...buttons.map(([label, run]) => el('button', {className: 's-btn', textContent: label, onclick: () => { banner(''); run(); }})));
}
async function load(path) {
  const data = await api('open', {path});
  doc = {path: data.path, name: data.name, stamp: data.stamp, clean: data.legacy ?? data.text, legacy: data.legacy !== null};
  current = 0;
  latest++;
  deck = {...deck, slides: [], ranges: []};
  $('thumbs').replaceChildren();
  $('home').hidden = true;
  $('app').hidden = false;
  $('filename').textContent = data.name;
  editor.value = data.text;
  editor.area.setSelectionRange(0, 0);
  $('editor').scrollTop = 0;
  banner('');
  if (doc.legacy) {
    banner('這份是舊格式，已經在編輯器裡換成標準 Markdown。按儲存時，原本的檔案會另外備份。', ['知道了', () => {}]);
  }
  const key = `draft:${doc.path}`, draft = JSON.parse(localStorage.getItem(key) || 'null');
  if (draft && draft.text !== data.text && draft.text !== doc.clean) {
    banner('上次有還沒儲存的修改。', ['復原那些修改', () => { editor.rewrite(draft.text); }], ['不用了', () => localStorage.removeItem(key)]);
  } else localStorage.removeItem(key);
  showSaved();
  await render();
  editor.area.focus({preventScroll: true});
}
async function save(force = false) {
  if (!doc) return false;
  const body = text();
  try {
    const {stamp} = await api('save', {path: doc.path, text: body, stamp: doc.stamp, force, backup: doc.legacy});
    Object.assign(doc, {stamp, clean: body, legacy: false});
    localStorage.removeItem(`draft:${doc.path}`);
    if (!$('banner').hidden) banner('');
    showSaved();
    return true;
  } catch (error) {
    if (error.status === 409) conflict();
    else showSaved(new Error(`存不了：${error.message}`));
    return false;
  }
}
function conflict() {
  banner('這個檔案在別的地方被改過，和這裡的內容不一樣。', ['用這裡的內容蓋過去', () => save(true)], ['改用檔案裡的內容', () => { localStorage.removeItem(`draft:${doc.path}`); load(doc.path); }]);
}
// 用其他編輯器改 .md 時，這裡自動跟上
setInterval(async () => {
  if (!doc || document.hidden || !$('banner').hidden) return;
  const path = doc.path;
  try {
    const {stamp} = await api('stat', {path});
    if (!doc || doc.path !== path || !stamp || stamp === doc.stamp) return;
    if (dirty()) { conflict(); return; }
    const data = await api('open', {path});
    if (dirty() || doc?.path !== path) return;
    const {scrollTop} = $('editor'), at = editor.area.selectionStart;
    Object.assign(doc, {stamp: data.stamp, clean: data.legacy ?? data.text, legacy: data.legacy !== null});
    editor.value = data.text;
    editor.area.setSelectionRange(at, at);
    $('editor').scrollTop = scrollTop;
    showSaved();
    await render();
  } catch { /* 下一次再試 */ }
}, 1500);

$('save').onclick = () => save();
$('play').onclick = attempt(async () => {
  const {url} = await api('play', {path: doc.path, text: text()});
  if (!window.open(`${url}#${current + 1}`)) toast('瀏覽器擋住了播放視窗，請允許這個網站開新視窗');
});
$('export').onclick = () => openMenu($('export'), [
  {label: '網頁檔 .html', hint: '一個檔案，到哪都能播', run: () => exportAs('html')},
  {label: 'PDF', hint: '一頁一張', run: () => exportAs('pdf')},
  '-', {label: '打開檔案所在的資料夾', run: attempt(() => api('reveal', {path: doc.path}))},
]);
const exportAs = attempt(async kind => {
  const button = $('export');
  button.disabled = true;
  button.textContent = '匯出中…';
  try {
    const made = await api('export', {path: doc.path, text: text(), kind});
    toast(`已匯出 ${made.name}`, '打開資料夾', attempt(() => api('reveal', {path: made.path})));
  } finally {
    button.disabled = false;
    button.textContent = '匯出 ▾';
  }
});

// --- 我的簡報 ---
async function home() {
  doc = null;
  banner('');
  const data = await api('home');
  themes = data.themes;
  $('app').hidden = true;
  $('home').hidden = false;
  $('folder').textContent = data.folder;
  showSaved();
  const when = new Intl.DateTimeFormat('zh-TW', {dateStyle: 'medium', timeStyle: 'short'});
  $('decks').replaceChildren(...data.decks.map(item => el('button', {className: 's-open', title: item.path, onclick: () => location.hash = encodeURIComponent(item.path)},
    mini(item.cover, item), el('b', {textContent: item.title}), el('small', {textContent: `${item.name}.md・${when.format(item.time * 1000)}`}))));
  if (!data.decks.length) $('decks').append(el('p', {className: 's-empty', textContent: '還沒有簡報。按「新增簡報」開始，或用「開啟檔案」打開現有的 .md。'}));
  $('decks').querySelectorAll('.s-mini').forEach(fitBox);
}
const sure = () => !dirty() || confirm('還有沒儲存的修改，確定要離開嗎？');
$('go-home').onclick = () => location.hash = '';
$('open-file').onclick = async () => {
  try {
    const {path} = await api('pick', {kind: 'file'});
    if (path) location.hash = encodeURIComponent(path);
  } catch (error) {
    const path = error.status === 501 && prompt('請輸入 .md 檔案的完整路徑');
    if (path) location.hash = encodeURIComponent(path.trim().replace(/^"|"$/g, ''));
    else if (error.status !== 501) toast(error.message);
  }
};
$('change-folder').onclick = attempt(async () => { if ((await api('pick', {kind: 'folder'})).path) await home(); });

let newTheme = 'night';
const drawNew = () => {
  const name = el('i', {textContent: $('new-name').value.trim() || '簡報名稱'}).innerHTML;
  const short = name.length <= 7 ? ' short' : '';
  themePicker($('new-gallery'), `<section class="slide layout-cover${short}"><div class="deco"></div><header class="head"><h2 class="title">${name}</h2><p class="subtitle">副標題</p></header><div class="body"><div class="fit"></div></div></section>`,
    newTheme, id => { newTheme = id; $('new-gallery').querySelectorAll('.s-pick').forEach(b => b.setAttribute('aria-pressed', b.dataset.id === id)); });
};
$('new-deck').onclick = () => { $('new-error').textContent = ''; $('new-name').value = ''; $('new-dialog').showModal(); drawNew(); $('new-name').focus(); };
$('new-name').oninput = drawNew;
$('new-form').onsubmit = async event => {
  event.preventDefault();
  try {
    const made = await api('new', {name: $('new-name').value, theme: newTheme});
    $('new-dialog').close();
    location.hash = encodeURIComponent(made.path);
  } catch (error) { $('new-error').textContent = error.message; }
};

// --- 鍵盤、分隔線、網址 ---
document.addEventListener('keydown', event => {
  if (!doc || $('app').hidden || document.querySelector('dialog[open]')) return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') { event.preventDefault(); save(); }
  else if (event.key === 'F5') { event.preventDefault(); $('play').click(); }
});
const setSplit = percent => { const value = `${Math.max(25, Math.min(70, percent))}%`; $('work').style.setProperty('--view', value); localStorage.setItem('split', value); };
$('work').style.setProperty('--view', localStorage.getItem('split') || '46%');
$('split').onpointerdown = event => { $('split').setPointerCapture(event.pointerId); $('split').classList.add('s-on'); };
$('split').onpointermove = event => { if ($('split').hasPointerCapture(event.pointerId)) setSplit((innerWidth - event.clientX) / innerWidth * 100); };
$('split').onpointerup = () => $('split').classList.remove('s-on');
$('split').onkeydown = event => {
  const step = {ArrowLeft: 3, ArrowRight: -3}[event.key];
  if (step) setSplit(parseFloat($('work').style.getPropertyValue('--view')) + step);
};

let opened = '';
async function route() {
  const path = decodeURIComponent(location.hash.slice(1));
  if (doc && path === doc.path) return;
  if (!sure()) { history.replaceState(null, '', `#${encodeURIComponent(doc.path)}`); return; }
  if (doc) localStorage.removeItem(`draft:${doc.path}`);
  try {
    if (!path || !themes.length) await home();
    if (path) await load(path);
    opened = path;
  } catch (error) {
    toast(error.message);
    if (path && path !== opened) { history.replaceState(null, '', '#'); await home().catch(() => {}); }
  }
}
addEventListener('hashchange', route);
addEventListener('beforeunload', event => { if (dirty()) event.preventDefault(); });
const ping = () => api(`ping?id=${pageId}`).catch(() => showSaved(new Error('程式已經關閉。請先複製內容，再重新開啟 briefgen')));
ping();
setInterval(ping, 5000);
addEventListener('pagehide', () => navigator.sendBeacon(`api/bye?id=${pageId}`));
addEventListener('pageshow', event => event.persisted && ping());
route();
