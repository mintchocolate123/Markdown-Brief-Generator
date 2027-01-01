// 讓一張投影片的內容剛好放進畫布：先縮小字級，太擠時改成兩欄，還是放不下才捲動
const MIN_ZOOM = 0.5;

function fitSlide(slide) {
  const body = slide.querySelector('.body');
  const fit = slide.querySelector('.fit');
  if (!body || !fit) return {zoom: 1, overflow: false};
  body.classList.remove('scrolls');
  fit.classList.remove('auto-cols');
  fit.style.zoom = '';
  fit.style.marginTop = '';

  // 樹狀圖比版面寬時，先單獨縮到一樣寬
  slide.querySelectorAll('.shrink').forEach(box => {
    const inner = box.firstElementChild;
    inner.style.zoom = '';
    if (inner.scrollWidth > box.clientWidth) inner.style.zoom = Math.max(.3, box.clientWidth / inner.scrollWidth * .99);
  });

  const free = slide.matches('.layout-cover, .layout-section');
  const limit = () => free ? body.getBoundingClientRect().bottom <= slide.getBoundingClientRect().bottom + 1
    : body.scrollHeight <= body.clientHeight + 1 && body.scrollWidth <= body.clientWidth + 1;
  const best = low => {
    fit.style.zoom = '';
    if (limit()) return 1;
    let high = 1;
    for (let k = 0; k < 7; k++) {
      const middle = (low + high) / 2;
      fit.style.zoom = middle;
      if (limit()) low = middle; else high = middle;
    }
    return low;
  };

  let zoom = best(.3);
  // 內容很少時放大一點，不要只縮在上半部
  if (zoom === 1 && slide.matches('.layout-default, .layout-center, .layout-image-left, .layout-image-right')) {
    for (let larger = 1.36; larger > 1.02; larger -= .04) {
      fit.style.zoom = larger;
      if (limit() && fit.getBoundingClientRect().height <= body.getBoundingClientRect().height * .84) { zoom = larger; break; }
    }
  }
  const splittable = slide.matches('.layout-default') && fit.children.length >= 3 && !fit.querySelector(':scope > .cols');
  if (zoom < .78 && splittable) {
    fit.classList.add('auto-cols');
    const wide = best(.3);
    if (wide > zoom * 1.12) zoom = wide;
    else fit.classList.remove('auto-cols');
  }
  const overflow = zoom < MIN_ZOOM;
  if (overflow) {
    fit.classList.remove('auto-cols');
    body.classList.add('scrolls');
    zoom = .74;
  }
  fit.style.zoom = zoom === 1 ? '' : zoom;
  // 剩下的空白分一些到上方，內容不會全部擠在頂端
  if (zoom >= 1 && slide.matches('.layout-default, .layout-image-left, .layout-image-right') && slide.querySelector('.head')) {
    const scale = body.getBoundingClientRect().height / body.offsetHeight || 1;
    const spare = body.clientHeight - fit.getBoundingClientRect().height / scale - 20;
    if (spare > 60) fit.style.marginTop = `${Math.min(spare * .36, 90) / zoom}px`;
  }
  return {zoom, overflow};
}

// 複製程式碼：沒有 Clipboard API（例如用區網 IP 開啟）時退回 execCommand，都失敗就選取文字讓人自己按 Ctrl+C
async function copyCode(button) {
  const box = button.closest('.code');
  const source = box.querySelector('.source') || box.querySelector('pre code');
  const text = source.textContent.replace(/\n$/, '');
  const label = button.dataset.label ||= button.textContent;
  let ok = false;
  try {
    await navigator.clipboard.writeText(text);
    ok = true;
  } catch {
    const area = Object.assign(document.createElement('textarea'), {value: text});
    area.style.cssText = 'position:fixed;left:-9999px;top:0';
    document.body.append(area);
    area.select();
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    area.remove();
  }
  if (!ok) getSelection().selectAllChildren(box.querySelector('pre:not([hidden])') || source);
  button.textContent = ok ? '已複製' : '複製失敗，請按 Ctrl+C';
  button.classList.toggle('ok', ok);
  button.classList.toggle('fail', !ok);
  clearTimeout(button.timer);
  button.timer = setTimeout(() => {
    button.textContent = label;
    button.classList.remove('ok', 'fail');
  }, 1800);
}
document.addEventListener('click', event => {
  const button = event.target.closest('.code .copy');
  if (button) copyCode(button);
});

// 圖片載入失敗時說明是哪一張，不要只留一個破圖圖示
document.addEventListener('error', event => {
  const image = event.target;
  if (!(image instanceof HTMLImageElement) || !image.closest('.slide')) return;
  const note = Object.assign(document.createElement('span'), {className: 'missing', textContent: `圖片載入失敗：${image.getAttribute('src').slice(0, 90)}`});
  image.replaceWith(note);
}, true);
