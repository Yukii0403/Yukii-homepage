// Transport and wire-to-view conversion for Winter Plaza. No local post cache.
const Album = (() => {
  const root = '/api/album';
  function normalize(post) {
    if (post.displayDay) return { ...post, date: post.displayDay.replaceAll('-', '.') };
    const d = new Date(post.displayAt);
    const n = i => String(i).padStart(2, '0');
    const date = d.getFullYear() + '.' + n(d.getMonth() + 1) + '.' + n(d.getDate()) + ' ' + n(d.getHours()) + ':' + n(d.getMinutes());
    return { ...post, date };
  }

  // A single built-in guest note, also available in a static preview.
  const greeting = normalize({
    id: 'estella-winter', by: 'Estella', group: 'guest', photos: [],
    displayAt: '2026-12-18T12:00:00Z',
    text: '愿你在每一个冬天，都有一首舍不得切掉的歌。'
  });
  // A static file host may return an HTML fallback instead of the Album API.
  async function read(path, fallback) {
    if (location.protocol === 'file:') return fallback;
    return request(path, {}, fallback);
  }

  async function request(path, options = {}, fallback) {
    if (location.protocol === 'file:') throw Error('暂时无法发布，请稍后重试。');
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), options.body ? 150000 : 15000);
    let response, data;
    try {
      response = await fetch(root + path, { ...options, cache: 'no-store', signal: controller.signal });
      if (fallback !== undefined && (response.ok || response.status === 404) &&
          response.headers.get('content-type')?.includes('text/html')) return fallback;
      data = await response.json();
    } catch {
      throw Error(options.body ? '没有收到发布确认，请检查网络后重试。' : '相册加载失败，请检查网络后刷新。');
    } finally {
      clearTimeout(timer);
    }
    if (!response.ok) throw Error(typeof data?.detail === 'string' ? data.detail : '相册暂时不可用，请稍后重试。');
    return data;
  }

  async function list(group = 'all', cursor = '') {
    const page = await read('/posts?' + new URLSearchParams({ group, cursor }), { items: [], nextCursor: null });
    const items = page.items.map(normalize);
    // Add the built-in note as soon as its date is reached, once per wall.
    if (group !== 'owner' && (!page.nextCursor || Date.parse(items.at(-1)?.displayAt) <= Date.parse(greeting.displayAt))) {
      items.push(greeting);
    }
    return { items, nextCursor: page.nextCursor };
  }

  // Retain the same key after a lost response, until the user changes the draft.
  let pending;
  async function publish({ by, text, when, files, coverIndex, owner = false }) {
    const fields = { by: by.trim(), text };
    if (when && !when.includes('T')) {
      fields.displayAt = when;
    } else if (when) {
      const d = new Date(when);
      if (!Number.isFinite(d.getTime())) throw Error('请选择有效的时间。');
      fields.displayAt = d.toISOString();
    }
    if (files.length) fields.coverIndex = String(coverIndex);
    const signature = JSON.stringify([owner, fields]);
    if (!pending || pending.signature !== signature || pending.files.length !== files.length ||
        files.some((file, i) => file !== pending.files[i])) {
      const key = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2, '0')).join('');
      pending = { key, signature, files };
    }
    const body = new FormData();
    Object.entries(fields).forEach(([name, value]) => body.append(name, value));
    files.forEach(file => body.append('photos', file));
    const saved = await request('/posts', { method: 'POST', body, headers: { 'Idempotency-Key': pending.key, 'X-Album-Role': owner ? 'owner' : 'guest' } });
    pending = null;
    return normalize(saved);
  }

  return {
    list, publish,
    session() { return read('/session', { owner: false }); },
    discard() { pending = null; },
    async tree() {
      const pins = (await read('/tree', { items: [] })).items.map(normalize);
      return pins.length ? pins : [greeting];
    },
    async get(id) {
      if (id === greeting.id) return greeting;
      return normalize(await request('/posts/' + encodeURIComponent(id)));
    },
    async random(exclude) {
      const skip = exclude && exclude !== greeting.id;
      const item = await read('/random' + (skip ? '?' + new URLSearchParams({ exclude }) : ''), null);
      return item ? normalize(item) : greeting;
    }
  };
})();
