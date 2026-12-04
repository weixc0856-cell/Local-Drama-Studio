import { get } from './api.js';

export function mountAudioPreview(root) {
  const audio = root.querySelector('audio');
  const duration = root.querySelector('[data-audio-duration]');
  const canvas = root.querySelector('[data-audio-waveform]');
  const showDuration = () => {
    if (Number.isFinite(audio.duration)) duration.textContent = `${audio.duration.toFixed(1)} 秒`;
  };
  audio.addEventListener('loadedmetadata', showDuration);
  showDuration();
  const waves = root.querySelector('[data-load-waveform]');
  waves.addEventListener('click', async () => {
    waves.disabled = true;
    try {
      const response = await fetch(audio.src);
      if (!response.ok) throw new Error();
      const ctx = new AudioContext();
      try {
        const decoded = await ctx.decodeAudioData(await response.arrayBuffer());
        const samples = decoded.getChannelData(0);
        const ink = canvas.getContext('2d');
        ink.fillStyle = '#84392b';
        const width = canvas.width;
        const center = canvas.height / 2;
        const stride = Math.max(1, Math.floor(samples.length / width));
        for (let x = 0; x < width; x++) {
          let peak = 0;
          for (let i = x * stride; i < Math.min(samples.length, (x + 1) * stride); i++) {
            peak = Math.max(peak, Math.abs(samples[i]));
          }
          ink.fillRect(x, center * (1 - peak), 1, Math.max(1, peak * canvas.height));
        }
        canvas.hidden = false;
        waves.hidden = true;
      } finally {
        await ctx.close();
      }
    } catch {
      waves.textContent = '波形加载失败，重试';
      waves.disabled = false;
    }
  });
}

export async function mountAudioReview(root, path) {
  mountAudioPreview(root);
  const form = root.querySelector('[data-listening-review]');
  const status = form.querySelector('output');
  const url = '/api/catalog/listening-review?' + new URLSearchParams({ path });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const response = await fetch(url, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(Object.fromEntries(new FormData(form))),
    }).catch(() => null);
    status.textContent = response?.ok ? '已保存听感验收' : '保存失败';
  });
  try {
    const { review } = await get(url);
    if (review) {
      form.elements.verdict.value = review.verdict;
      form.elements.note.value = review.note;
      status.textContent = '已记录听感验收';
    }
  } catch {
    status.textContent = '暂时无法读取听感验收';
  }
}
