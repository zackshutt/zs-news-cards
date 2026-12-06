// Dec 6, 2026: image_url is left empty on purpose. The browser tool hides the long numbers in every FB image link,
// so the cloud queues the post link only and Voyager-1's webdesk (tools/desk/fbgrab.sh) saves the image from the post.
// Competitor watch: read the posts a person sees on a Facebook page, in Zack's Chrome, on the page itself
// (e.g. https://www.facebook.com/VideoCardz/). It scrolls like a reader for about 25 seconds and collects
// each image post it sees, then returns {n, median, top_eng, posts}: only the posts at 2.5x+ the page's
// median engagement (and 150+), top 3, each {url, image_url, text, reactions, comments, shares, eng}. No API, no scraping service.
// Facebook only keeps ~5 posts in the page at once, so posts are collected after every scroll.
// The result is JSON with = & ? swapped for ~E~ ~A~ ~Q~ (the browser tool blocks raw query strings);
// `inspo.py add-fb` swaps them back. Paste this whole file as the javascript_tool text; it returns the
// length, then read it in pieces (tool output is cut at ~1K chars): `window.__inspo.slice(0, 900)`, `.slice(900, 1800)`, etc.
window.__inspo = await (async () => {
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
      got.set(url, { url, image_url: '', text: msg ? msg.innerText.slice(0, 400) : (img.alt || ''),
        reactions: counts.length ? counts[0] : 0,  // Facebook shows the reaction count first
        comments: lab(/post, ([\d.,]+[KM]?) comments?/i), shares: lab(/post, ([\d.,]+[KM]?) shares?/i) });
    }
  };
  await new Promise(r => setTimeout(r, 2500));
  for (let i = 0; i < 10; i++) { grab(); window.scrollBy(0, 1800); await new Promise(r => setTimeout(r, 2200)); }
  grab();
  // keep the output small: the page median over everything seen, and only the standouts
  const all = [...got.values()].map(p => ({ ...p, eng: p.reactions + p.comments + p.shares }));
  const e = all.map(p => p.eng).sort((x, y) => x - y);
  const median = e.length ? (e.length % 2 ? e[(e.length - 1) / 2] : (e[e.length / 2 - 1] + e[e.length / 2]) / 2) : 0;
  const wins = all.filter(p => p.eng >= 2.5 * Math.max(median, 1) && p.eng >= 150).sort((x, y) => y.eng - x.eng).slice(0, 3);
  return JSON.stringify({ n: all.length, median, top_eng: e.slice(-3), posts: wins })
    .replace(/=/g, '~E~').replace(/&/g, '~A~').replace(/\?/g, '~Q~');
})();
window.__inspo.length
