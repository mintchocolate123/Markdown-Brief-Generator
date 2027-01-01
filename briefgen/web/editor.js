// Markdown 編輯器：透明的 textarea 疊在上色的文字上面，所以輸入法、復原、選取都是瀏覽器原生的行為
class MarkdownEditor {
  constructor(host, {onChange, onCursor}) {
    host.innerHTML = '<div class="e-page"><pre class="e-paint" aria-hidden="true"></pre><textarea class="e-text" spellcheck="false" aria-label="Markdown 原始碼"></textarea></div>';
    this.host = host;
    this.paint = host.querySelector('.e-paint');
    this.area = host.querySelector('.e-text');
    this.lines = [];
    this.area.addEventListener('input', () => { this.draw(); onChange(); });
    this.area.addEventListener('keydown', event => this.keydown(event));
    document.addEventListener('selectionchange', () => { if (document.activeElement === this.area) this.markLine() && onCursor(); });
  }

  get value() { return this.area.value; }
  set value(text) {
    this.area.value = text;
    this.lines = [];
    this.paint.replaceChildren();
    this.draw();
  }
  get line() { return this.lineAt(this.area.selectionStart); }   // 從 1 開始
  lineAt(position) {
    let count = 1;
    for (let at = this.value.indexOf('\n'); at !== -1 && at < position; at = this.value.indexOf('\n', at + 1)) count++;
    return count;
  }
  startOf(line) {
    let at = 0;
    for (let k = 1; k < line; k++) {
      const next = this.value.indexOf('\n', at);
      if (next === -1) return this.value.length;
      at = next + 1;
    }
    return at;
  }

  // --- 修改文字：透過 insertText，Ctrl+Z 可以復原 ---
  replace(from, to, text, selectFrom, selectTo) {
    this.area.focus({preventScroll: true});
    this.area.setSelectionRange(from, to);
    const before = this.value;
    if (from !== to || text) {
      const done = text ? document.execCommand('insertText', false, text) : document.execCommand('delete');
      if (!done || this.value === before && before.slice(from, to) !== text) {
        this.area.setRangeText(text, from, to, 'end');
        this.area.dispatchEvent(new Event('input'));
      }
    }
    if (selectFrom !== undefined) this.area.setSelectionRange(selectFrom, selectTo ?? selectFrom);
  }
  // 換成整份新文字，但只動到真正不同的那一段
  rewrite(text) {
    const old = this.value;
    if (old === text) return;
    let head = 0, tail = 0;
    const most = Math.min(old.length, text.length);
    while (head < most && old[head] === text[head]) head++;
    while (tail < most - head && old[old.length - 1 - tail] === text[text.length - 1 - tail]) tail++;
    this.replace(head, old.length - tail, text.slice(head, text.length - tail));
  }
  wrap(mark) {
    const {selectionStart: a, selectionEnd: b} = this.area;
    const text = this.value.slice(a, b), n = mark.length;
    if (text && this.value.slice(a - n, a) === mark && this.value.slice(b, b + n) === mark) this.replace(a - n, b + n, text, a - n, b - n);
    else this.replace(a, b, mark + text + mark, a + n, b + n);
  }
  // 插入獨立的區塊，前後自動空一行；snippet 裡用 ⟦⟧ 標出要選取的文字
  insertBlock(snippet, at = this.area.selectionEnd) {
    const text = this.value;
    const end = text.indexOf('\n', at) === -1 ? text.length : text.indexOf('\n', at);
    const start = text.lastIndexOf('\n', at - 1) + 1;
    const blank = !text.slice(start, end).trim();
    const from = blank ? start : end;
    const before = text.slice(0, from), after = text.slice(end);
    const lead = !before || /\n[ \t]*\n$/.test(before) ? '' : before.endsWith('\n') ? '\n' : '\n\n';
    const trail = !after ? '\n' : !after.trim() ? '' : /^\n[ \t]*\n/.test(after) ? '' : '\n';
    const a = snippet.indexOf('⟦'), b = snippet.indexOf('⟧') - 1;
    const clean = snippet.replace(/[⟦⟧]/g, '');
    const base = from + lead.length;
    this.replace(from, end, lead + clean + trail, base + (a < 0 ? clean.length : a), base + (a < 0 ? clean.length : b));
    this.reveal(this.line);
  }

  // --- 移動 ---
  goto(line, focus = true) {
    const at = this.startOf(line);
    if (focus) this.area.focus({preventScroll: true});
    this.area.setSelectionRange(at, at);
    this.markLine();
    this.reveal(line, true);
  }
  reveal(line, top = false) {
    const row = this.paint.children[line - 1];
    if (!row) return;
    const y = row.offsetTop, view = this.host;
    if (top) view.scrollTop = y - 14;
    else if (y < view.scrollTop || y + row.offsetHeight > view.scrollTop + view.clientHeight) view.scrollTop = y - view.clientHeight / 2;
  }
  markLine() {
    const line = this.line;
    if (line === this.marked) return false;
    this.paint.children[this.marked - 1]?.classList.remove('e-now');
    this.paint.children[line - 1]?.classList.add('e-now');
    this.marked = line;
    return true;
  }

  keydown(event) {
    if (event.isComposing) return;
    const {selectionStart: a, selectionEnd: b} = this.area;
    const start = this.value.lastIndexOf('\n', a - 1) + 1;
    const head = this.value.slice(start, a);
    if (event.ctrlKey || event.metaKey) {
      const mark = {b: '**', i: '*'}[event.key.toLowerCase()];
      if (mark && !event.shiftKey && !event.altKey) { event.preventDefault(); this.wrap(mark); }
      return;
    }
    if (event.key === 'Enter' && a === b && !event.shiftKey) {
      const item = head.match(/^(\s*)([-*+]|(\d+)([.)])|>)(\s+\[[ xX]\])?(\s+)(.*)$/);
      if (!item || this.inCode(a)) return;
      event.preventDefault();
      if (!item[7] && !this.value.slice(a).match(/^[^\n]/)) this.replace(start, a, '');   // 空的項目再按一次 Enter 就結束清單
      else this.replace(a, a, `\n${item[1]}${item[3] ? +item[3] + 1 + item[4] : item[2]}${item[5] ? ' [ ]' : ''}${item[6]}`);
      this.reveal(this.line);
    } else if (event.key === 'Tab') {
      const list = /^\s*([-*+]|\d+[.)])\s/.test(this.value.slice(start));
      if (!list && a === b && !event.shiftKey && !this.inCode(a)) return;   // 一般文字裡的 Tab 仍然可以離開編輯區
      event.preventDefault();
      if (a === b && !list && !event.shiftKey) { this.replace(a, a, '    '); return; }
      const end = this.value.indexOf('\n', b) === -1 ? this.value.length : this.value.indexOf('\n', b);
      const old = this.value.slice(start, end);
      const unit = list ? '  ' : '    ';
      const text = event.shiftKey ? old.replace(new RegExp(`^ {1,${unit.length}}`, 'gm'), '') : old.replace(/^(?=.)/gm, unit);
      if (text === old) return;
      const first = text.indexOf('\n') === -1 ? text.length - old.length : text.split('\n')[0].length - old.split('\n')[0].length;
      this.replace(start, end, text, Math.max(start, a + first), a === b ? Math.max(start, a + first) : start + text.length);
    }
  }
  inCode(position) { return this.lines[this.lineAt(position) - 1]?.before !== ''; }

  // --- 上色：只重畫有變的行 ---
  draw() {
    const texts = this.value.split('\n');
    const old = this.lines, next = [];
    let state = '';
    for (const text of texts) {
      const after = MarkdownEditor.stateAfter(text, state);
      next.push({text, before: state, after});
      state = after;
    }
    const same = (a, b) => a && b && a.text === b.text && a.before === b.before;
    let head = 0, tail = 0;
    while (head < next.length && same(old[head], next[head])) head++;
    while (tail < next.length - head && tail < old.length - head && same(old[old.length - 1 - tail], next[next.length - 1 - tail])) tail++;
    const rows = this.paint.children;
    const stop = rows[old.length - tail] || null;
    while (rows[head] && rows[head] !== stop) rows[head].remove();
    const fresh = document.createDocumentFragment();
    for (const line of next.slice(head, next.length - tail)) {
      const row = document.createElement('div');
      row.className = line.before || line.text.match(/^\s*(```|~~~)/) ? 'e-row e-code' : /^---\s*$/.test(line.text) ? 'e-row e-rule' : 'e-row';
      row.innerHTML = line.before ? MarkdownEditor.escape(line.text) : MarkdownEditor.color(line.text);
      fresh.append(row);
    }
    this.paint.insertBefore(fresh, stop);
    this.lines = next;
    this.marked = 0;
    for (const row of this.paint.querySelectorAll('.e-now')) row.classList.remove('e-now');
    this.markLine();
  }
  static stateAfter(text, state) {
    const fence = text.match(/^\s*(`{3,}|~{3,})(.*)$/);
    if (!fence) return state;
    if (!state) return fence[1];
    return fence[1][0] === state[0] && fence[1].length >= state.length && !fence[2].trim() ? '' : state;
  }
  static escape(text) { return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  static color(text) {
    const esc = MarkdownEditor.escape;
    const tag = (name, value) => `<span class="e-${name}">${esc(value)}</span>`;
    if (/^#{1,6}\s/.test(text)) return tag('head', text);
    if (/^\s*<!--/.test(text)) return tag('note', text);
    if (/^\s*(```|~~~)/.test(text)) return tag('note', text);
    let out = '';
    const lead = text.match(/^(\s*(?:[-*+]|\d+[.)])\s+(?:\[[ xX]\]\s)?|\s*>\s?(?:\[![^\]]+\])?)/);
    if (lead) { out = tag('mark', lead[0]); text = text.slice(lead[0].length); }
    const pattern = /(`+[^`]*`+)|(!?\[[^\]]*\]\([^)]*\)|!\[\[[^\]]*\]\])|(\*\*[^*]+\*\*|==[^=]+==|~~[^~]+~~|\*[^*\s][^*]*\*)|(\{[^{}]+\})|(<!--.*?-->|<\/?[a-z][^>]*>)/g;
    let at = 0;
    for (const match of text.matchAll(pattern)) {
      out += esc(text.slice(at, match.index)) + tag(match[1] ? 'inline' : match[2] ? 'link' : match[3] ? 'strong' : match[4] ? 'attr' : 'note', match[0]);
      at = match.index + match[0].length;
    }
    return out + esc(text.slice(at));
  }
}
