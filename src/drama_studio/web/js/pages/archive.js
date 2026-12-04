import { get } from '../api.js';
import { esc, errorBox } from '../ui.js';
import { mountAudioReview } from '../audio-review.js';

const areas = { '': '全部', experiment: '实验', delivery: '交付', reference: '参考' };
const kinds = { image: '图片', video: '视频', audio: '音频', svg: 'SVG', document: '文档', note: '笔记' };
const topics = [
  [/editorial|global-beauties|supermodel|gothic/, '人像与选角'],
  [/style-tests|healing-styles|vivid-color|journal|prompt-ab/, '风格与提示词'],
  [/video|wan|long-shots|reel|bte|luoshenfu|cloud-palace|reference-films/, '视频与镜头'],
  [/ambient|music|audio/, '声音与音乐'],
  [/pipeline|benchmark|image|flux|smoke|upscale|controlnet/, '模型与制作流程'],
];
const featured = [
  ['deliver/images/editorial-portraits/20261203-issue-01', '人像交付 01'],
  ['deliver/images/editorial-portraits/20261203-issue-02', '人像交付 02'],
];
const params = (values) => new URLSearchParams(Object.entries(values).filter(([, value]) => value)).toString();
const href = (values) => esc('#/archive?' + params(values));
const endpoint = (name, values) => '/api/catalog/' + name + '?' + params(values);
const file = (path, width) => esc(endpoint('file', { path, width }));
const basename = (path) => path.split('/').at(-1);
const date = (day) => (day || '').replace(/^(\d{4})(\d{2})(\d{2})$/, '$1.$2.$3');
const title = (run) => featured.find(([path, , group]) => path === run.path && !group)?.[1] || [run.series, run.topic].filter(Boolean).join(' / ');
const tile = (path, kind) => kind === 'image'
  ? `<img src="${file(path, 480)}" loading="lazy" alt="">`
  : `<span>${esc(kinds[kind] || '浏览批次')}</span>`;
const card = (url, name, meta, preview, kind) => `
  <a class="archive-card" href="${url}">
    <div class="archive-tile">${tile(preview, kind)}</div>
    <strong>${esc(name)}</strong><small>${esc(meta)}</small>
  </a>`;

function home(data, filters) {
  const { area = '', q = '', topic = '', order = '' } = filters;
  const runs = data.runs || [];
  const labelFor = (run) => topics.find(([pattern]) => pattern.test(run.topic))?.[1] || '其他主题';
  const filtered = runs.filter((run) => !topic || labelFor(run) === topic);
  const grouped = new Map();
  for (const run of filtered) {
    const label = order === 'date' ? date(run.day) || '日期未标记' : labelFor(run);
    if (!grouped.has(label)) grouped.set(label, []);
    grouped.get(label).push(run);
  }
  const cards = ([label, rows]) => `<section class="archive-section"><h2>${esc(label)}</h2><div class="archive-grid">${rows.map((run) =>
    card(href({ run: run.path, area, topic, order }), title(run), `${date(run.day)} · ${areas[run.area]}`, run.cover, run.cover ? 'image' : run.media)
  ).join('')}</div></section>`;
  return `
    <header class="archive-heading"><h1>作品档案</h1>
      <form data-archive-search><label for="archive-query">搜索作品与复盘</label>
        <div class="archive-search"><input id="archive-query" name="q" value="${esc(q)}" placeholder="人名、风格或日期" type="search"><button>搜索</button></div>
      </form>
    </header>
    <nav class="archive-tabs" aria-label="档案分类">${Object.entries(areas).map(([value, label]) =>
      `<a aria-current="${area === value ? 'page' : 'false'}" href="${href({ area: value, q, order })}">${label}</a>`
    ).join('')}</nav>
    ${data.results ? `<section class="archive-section"><h2>搜索结果</h2>
      ${data.truncated ? '<p>显示前 120 条结果，可按分类缩小范围。</p>' : ''}
      <div class="archive-grid">${data.results.map((item) => card(
        href({ item: item.path, run: item.run_path, area, q }), item.label || basename(item.path),
        `${date(item.day)} · ${item.topic}`, item.path, item.kind
      )).join('') || '<p>没有找到匹配的条目。</p>'}</div></section>` : `
      ${!area && !topic ? `<section class="archive-section"><h2>常看批次</h2><div class="archive-featured">${featured
        .map(([path, name, group]) => ({ run: runs.find((run) => run.path === path), name, group }))
        .filter(({ run }) => run)
        .map(({ run, name, group }) => card(href({ run: run.path, group }), name, date(run.day), run.cover, run.cover ? 'image' : run.media)).join('')}</div></section>` : ''}
      <nav class="archive-tabs" aria-label="组织方式">
        <a aria-current="${order !== 'date' && !topic ? 'page' : 'false'}" href="${href({ area })}">按主题</a>
        <a aria-current="${order === 'date' ? 'page' : 'false'}" href="${href({ area, order: 'date' })}">按日期</a>
        ${[...new Set(runs.map(labelFor))].map((value) =>
          `<a aria-current="${topic === value ? 'page' : 'false'}" href="${href({ area, topic: value })}">${esc(value)}</a>`
        ).join('')}
      </nav>
      ${[...grouped].map(cards).join('') || '<p>此分类暂无批次。</p>'}
    `}`;
}

function batch(data, route) {
  const { run, items, notes, groups, more } = data;
  const { group = '', offset = '0', ...rest } = route;
  const parent = group.split('/').slice(0, -1).join('/');
  const start = Number(offset) || 0;
  const boards = !group && start === 0 ? items.filter((item) => item.path.includes('/boards/')) : [];
  const makeCards = (rows) => rows.map((item) => card(
    href({ ...route, item: item.path }), item.label || basename(item.path),
    item.path.slice(run.path.length + 1).split('/').slice(0, -1).join(' / '), item.path, item.kind
  )).join('');
  return `
    <a class="archive-back" href="${href({ area: route.area, topic: route.topic, order: route.order, q: route.q })}">返回档案</a>
    <header class="archive-heading"><div><p>${esc(areas[run.area])} · ${esc(date(run.day))}</p><h1>${esc(title(run))}</h1></div></header>
    ${notes.length ? `<nav class="archive-tabs" aria-label="复盘资料">${notes.map(({ path }) =>
      `<a href="${href({ ...route, item: path })}">${esc(path.endsWith('/README.md') ? '批次说明' : basename(path))}</a>`
    ).join('')}</nav>` : ''}
    ${boards.length ? `<section class="archive-section"><h2>对照板</h2><div class="archive-grid">${makeCards(boards)}</div></section>` : ''}
    <section class="archive-section"><h2>${esc(group || '批次作品')}</h2>
      <nav class="archive-tabs" aria-label="批次分组">
        ${group ? `<a href="${href({ ...rest, group: parent })}">上一级</a>` : ''}
        ${groups.map(({ name, count }) => `<a href="${href({ ...rest, group: [group, name].filter(Boolean).join('/') })}">${esc(name)} <small>${count}</small></a>`).join('')}
      </nav>
      <div class="archive-grid">${makeCards(items.filter((item) => !boards.includes(item))) || '<p>此页没有其他作品。</p>'}</div>
      <nav class="archive-tabs" aria-label="分页">
        ${start ? `<a href="${href({ ...route, offset: Math.max(0, start - 48) })}">上一页</a>` : ''}
        ${more ? `<a href="${href({ ...route, offset: start + 48 })}">下一页</a>` : ''}
      </nav>
    </section>`;
}

function detail({ item, related }, route, siblings) {
  const { item: _, ...back } = route;
  const i = siblings.findIndex(({ path }) => path === item.path);
  const source = file(item.path);
  const player = {
    image: `<img src="${source}" alt="${esc(item.label || basename(item.path))}">`,
    svg: `<img src="${source}" alt="${esc(basename(item.path))}">`,
    video: `<video src="${source}" controls preload="metadata"></video>`,
    audio: `<audio src="${source}" controls preload="metadata"></audio>
      <p><span data-audio-duration></span> <button type="button" data-load-waveform>显示波形</button></p>
      <canvas data-audio-waveform width="560" height="80" aria-label="音频波形" hidden></canvas>`,
    document: `<a href="${source}" target="_blank" rel="noopener">打开文档</a>`,
  }[item.kind];
  return `
    <nav class="archive-tabs" aria-label="条目导航">
      ${back.q ? `<a href="${href({ q: back.q, area: back.area })}">返回搜索</a>` : ''}
      <a href="${href({ ...back, run: item.run_path })}">返回批次</a>
      ${i > 0 ? `<a href="${href({ ...route, item: siblings[i - 1].path })}">上一项</a>` : ''}
      ${i >= 0 && i + 1 < siblings.length ? `<a href="${href({ ...route, item: siblings[i + 1].path })}">下一项</a>` : ''}
    </nav>
    <header class="archive-heading"><h1>${esc(item.label || basename(item.path))}</h1></header>
    <div class="archive-detail">
      <div class="archive-stage">${player || `<pre>${esc(item.text || '无文本预览')}</pre>`}</div>
      <aside><h2>作品资料</h2><p class="archive-path">${esc(item.path)}</p>
      ${player ? `<a href="${source}" target="_blank" rel="noopener">打开源文件</a>` : ''}
      ${item.kind === 'audio' ? `<form data-listening-review>
        <h2>听感验收</h2><label>结论 <select name="verdict"><option value="accepted">通过</option><option value="needs_work">待改进</option></select></label>
        <p><label>备注 <textarea name="note" maxlength="2000"></textarea></label></p>
        <button>保存</button> <output aria-live="polite"></output>
      </form>` : ''}
      ${related.map(({ path, role, text }) => `<details ${role === 'prompt' ? 'open' : ''}>
        <summary>${({ prompt: '提示词', workflow: '工作流', record: '运行记录' })[role] || esc(role)} · ${esc(basename(path))}</summary>
        ${text ? `<button type="button" data-archive-copy>复制预览文本</button><pre>${esc(text)}</pre>` : '<p>无文本预览</p>'}
      </details>`).join('')}
      ${player && !related.length ? '<p>目录库暂无关联提示词或工作流。</p>' : ''}</aside>
    </div>`;
}

export default {
  async render(view, route) {
    const archive = document.createElement('div');
    archive.className = 'archive';
    archive.addEventListener('error', (event) => {
      const image = event.target;
      if (!(image instanceof HTMLImageElement)) return;
      const fallback = document.createElement('span');
      fallback.textContent = image.closest('.archive-tile') ? '暂无缩略图' : '图片无法预览，可尝试打开源文件。';
      image.replaceWith(fallback);
    }, true);
    view.replaceChildren(archive);
    archive.textContent = '正在读取目录库…';
    const { item, run, group, offset, area, q } = route;
    const batchUrl = endpoint('run', { path: run, group, offset });
    try {
      if (item) {
        const [entry, context] = await Promise.all([
          get(endpoint('item', { path: item })),
          q ? get(endpoint('runs', { area, q })) : run ? get(batchUrl) : null,
        ]);
        archive.innerHTML = detail(entry, route, context?.items || context?.results || []);
        if (entry.item.kind === 'audio') void mountAudioReview(archive, entry.item.path);
      } else if (run) {
        archive.innerHTML = batch(await get(batchUrl), route);
      } else {
        archive.innerHTML = home(await get(endpoint('runs', { area, q })), route);
      }
    } catch (error) {
      archive.innerHTML = `<h1>作品档案</h1>${errorBox(error)}<p>可用项目 Python 环境运行 <code>python scripts/studio_catalog.py rebuild</code> 刷新目录库。</p>`;
    }
    archive.querySelector('[data-archive-search]')?.addEventListener('submit', (event) => {
      event.preventDefault();
      const query = String(new FormData(event.currentTarget).get('q')).trim();
      location.hash = '#/archive?' + params({ area, q: query });
    });
    archive.querySelectorAll('[data-archive-copy]').forEach((button) => button.addEventListener('click', async () => {
      try {
        await navigator.clipboard.writeText(button.nextElementSibling.textContent);
        button.textContent = '已复制';
      } catch {
        button.textContent = '复制失败，可手动选中文本';
      }
    }));
  },
};
