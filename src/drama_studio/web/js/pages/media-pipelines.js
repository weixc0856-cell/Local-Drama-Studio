import { get, post } from '../api.js';
import { esc } from '../ui.js';
import { mountAudioPreview } from '../audio-review.js';

const kinds = { image: '图像', video: '视频', foley: '拟音', music: '配乐与人声' };
const labels = {
  prompt: '提示词', negative_prompt: '反向提示词', seed: '种子', width: '宽度', height: '高度',
  frames: '帧数', fps: '帧率', input_image: '输入图相对路径', duration_sec: '生成时长（秒）',
  output_duration_sec: '循环拼接目标时长（可选，超过 47 秒）', bpm: 'BPM', key_scale: '调性',
  time_signature: '拍号', vocal_language: '人声语言', lyrics: '歌词（可用 [verse]、[chorus]、[outro]）',
};
const terminal = new Set(['SUCCEEDED', 'FAILED', 'CANCELLED', 'BLOCKED']);
const artifactLink = (path) => '#/archive?' + new URLSearchParams({ item: path });
const file = (path, width) => '/api/catalog/file?' + new URLSearchParams(width ? { path, width } : { path });

function control(name, value) {
  const body = name === 'vocal_language'
    ? `<select name="${name}"><option value="instrumental">纯音乐</option><option value="zh">中文人声</option></select>`
    : ['prompt', 'negative_prompt', 'lyrics'].includes(name)
      ? `<textarea name="${name}" rows="${name === 'negative_prompt' ? 2 : 4}">${esc(value)}</textarea>`
      : `<input name="${name}" value="${esc(value)}" type="${typeof value === 'number' || name === 'output_duration_sec' ? 'number' : 'text'}" step="${name.includes('duration') || name === 'fps' ? 'any' : '1'}">`;
  return `<label>${labels[name]}${body}</label>`;
}

function card({ meta, graph, has_ui, components = [] }, entries, samples) {
  const kind = meta.golden.kind;
  const companion = entries.filter(({ meta: m }) => m.id !== meta.id && m.golden.kind === kind);
  const base = `/api/media-pipelines/${meta.id}/${meta.version}/graph`;
  const sample = samples.get(meta.id);
  const image = sample && /\.(png|jpe?g|webp)$/i.test(sample);
  const audio = sample && /\.(wav|mp3|ogg|flac)$/i.test(sample);
  const video = sample && /\.(mp4|webm)$/i.test(sample);
  const preview = image
    ? `<img class="pipeline-cover" src="${esc(file(sample, 640))}" loading="lazy" alt="${kind === 'video' ? '历史测试静帧' : '效果样张'}">
       ${kind === 'video' ? '<span class="pipeline-frame-label">历史测试静帧</span>' : ''}`
    : video ? `<video controls preload="metadata" src="${esc(file(sample))}"></video>`
    : audio ? `<div class="pipeline-audio" data-card-audio><audio controls preload="metadata" src="${esc(file(sample))}"></audio>
      <div class="pipeline-audio-tools"><span data-audio-duration></span><button type="button" data-load-waveform>显示波形</button></div>
      <canvas data-audio-waveform width="480" height="72" aria-label="音频波形" hidden></canvas></div>`
    : `<span class="pipeline-no-preview">暂无${kind === 'video' ? '视频' : '效果'}样本</span>`;
  const descriptions = {
    z_image_turbo: '人像、日常写实和编辑摄影',
    flux_3_klein: '工业、航空、微距及图像对照',
    stable_audio_open_1_0: '环境拟音与现场录音质感',
    ace_step_1_5_xl_turbo: '纯音乐和中文人声。中文听感待验收。',
  };
  return `<article class="pipeline-card">
    <div class="pipeline-preview">${preview}</div>
    <div class="pipeline-body">
    <div class="pipeline-eyebrow"><span>${kinds[kind]}</span><span>${meta.status === 'production' ? '生产' : '实验'} · v${esc(meta.version)}</span></div>
    <h2>${esc(meta.name)}</h2><p class="pipeline-description">${esc(descriptions[meta.id] || meta.description)}</p>
    <div class="pipeline-tags">${meta.style_tags.map((tag) => `<span>${esc(tag)}</span>`).join('')}</div>
    ${sample ? `<div class="pipeline-samples">${meta.samples.map((path, index) =>
      `<a href="${esc(artifactLink(path))}">${index === 0 ? '在档案中查看' : esc(path.split('/').at(-1))}</a>`).join('')}</div>` : ''}
    ${meta.audio_runtime ? `<p class="pipeline-spec">CPU · Float32 · ${meta.audio_runtime.steps} 步 · ${meta.audio_runtime.sample_rate / 1000} kHz WAV</p>` : ''}
    <details><summary>模型、授权与实测记录</summary>
      <p><a href="${esc(meta.commercial_license.source)}" target="_blank" rel="noopener">${esc(meta.commercial_license.name)}</a><br>${esc(meta.commercial_license.terms)}</p>
      ${components.length ? `<ul>${components.map(({ role, path, present }) =>
        `<li>${esc(role)} · ${esc(path.split('/').at(-1))}${present ? '' : ' · 本机缺失'}</li>`).join('')}</ul>` : ''}
      ${meta.measurements?.map((m) => `<p>历史实测 · ${m.duration_sec} 秒音频 / ${m.steps} 步 · 推理 ${m.inference_sec} 秒</p>`).join('') || ''}
    </details>
    ${graph.length ? `<details><summary>节点拓扑与锁定参数</summary>
      <ul>${graph.map((node) => `<li>${esc(node.id)} · ${esc(node.type)}${node.sources.length ? ` ← ${esc(node.sources.join(', '))}` : ''}</li>`).join('')}</ul>
      <pre>${esc(JSON.stringify(meta.sampler_defaults, null, 2))}</pre>
      <a href="${base}">下载 API 模板</a> ${has_ui ? `<a href="${base}?format=ui">下载 UI 工作流</a>` : ''}
    </details>` : ''}
    <details><summary>试跑</summary><form data-pipeline="${esc(meta.id)}" data-version="${esc(meta.version)}">
      <div class="pipeline-fields">${Object.entries(meta.golden).filter(([name]) => name in labels).map(([name, value]) => control(name, value)).join('')}
      ${kind === 'foley' && !meta.golden.output_duration_sec ? control('output_duration_sec', '') : ''}</div>
      ${companion.length ? `<label>对照管线 <select name="compare"><option value="">单次试跑</option>
      ${companion.map(({ meta: m }) => `<option value="${esc(m.id + '@' + m.version)}">${esc(m.name)}</option>`).join('')}</select></label>` : ''}
      <button>提交试跑</button><div data-trial-status aria-live="polite"></div>
    </form></details>
    </div>
  </article>`;
}

async function watch(status, task) {
  const line = document.createElement('p');
  status.append(line);
  while (line.isConnected) {
    line.textContent = `${task.id} · ${task.status}${task.error ? ' · ' + task.error : ''}`;
    if (terminal.has(task.status)) {
      if (task.result?.artifact) {
        const link = document.createElement('a');
        link.href = artifactLink(task.result.artifact);
        link.textContent = ' 打开结果';
        line.append(link);
      }
      return;
    }
    await new Promise((resolve) => setTimeout(resolve, 3000));
    if (!line.isConnected) return;
    try { task = await get('/api/tasks/' + encodeURIComponent(task.id)); }
    catch { line.textContent = `${task.id} · 暂时无法读取状态，可在任务中心查看`; return; }
  }
}

export default {
  async render(view) {
    const { pipelines, errors, routes } = await get('/api/media-pipelines');
    const samples = new Map(pipelines.filter(({ meta }) => meta.samples.length)
      .map(({ meta }) => [meta.id, meta.samples[0]]));
    view.innerHTML = `<div class="archive pipeline-page"><header class="archive-heading"><h1>风格与工作流</h1></header>
      <div class="pipeline-tools"><label>任务类型 <select data-kind><option value="">全部</option>
      ${Object.entries(kinds).map(([key, value]) => `<option value="${key}">${value}</option>`).join('')}</select></label>
      <label>使用场景 <select data-route><option value="">全部</option>
      ${Object.keys(routes).map((name) => `<option value="${esc(name)}">${esc(name)}</option>`).join('')}</select></label><span data-pipeline-count></span></div>
      ${Object.keys(errors).length ? `<details><summary>未加载的管线配置</summary><pre>${esc(JSON.stringify(errors, null, 2))}</pre></details>` : ''}
      <div class="pipeline-grid"></div></div>`;
    const root = view.querySelector('.pipeline-page');
    const grid = root.querySelector('.pipeline-grid');
    const kind = root.querySelector('[data-kind]');
    const route = root.querySelector('[data-route]');
    const ordered = [...pipelines].sort((a, b) => Object.keys(kinds).indexOf(a.meta.golden.kind) - Object.keys(kinds).indexOf(b.meta.golden.kind));
    const render = () => {
      const visible = ordered.filter(({ meta }) => (!kind.value || kind.value === meta.golden.kind)
        && (!route.value || routes[route.value].includes(meta.id)));
      root.querySelector('[data-pipeline-count]').textContent = `${visible.length} 条管线`;
      grid.innerHTML = visible.map((entry) => card(entry, pipelines, samples)).join('') || '<p>没有匹配的管线。</p>';
      grid.querySelectorAll('[data-card-audio]').forEach(mountAudioPreview);
    };
    render();
    kind.addEventListener('change', render);
    route.addEventListener('change', render);
    grid.addEventListener('submit', async (event) => {
      event.preventDefault();
      const form = event.target;
      const status = form.querySelector('[data-trial-status]');
      const submit = form.querySelector('button');
      const entry = pipelines.find(({ meta }) => meta.id === form.dataset.pipeline && meta.version === form.dataset.version);
      const values = new FormData(form);
      const request = { ...entry.meta.golden };
      for (const [key, value] of values) {
        if (key === 'compare') continue;
        if (key === 'output_duration_sec') {
          request[key] = value ? Number(value) : null;
        } else {
          request[key] = typeof request[key] === 'number' && key !== 'seed' ? Number(value) : value;
        }
      }
      const comparison = pipelines.find(({ meta }) => `${meta.id}@${meta.version}` === values.get('compare'));
      const batch = comparison ? crypto.randomUUID().replaceAll('-', '') : null;
      submit.disabled = true;
      status.textContent = '';
      try {
        for (const { meta } of [entry, comparison].filter(Boolean)) {
          const task = await post('/api/tasks', { kind: `media.${meta.executor}`, params: {
            id: meta.id, version: meta.version, request, batch,
          } });
          void watch(status, task);
        }
      } catch (error) {
        const line = document.createElement('p');
        line.textContent = error.message || '提交失败';
        status.append(line);
      } finally {
        submit.disabled = false;
      }
    });
  },
};
