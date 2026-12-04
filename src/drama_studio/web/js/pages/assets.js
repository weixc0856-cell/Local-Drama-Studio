import { get, mediaUrl, thumbUrl } from '../api.js';
import {
  esc, fmtBytes, errorBox, emptyState, pageHead,
} from '../ui.js';
import { openPreview } from '../preview.js';

const TYPES = [
  ['', '全部'], ['image', '图片'], ['video', '视频'], ['audio', '音频'],
  ['subtitle', '字幕'], ['font', '字体'],
];

let localState = { type: '', query: '', items: [] };

function matches(item) {
  if (localState.type && item.type !== localState.type) return false;
  if (localState.query) {
    const q = localState.query.toLowerCase();
    if (!item.path.toLowerCase().includes(q)) return false;
  }
  return true;
}

function grid(items) {
  if (!items.length) return emptyState('没有匹配的素材', localState.query ? '试试其他搜索词。' : '该分类暂无已收录素材。');
  return `<div class="asset-grid">${items.map((item) => `
    <div class="asset" data-path="${esc(item.path)}">
      ${item.type === 'image' || item.type === 'video'
        ? `<div class="asset-thumb" style="background-image:url('${thumbUrl(item.path, 360)}')">
            ${item.referenced ? '<span class="ref-flag">引用</span>' : ''}</div>`
        : item.type === 'font' ? `<div class="asset-thumb"><span data-font-sample>山水 Aa</span></div>`
        : `<div class="asset-thumb"><span style="font-size:18px;color:var(--faint)">${
            { audio: '♪', subtitle: '字', text: 'T', json: '{ }', font: 'Aa', log: '⋯' }[item.type] || '·'}</span>
            ${item.referenced ? '<span class="ref-flag">引用</span>' : ''}</div>`}
      <div class="asset-body">
        <div class="asset-name" title="${esc(item.path)}">${esc(item.name)}</div>
        <div class="asset-meta">
          <span>${esc(item.type)}</span><span>${esc(fmtBytes(item.size))}</span>
          <span>· ${esc(item.category || '')}</span>
          ${item.episode_id ? `<span>· ${esc(item.episode_id)}</span>` : ''}
          ${item.temporary ? '<span>· 临时</span>' : ''}
        </div>
      </div>
    </div>`).join('')}</div>`;
}

const fontPreviews = new Map();

async function previewFont(sample, path) {
  if (!fontPreviews.has(path)) {
    const family = `studio-asset-font-${fontPreviews.size}`;
    const face = new FontFace(family, `url("${mediaUrl(path)}")`);
    fontPreviews.set(path, face.load().then((loaded) => {
      document.fonts.add(loaded);
      return family;
    }, () => null));
  }
  const family = await fontPreviews.get(path);
  if (family) sample.style.fontFamily = family;
  else sample.title = '字体文件无法在浏览器中预览';
}

export default {
  async render(view, params) {
    let data;
    try {
      data = await get('/api/assets?reusable_only=true&limit=1200');
    } catch (err) { view.innerHTML = errorBox(err); return; }
    localState.items = data.items || [];
    localState.formalTotal = data.formal_total || 0;
    localState.truncated = Boolean(data.truncated);
    localState.type = params.type || localState.type || '';
    localState.query = params.q || '';

    const draw = () => {
      const items = localState.items.filter(matches);
      view.querySelector('#asset-grid').innerHTML = grid(items);
      const note = localState.truncated ? '（已达显示上限）' : '';
      view.querySelector('#asset-count').textContent =
        `${items.length} 个匹配 · 共 ${localState.formalTotal} 个可复用素材${note}`;
      const byPath = new Map(items.map((item) => [item.path, item]));
      view.querySelectorAll('[data-path]').forEach((el) => {
        const item = byPath.get(el.dataset.path);
        const sample = el.querySelector('[data-font-sample]');
        if (sample) previewFont(sample, item.path);
        el.addEventListener('click', () => openPreview(item));
      });
    };

    view.innerHTML = `
      ${pageHead('素材库', '集中查看素材目录和生产清单引用的媒体。')}
      <div class="panel mb16">
        <div class="panel-body">
          <div class="row wrap" style="justify-content:space-between">
            <div class="chips" id="type-chips">
              ${TYPES.map(([value, label]) => `<button class="chip ${localState.type === value ? 'active' : ''}"
                data-type="${value}">${label}</button>`).join('')}
            </div>
            <div class="row">
              <input class="input" id="asset-search" placeholder="搜索文件名 / 路径" value="${esc(localState.query)}"
                style="width:260px">
              <a href="#/archive">查看作品与试跑</a>
            </div>
          </div>
          <div class="tiny muted mt8" id="asset-count"></div>
        </div>
      </div>
      <div id="asset-grid"></div>`;

    draw();

    view.querySelectorAll('[data-type]').forEach((btn) => {
      btn.addEventListener('click', () => {
        localState.type = btn.dataset.type;
        view.querySelectorAll('[data-type]').forEach((b) => b.classList.toggle('active', b === btn));
        draw();
      });
    });
    let debounce = null;
    view.querySelector('#asset-search').addEventListener('input', (event) => {
      clearTimeout(debounce);
      debounce = setTimeout(() => { localState.query = event.target.value.trim(); draw(); }, 200);
    });
  },
};
