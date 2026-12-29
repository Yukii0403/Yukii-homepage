const Journal = (() => {
  const find = selector => document.querySelector(selector);
  const monthNames = 'January February March April May June July August September October November December'.split(' ');

  function make(tag, className, text) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (text != null) el.textContent = text;
    return el;
  }

  function init() {
    for (const page of document.querySelectorAll('.journal')) {
      page.prepend(find('#journal-head').content.cloneNode(true));
      const album = page.querySelector('[aria-current]');
      album.href = location.href;
      album.onclick = event => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        page.closest('dialog')?.close();
        switchTo(true);
      };
    }
    find('.wall-tools').prepend(find('#home'));
    find('#form h2').prepend(find('#wall .bell').cloneNode(true));
    find('#zoom .back').onclick = () => find('#zoom').close();
  }

  // Album normalizes displayAt into the visitor's local time for each page.
  function dateOf(post) {
    const date = new Date(post.displayDay ? post.displayDay + 'T12:00' : post.displayAt);
    const year = date.getFullYear(), month = monthNames[date.getMonth()];
    return {
      key: year + '-' + month, year, month,
      short: post.date.split(' ')[0].split('.').slice(1).join('.'),
      long: month + ' ' + date.getDate() + ', ' + year,
      rank: Date.parse(post.displayAt)
    };
  }

  function sign(element, post) {
    element.append(document.createTextNode(post.by));
    if (post.group !== 'owner') return;
    const flake = make('span', 'owner-flake');
    flake.setAttribute('role', 'img');
    flake.setAttribute('aria-label', '站主');
    flake.title = '站主';
    element.append(flake);
  }

  function entry({post, date}, open, cover, layout = '') {
    const hasPhoto = post.photos.length > 0;
    const box = make('article', hasPhoto ? 'entry ' + layout : 'entry quote');
    const read = make('button', 'read');
    read.onclick = () => open(post);
    const text = make('span', 'excerpt', post.text);
    const info = make('span', 'byline', date.short + '　/　');
    sign(info, post);
    info.title = post.date || post.displayAt || post.createdAt || '';
    if (!hasPhoto) {
      read.append(text, info);
      box.append(read);
      return box;
    }
    const image = cover(post);
    image.loading = 'lazy';
    const caption = make('span', 'caption');
    if (layout === 'wide reverse') {
      const mascot = make('img', 'mascot');
      mascot.src = 'assets/snowflake.svg';
      mascot.alt = '';
      caption.append(mascot);
    }
    caption.append(info, text);
    if (date.month === 'November') caption.classList.add('autumn');
    read.append(image, caption);
    box.append(read);

    const count = post.photos.length;
    if (count > 1) {
      let i = Number(post.coverIndex) || 0;
      const counter = make('span');
      counter.setAttribute('aria-live', 'polite');
      info.append(counter);
      const update = () => { counter.textContent = '　·　' + (i + 1) + ' / ' + count; };
      update();
      const controls = make('div', 'flip');
      for (const step of [-1, 1]) {
        const b = make('button', '', step < 0 ? '←' : '→');
        b.setAttribute('aria-label', step < 0 ? '上一张' : '下一张');
        b.onclick = () => {
          i = (i + count + step) % count;
          image.src = post.photos[i];
          update();
        };
        controls.append(b);
      }
      box.append(controls);
    }
    return box;
  }

  function wall(posts, open, cover) {
    const grid = find('#grid'), filters = find('#filters');
    const focused = filters.contains(document.activeElement) && document.activeElement;
    const months = new Map();
    const rows = posts
      .map(post => ({post, date: dateOf(post)})).sort((a, b) => b.date.rank - a.date.rank);
    for (const row of rows) {
      const k = row.date.key;
      if (!months.has(k)) months.set(k, []);
      months.get(k).push(row);
    }
    grid.replaceChildren();
    let reverse = false;
    for (const group of months.values()) {
      const {month, year} = group[0].date;
      const section = make('section', 'month');
      const head = make('div', 'month-head');
      const title = make('h2', '', month);
      title.append(make('small', '', year));
      head.append(title);
      if (!grid.childElementCount) head.append(filters);
      else grid.append(make('div', 'divider', '❄︎'));
      section.append(head);
      const item = (row, layout) => entry(row, open, cover, layout);
      // Keep time order, with a short note under the smaller photo when available.
      for (let i = 0; i < group.length;) {
        const row = group[i++];
        if (!row.post.photos.length) {
          section.append(item(row));
        } else if (group[i]?.post.photos.length) {
          const pair = make('div', 'pair');
          const side = make('div', 'side');
          side.append(item(group[i++]));
          if (group[i] && !group[i].post.photos.length) side.append(item(group[i++]));
          pair.append(item(row), side);
          section.append(pair);
        } else {
          reverse = !reverse;
          section.append(item(row, reverse && month !== 'November' ? 'wide reverse' : 'wide'));
        }
      }
      grid.append(section);
    }
    if (focused) focused.focus({preventScroll:true});
  }

  function zoom(photos, index) {
    const dialog = find('#zoom'), img = dialog.querySelector('img');
    const [back, prev, next] = dialog.querySelectorAll('button');
    const move = step => {
      index = (index + step + photos.length) % photos.length;
      img.src = photos[index];
      img.alt = '第 ' + (index + 1) + ' 张照片';
      dialog.querySelector('span').textContent = (index + 1) + ' / ' + photos.length;
    };
    prev.hidden = next.hidden = photos.length < 2;
    prev.onclick = () => move(-1);
    next.onclick = () => move(1);
    dialog.onkeydown = e => {
      if (e.key === 'ArrowLeft') move(-1);
      if (e.key === 'ArrowRight') move(1);
    };
    let start;
    img.ontouchstart = e => { start = e.touches.length === 1 ? e.touches[0] : null; };
    img.ontouchend = e => {
      if (!start) return;
      const end = e.changedTouches[0], dx = end.clientX - start.clientX;
      if (Math.abs(dx) > Math.max(48, Math.abs(end.clientY - start.clientY))) move(dx > 0 ? -1 : 1);
    };
    move(0);
    dialog.showModal();
    back.focus();
  }

  function view(post) {
    const detail = find('#detail'), grid = find('#gallery');
    find('#meta').textContent = dateOf(post).long;
    find('#meta').title = post.date || post.displayAt || post.createdAt || '';
    find('#bodyText').textContent = post.text;
    find('#signature').textContent = '—  ';
    sign(find('#signature'), post);
    grid.replaceChildren();
    grid.hidden = !post.photos.length;
    grid.dataset.count = post.photos.length;
    post.photos.forEach((photo, i) => {
      const button = make('button'), image = make('img');
      image.alt = '放大第 ' + (i + 1) + ' 张照片';
      image.src = photo;
      button.append(image);
      button.onclick = () => zoom(post.photos, i);
      grid.append(button);
    });
    detail.showModal();
    detail.scrollTop = 0;
  }

  return {init, wall, view};
})();
