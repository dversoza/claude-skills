// Story walker. Runs inside an instagram.com tab of the user's signed-in Chrome.
// It opens each account's story viewer, steps through every story, and records
// the media addresses the browser already fetched. It downloads nothing itself.
//
// State lives in sessionStorage, because each account is a page load:
//   igq      [[handle, label], ...]  accounts left to walk
//   igwin0   ISO time: keep stories newer than this (labels not starting with "u")
//   igwin0u  ISO time: same, for labels that start with "u" (accounts never walked)
//   igwin1   ISO time: upper bound
//   igstore3 [{label, kind, urls, t}]  result
//   igres    one line per finished account
//   igstate  "running" | "done"
//
// A page load drops the script. Re-inject it after each navigation (see SKILL.md).
function igMain() {
  if (window.__igRunning) return;
  window.__igRunning = true;
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const WINC = Date.parse(sessionStorage.getItem('igwin0'));
  const WINU = Date.parse(sessionStorage.getItem('igwin0u'));
  const WIN1 = Date.parse(sessionStorage.getItem('igwin1'));
  const btn = (l) => {
    const s = [...document.querySelectorAll('svg[aria-label="' + l + '"]')].find((x) => x.getBoundingClientRect().width > 0);
    return s ? s.closest('[role="button"],button') || s.parentElement : null;
  };
  const cur = () => location.pathname.split('/')[2];
  const S = (k) => JSON.parse(sessionStorage.getItem(k) || '[]');
  const W = (k, v) => sessionStorage.setItem(k, JSON.stringify(v));
  // Every part of one video carries the same asset id inside the "efg" parameter.
  const assetOf = (u) => {
    try {
      const e = new URL(u).searchParams.get('efg');
      const j = JSON.parse(atob(e.replace(/-/g, '+').replace(/_/g, '/')));
      return String(j.xpv_asset_id || j.asset_id || '');
    } catch (x) {
      return '';
    }
  };
  const strip = (u) => {
    const x = new URL(u);
    x.searchParams.delete('bytestart');
    x.searchParams.delete('byteend');
    return x.toString();
  };
  const confirmView = async () => {
    const vb = [...document.querySelectorAll('button, [role="button"]')].find((b) => /^view( story)?$/i.test((b.innerText || '').trim()));
    if (vb) {
      vb.click();
      await sleep(2500);
      return true;
    }
    return false;
  };
  const walkCore = async (user, label) => {
    const WIN0 = label[0] === 'u' ? WINU : WINC;
    performance.setResourceTimingBufferSize(8000);
    await confirmView();
    // The viewer opens at the first unseen story. Go back to the first one.
    for (let i = 0; i < 110; i++) {
      const p = btn('Previous');
      if (!p) break;
      const before = location.pathname;
      p.click();
      await sleep(800);
      if (cur() !== user) {
        const nx = btn('Next');
        if (nx) nx.click();
        await sleep(1500);
        break;
      }
      if (location.pathname === before) break;
    }
    if (cur() !== user) return 'FAIL lost reel of ' + user;
    const assets = new Map();
    const assigned = new Set();
    const scan = () => {
      for (const e of performance.getEntriesByType('resource')) {
        if (!/\.mp4(\?|$)/.test(e.name)) continue;
        const a = assetOf(e.name);
        if (!a) continue;
        if (!assets.has(a)) assets.set(a, { urls: new Set(), first: e.startTime, hits: [] });
        const rec = assets.get(a);
        rec.urls.add(strip(e.name));
        rec.hits.push(e.startTime);
      }
    };
    const items = [];
    const ids = new Set();
    let outWin = 0;
    for (let n = 0; n < 110; n++) {
      const parts = location.pathname.split('/');
      if (parts[1] !== 'stories' || parts[2] !== user) break;
      const arrived = performance.now();
      await sleep(1100);
      const v = document.querySelector('video');
      const tm = document.querySelector('time');
      if (!tm) break;
      const id = parts[3] || 'first:' + tm.dateTime;
      if (ids.has(id)) break;
      ids.add(id);
      const t = Date.parse(tm.dateTime);
      const inWin = !isNaN(t) && t >= WIN0 && t <= WIN1;
      const tag = label + '-' + user + '-' + String(n + 1).padStart(3, '0');
      if (!inWin) {
        outWin++;
      } else if (v) {
        await sleep(3200);
        scan();
        let best = null;
        let bestN = 0;
        for (const [a, rec] of assets) {
          if (assigned.has(a)) continue;
          const c = rec.hits.filter((h) => h >= arrived - 200).length;
          if (c > bestN) {
            bestN = c;
            best = a;
          }
        }
        if (!best) {
          let latest = -1;
          for (const [a, rec] of assets) {
            if (assigned.has(a)) continue;
            if (rec.first > latest) {
              latest = rec.first;
              best = a;
            }
          }
        }
        const dwell = [...new Set(performance.getEntriesByType('resource').filter((e) => /\.mp4(\?|$)/.test(e.name) && e.startTime >= arrived - 200).map((e) => strip(e.name)))];
        if (best) {
          assigned.add(best);
          // The player's own duration goes into the label. build.py uses it to pick
          // the right video when a neighbouring account's clip was preloaded.
          const vv = document.querySelector('video') || v;
          const d = vv && isFinite(vv.duration) && vv.duration > 0 ? '-d' + vv.duration.toFixed(1) : '';
          items.push({ label: tag + '-video' + d, kind: 'video', urls: [...new Set([...assets.get(best).urls, ...dwell])].slice(0, 12), t: tm.dateTime });
        }
      } else {
        const imgs = [...document.querySelectorAll('img')]
          .filter((i) => i.naturalWidth >= 400 && i.naturalHeight > i.naturalWidth)
          .sort((a, b) => b.naturalWidth * b.naturalHeight - a.naturalWidth * a.naturalHeight);
        if (imgs[0]) items.push({ label: tag, kind: 'photo', urls: [imgs[0].currentSrc || imgs[0].src], t: tm.dateTime });
      }
      const nx = btn('Next');
      if (!nx) break;
      nx.click();
      await sleep(inWin ? 1200 : 500);
    }
    const st = S('igstore3').filter((s) => !s.label.startsWith(label + '-'));
    st.push(...items);
    W('igstore3', st);
    return 'OK ' + label + ' ' + user + ' items ' + ids.size + ' kept ' + items.length + ' out ' + outWin;
  };
  (async () => {
    await sleep(3000);
    let queue = S('igq');
    if (!queue.length) {
      sessionStorage.setItem('igstate', 'done');
      return;
    }
    const [user, label] = queue[0];
    let result;
    if (!(location.pathname.startsWith('/stories/') && cur() === user)) {
      if (sessionStorage.getItem('igtried') === user) {
        result = 'NONE ' + label + ' ' + user;
      } else {
        sessionStorage.setItem('igtried', user);
        location.assign('/stories/' + user + '/');
        return;
      }
    } else {
      try {
        result = await walkCore(user, label);
      } catch (e) {
        result = 'FAIL ' + user + ' ' + e.message;
      }
    }
    const res = S('igres');
    res.push(result);
    W('igres', res);
    // Re-read the queue so that edits made while this account was walked survive.
    queue = S('igq').filter((x) => x[0] !== user);
    W('igq', queue);
    sessionStorage.removeItem('igtried');
    if (queue.length) {
      sessionStorage.setItem('igtried', queue[0][0]);
      location.assign('/stories/' + queue[0][0] + '/');
    } else {
      sessionStorage.setItem('igstate', 'done');
    }
  })();
}
