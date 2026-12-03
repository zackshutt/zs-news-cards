// Wider read for a story round: same as inspo_fb.js, but keeps the top 12 posts by engagement on the page
// (not only 2.5x standouts), with short text, so a run can pick stories, not just design moves.
// Result in window.__wide (JSON, = & ? swapped for ~E~ ~A~ ~Q~); read it in 900-char slices.
window.__wide = await (async () => {
  const num = t => { const m = /^([\d.,]+)\s*([KM]?)$/i.exec((t || '').trim()); if (!m) return null;
    const v = parseFloat(m[1].replace(/,/g, '')); return Math.round(v * ({ K: 1e3, M: 1e6 }[m[2].toUpperCase()] || 1)); };
  const got = new Map();
  const grab = () => {
    for (const a of document.querySelectorAll('div[aria-posinset]')) {
      const img = [...a.querySelectorAll('img')].filter(i => i.naturalWidth >= 400)
        .sort((x, y) => y.naturalWidth * y.naturalHeight - x.naturalWidth * x.naturalHeight)[0];
      if (!img) continue;
      const labels = [...a.querySelectorAll('[aria-label]')].map(e => e.getAttribute('aria-label'));
      const lab = re => { for (const l of labels) { const m = re.exec(l); if (m) return num(m[1]); } return 0; };
      const counts = [...a.querySelectorAll('span')].map(s => s.innerText).map(num).filter(v => v !== null);
      const msg = a.querySelector('[data-ad-preview="message"], [data-ad-comet-preview="message"]');
      let url = [...a.querySelectorAll('a[href]')].map(x => x.href)
        .find(h => /\/posts\/|\/photos\/|photo\.php|story_fbid|pfbid/.test(h)) || '';
      url = url.split('?')[0] || (location.origin + location.pathname + '#img-' + img.src.split('/').pop().split('?')[0].slice(0, 40));
      got.set(url, { url, image_url: img.src, text: (msg ? msg.innerText : (img.alt || '')).replace(/\s+/g, ' ').slice(0, 220),
        reactions: counts.length ? counts[0] : 0,
        comments: lab(/post, ([\d.,]+[KM]?) comments?/i), shares: lab(/post, ([\d.,]+[KM]?) shares?/i) });
    }
  };
  await new Promise(r => setTimeout(r, 2500));
  for (let i = 0; i < 12; i++) { grab(); window.scrollBy(0, 1800); await new Promise(r => setTimeout(r, 2200)); }
  grab();
  const all = [...got.values()].map(p => ({ ...p, eng: p.reactions + p.comments + p.shares }));
  const e = all.map(p => p.eng).sort((x, y) => x - y);
  const median = e.length ? (e.length % 2 ? e[(e.length - 1) / 2] : (e[e.length / 2 - 1] + e[e.length / 2]) / 2) : 0;
  window.__wideAll = all;
  const top = all.sort((x, y) => y.eng - x.eng).slice(0, 12)
    .map(p => ({ t: p.text, e: p.eng, r: +(p.eng / Math.max(median, 1)).toFixed(1), u: p.url.replace('https://www.facebook.com/', '') }));
  return JSON.stringify({ page: document.title, n: all.length, median, top })
    .replace(/=/g, '~E~').replace(/&/g, '~A~').replace(/\?/g, '~Q~');
})();
window.__wide.length
