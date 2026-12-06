// Records a product demo of Memories by driving the real running app with Playwright.
// Prereqs: backend on :8000 (demo seeded via POST /api/v1/demo/seed), frontend on :3000.
// Usage: node demo-video/record.js <outDir>
const { chromium } = require('playwright');
const path = require('path');

const APP = process.env.APP_URL || 'http://localhost:3000';
const API = process.env.API_URL || 'http://localhost:8000';
const VAULT = 'sg_legacy_demo';
const outDir = path.resolve(process.argv[2] || 'demo-video/out');
const W = 1280, H = 720; // upscaled to 1080p by build.sh

// Overlay helpers injected into every page (title cards, captions, a visible cursor).
const OVERLAY = `
(() => {
  const css = \`
  #dm-card{position:fixed;inset:0;z-index:99999;display:flex;flex-direction:column;align-items:center;justify-content:center;
    background:#FAF9F6;opacity:0;transition:opacity .7s ease;pointer-events:none;text-align:center;padding:0 12vw}
  #dm-card.on{opacity:1}
  #dm-card .k{font:500 10px Inter,system-ui;letter-spacing:.28em;text-transform:uppercase;color:#A87928;margin-bottom:17px}
  #dm-card .t{font:400 56px/1.08 'Playfair Display',Georgia,serif;color:#1A1918}
  #dm-card .s{font:400 17px/1.5 Inter,system-ui;color:#6F6A63;margin-top:17px;max-width:737px}
  #dm-cap{position:fixed;left:50%;bottom:100px;transform:translate(-50%,8px);z-index:99998;width:min(791px,80vw);
    background:rgba(26,25,24,.82);color:#FAF9F6;border-radius:15px;padding:16px 21px;backdrop-filter:blur(8px);
    opacity:0;transition:opacity .5s, transform .5s;pointer-events:none;box-shadow:0 13px 34px rgba(0,0,0,.18)}
  #dm-cap.on{opacity:1;transform:translate(-50%,0)}
  #dm-cap .b{display:inline-block;font:600 9px Inter;letter-spacing:.18em;padding:4px 8px;border-radius:669px;margin-bottom:8px}
  #dm-cap .who{font:500 9px Inter;color:#C9C3BA;margin-left:8px;letter-spacing:.04em}
  #dm-cap .x{font:400 17px/1.5 'Playfair Display',Georgia,serif}
  #dm-tag{position:fixed;top:17px;left:50%;transform:translateX(-50%);z-index:99998;font:500 10px Inter;color:#3E3B37;background:rgba(255,255,255,.75);
    padding:7px 12px;border-radius:669px;backdrop-filter:blur(5px);box-shadow:0 3px 12px rgba(0,0,0,.06);opacity:0;transition:opacity .5s}
  #dm-tag.on{opacity:1}
  #dm-cur{position:fixed;z-index:100000;width:15px;height:15px;border-radius:50%;background:rgba(26,25,24,.35);
    border:1px solid rgba(255,255,255,.9);pointer-events:none;transform:translate(-50%,-50%);transition:transform .15s;left:-34px;top:-34px}
  #dm-cur.down{transform:translate(-50%,-50%) scale(.7)}
  \`;
  const mount = () => {
    if (document.getElementById('dm-card')) return;
    const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
    for (const id of ['dm-card','dm-cap','dm-tag','dm-cur']) { const d = document.createElement('div'); d.id = id; document.body.appendChild(d); }
    addEventListener('mousemove', e => { const c = document.getElementById('dm-cur'); c.style.left = e.clientX+'px'; c.style.top = e.clientY+'px'; }, true);
    addEventListener('mousedown', () => document.getElementById('dm-cur').classList.add('down'), true);
    addEventListener('mouseup', () => document.getElementById('dm-cur').classList.remove('down'), true);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', mount); else mount();
  window.__dm = {
    card(k, t, s, instant) { mount(); const c = document.getElementById('dm-card');
      c.innerHTML = (k?'<div class="k">'+k+'</div>':'')+'<div class="t">'+t+'</div>'+(s?'<div class="s">'+s+'</div>':'');
      if (instant) { c.style.transition='none'; c.classList.add('on'); c.offsetHeight; c.style.transition=''; } else c.classList.add('on'); },
    hideCard() { document.getElementById('dm-card').classList.remove('on'); },
    tag(t) { mount(); const g = document.getElementById('dm-tag'); if (t) { g.textContent = t; g.classList.add('on'); } else g.classList.remove('on'); },
    async cap(badge, color, who, text, cps) { mount(); const c = document.getElementById('dm-cap');
      c.innerHTML = '<span class="b" style="background:'+color+'">'+badge+'</span><span class="who">'+who+'</span><div class="x"></div>';
      c.classList.add('on'); const x = c.querySelector('.x');
      for (let i = 0; i <= text.length; i++) { x.textContent = text.slice(0, i); await new Promise(r => setTimeout(r, 1000/cps)); } },
    hideCap() { document.getElementById('dm-cap').classList.remove('on'); },
  };
})();`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function vaultReply(query) {
  const res = await fetch(`${API}/api/v1/vaults/${VAULT}/chat/stream`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ query_text: query }),
  });
  const body = await res.text();
  const m = body.match(/event: ui_sync\ndata: (.*)\n/);
  return JSON.parse(m[1]);
}

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({
    viewport: { width: W, height: H },
    recordVideo: { dir: outDir, size: { width: W, height: H } },
  });
  await ctx.addInitScript(OVERLAY);
  const page = await ctx.newPage();
  const dm = (fn, ...args) => page.evaluate(([fn, args]) => window.__dm[fn](...args), [fn, args]);
  const move = async (sel, steps = 25) => {
    const box = await page.locator(sel).first().boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps });
  };
  const typeSlow = async (sel, text, delay = 45) => { await page.click(sel); await page.keyboard.type(text, { delay }); };

  // ---------- 1. Opening ----------
  await page.goto(APP + '/');
  await page.waitForLoadState('networkidle');
  await dm('card', 'Memories', '', '', true);
  await sleep(600);
  await dm('card', 'Memories', 'Because one day, a photograph won’t be enough.', 'Hear their voice again — in their own words, about the places you shared. Never invented.');
  await sleep(4800);
  await dm('hideCard');
  await sleep(1200);
  await page.mouse.move(W / 2, H / 2 + 200);
  await dm('tag', 'Two modes: the person who remembers, and the person who inherits');
  await sleep(1500);
  await move('a[href="/creator"]', 40);
  await sleep(1400);
  await move('a[href="/vault"]', 30);
  await sleep(1400);
  await move('a[href="/creator"]', 30);
  await sleep(500);

  // ---------- 2. Creator Studio ----------
  await dm('card', 'Mode A · Creator', 'Record a life, in your own voice', 'Dad (Wei Ming) is preserving stories for his daughter Chloe.');
  await sleep(3200);
  await page.click('a[href="/creator"]');
  await page.waitForLoadState('networkidle');
  await sleep(500);
  await dm('card', 'Mode A · Creator', 'Record a life, in your own voice', 'Dad (Wei Ming) is preserving stories for his daughter Chloe.', true);
  await sleep(300);
  await dm('hideCard');
  await dm('tag', 'Voice cloning only unlocks after spoken, verified consent');
  await sleep(900);
  await move('text=Voice cloned', 35);
  await sleep(2200);
  await dm('tag', 'Quick add: photos, a story, a place, a date');
  await move('textarea', 30);
  await typeSlow('textarea', 'Chloe’s first day of Primary One — she held my hand all the way to the gate at Tanjong Katong.', 32);
  await sleep(500);
  await typeSlow('input[placeholder="Place (optional)"]', 'Tanjong Katong, Singapore', 40);
  await sleep(1400);
  await dm('tag', 'Or just talk it through with Gemini Live');
  await move('text=Voice interview', 30);
  await page.click('text=Voice interview');
  await sleep(3000);
  await page.click('text=Quick add');
  await sleep(600);
  await dm('tag', 'Every memory: Place · Moment · Mindset — plus milestone capsules');
  await page.mouse.wheel(0, 700);
  await sleep(1800);
  await page.mouse.wheel(0, 700);
  await sleep(2600);
  await page.mouse.wheel(0, 900);
  await sleep(2200);
  await dm('tag', null);

  // ---------- 3. Vault ----------
  await dm('card', 'Mode B · Vault', 'Years later, Chloe opens the vault', 'She asks questions. Her dad answers — only from what he actually lived and recorded.');
  await sleep(3800);
  await page.goto(APP + '/vault');
  await page.waitForLoadState('networkidle');
  await dm('card', 'Mode B · Vault', 'Years later, Chloe opens the vault', 'She asks questions. Her dad answers — only from what he actually lived and recorded.', true);
  await sleep(1500);
  await dm('hideCard');
  await sleep(2200);

  const scenes = [
    { k: '1 · Grounded recall', t: 'Real memories, real places', q: 'Dad, tell me about your birthday at Marina Barrage',
      badge: 'GROUNDED · MARINA BARRAGE', color: '#3F7D58', hold: 3500 },
    { k: '2 · Zero hallucination', t: 'It never makes things up', q: 'Remember our trip to Tokyo?',
      badge: 'BOUNDARY PIVOT · NOT IN THE VAULT', color: '#A87928', hold: 3500 },
    { k: '3 · Milestone capsules', t: 'Some words wait for the right day', q: 'What advice did you leave for my wedding day?',
      badge: 'LOCKED · OPEN ON YOUR WEDDING DAY', color: '#6B5B95', hold: 3500,
      note: 'The sealed message never enters the AI’s context until it is unlocked.' },
    { k: '4 · Emotional unlock', t: 'And some arrive when you need them', q: "Dad, I'm feeling lost lately",
      badge: 'COMFORT CAPSULE · HENDERSON WAVES', color: '#B35C44', hold: 4500 },
  ];

  for (const s of scenes) {
    const reply = await vaultReply(s.q);
    await dm('card', s.k, s.t, s.note || '');
    await sleep(2800);
    await dm('hideCard');
    await sleep(900);
    await move('input[type=text]', 25);
    await typeSlow('input[type=text]', s.q, 50);
    await sleep(400);
    await page.keyboard.press('Enter');
    await sleep(1600);
    await dm('cap', s.badge, s.color, 'Dad (Wei Ming)', reply.spoken_script, 38);
    await sleep(s.hold);
    await dm('hideCap');
    await sleep(900);
  }

  // ---------- 4. Close ----------
  await dm('card', 'Built with Gemini', 'Consent-locked voice. Grounded answers. Time capsules.',
    'Gemini Live · Gemini 2.5 Flash · gemini-embedding-001 · Cloud Run · Firestore Vector Search');
  await sleep(4500);
  await dm('card', '', 'Memories', 'Keep their voice alive. Keep every word true.');
  await sleep(4500);

  const video = page.video();
  await ctx.close();
  console.log(await video.path());
  await browser.close();
})();
