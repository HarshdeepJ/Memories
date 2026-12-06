// "User talking to the product" demo: a simulated person (Chloe, and Dad in the Creator) is shown as a
// call-style card with a speaking indicator and live transcript; their words go into the real app,
// and the real app answers. Dad's replies are the vault's actual spoken_script from /chat/stream.
// Prereqs: backend :8000 (demo seeded), frontend :3000. Usage: node demo-video/record_conversation.js <outDir>
const { chromium } = require('playwright');
const path = require('path');
const fs = require('fs');

const APP = process.env.APP_URL || 'http://localhost:3000';
const API = process.env.API_URL || 'http://localhost:8000';
const VAULT = 'sg_legacy_demo';
const outDir = path.resolve(process.argv[2] || 'demo-video/out/raw-conv');
const W = 1280, H = 720;
const WPS = 2.7; // speaking pace for transcripts when no voice clips are given
// Optional voice clips (make_voices.py): transcripts are paced to each clip and clip start times are
// written to <outDir>/timeline.json so build.sh can lay the audio under the video.
const voiceDir = process.argv[3] ? path.resolve(process.argv[3]) : null;
const manifest = voiceDir ? JSON.parse(fs.readFileSync(path.join(voiceDir, 'manifest.json'), 'utf8')) : null;

const OVERLAY = `
(() => {
  const css = \`
  #dm-card{position:fixed;inset:0;z-index:99999;display:flex;flex-direction:column;align-items:center;justify-content:center;
    background:#FAF9F6;opacity:0;transition:opacity .7s ease;pointer-events:none;text-align:center;padding:0 12vw}
  #dm-card.on{opacity:1}
  #dm-card .k{font:500 10px Inter,system-ui;letter-spacing:.28em;text-transform:uppercase;color:#A87928;margin-bottom:16px}
  #dm-card .t{font:400 54px/1.1 'Playfair Display',Georgia,serif;color:#1A1918}
  #dm-card .s{font:400 17px/1.5 Inter,system-ui;color:#6F6A63;margin-top:16px;max-width:740px}
  #dm-card .f{position:absolute;bottom:28px;font:400 11px Inter;color:#9A948C;letter-spacing:.04em}
  .dm-bars{display:inline-flex;gap:3px;align-items:center;height:18px;vertical-align:middle}
  .dm-bars i{display:block;width:3px;height:4px;border-radius:2px;background:currentColor;opacity:.85}
  .dm-on .dm-bars i{animation:dmb .9s ease-in-out infinite}
  .dm-bars i:nth-child(2){animation-delay:.15s!important}.dm-bars i:nth-child(3){animation-delay:.3s!important}
  .dm-bars i:nth-child(4){animation-delay:.45s!important}.dm-bars i:nth-child(5){animation-delay:.6s!important}
  @keyframes dmb{0%,100%{height:4px}50%{height:18px}}
  #dm-user{position:fixed;left:24px;bottom:24px;z-index:99998;width:300px;background:rgba(255,255,255,.88);
    border:1px solid rgba(26,25,24,.08);border-radius:20px;padding:16px;backdrop-filter:blur(14px);
    box-shadow:0 14px 40px rgba(26,25,24,.12);opacity:0;transform:translateY(10px);transition:opacity .5s,transform .5s}
  #dm-user.on{opacity:1;transform:none}
  #dm-user .row{display:flex;align-items:center;gap:12px}
  #dm-user .av{position:relative;width:46px;height:46px;border-radius:50%;display:flex;align-items:center;justify-content:center;
    font:500 20px 'Playfair Display',serif;color:#fff;flex:none}
  #dm-user .av::after{content:'';position:absolute;inset:-5px;border-radius:50%;border:2px solid currentColor;opacity:0;color:inherit}
  #dm-user.dm-on .av::after{animation:dmr 1.4s ease-out infinite;opacity:.5}
  @keyframes dmr{0%{transform:scale(.9);opacity:.6}100%{transform:scale(1.25);opacity:0}}
  #dm-user .nm{font:600 14px Inter;color:#1A1918}
  #dm-user .st{font:500 11px Inter;color:#6F6A63;display:flex;align-items:center;gap:8px;margin-top:2px}
  #dm-user .tx{font:400 15px/1.45 Inter;color:#1A1918;margin-top:12px;min-height:22px}
  #dm-user .tx:empty{display:none}
  #dm-cap{position:fixed;left:348px;right:28px;bottom:100px;transform:translateY(8px);z-index:99997;
    background:rgba(26,25,24,.84);color:#FAF9F6;border-radius:18px;padding:16px 22px;backdrop-filter:blur(12px);
    opacity:0;transition:opacity .5s,transform .5s;pointer-events:none;box-shadow:0 20px 50px rgba(0,0,0,.18)}
  #dm-cap.on{opacity:1;transform:none}
  #dm-cap .hd{display:flex;align-items:center;gap:10px;margin-bottom:8px}
  #dm-cap .b{font:600 9px Inter;letter-spacing:.18em;padding:4px 9px;border-radius:999px}
  #dm-cap .who{font:500 11px Inter;color:#D8D2C8;display:flex;align-items:center;gap:8px}
  #dm-cap .x{font:400 17px/1.5 'Playfair Display',Georgia,serif}
  #dm-tag{position:fixed;top:17px;left:50%;transform:translateX(-50%);z-index:99998;font:500 11px Inter;color:#3E3B37;
    background:rgba(255,255,255,.8);padding:8px 14px;border-radius:999px;backdrop-filter:blur(8px);
    box-shadow:0 4px 18px rgba(0,0,0,.06);opacity:0;transition:opacity .5s}
  #dm-tag.on{opacity:1}
  #dm-cur{position:fixed;z-index:100000;width:16px;height:16px;border-radius:50%;background:rgba(26,25,24,.35);
    border:2px solid rgba(255,255,255,.9);pointer-events:none;transform:translate(-50%,-50%);transition:transform .15s;left:-50px;top:-50px}
  #dm-cur.down{transform:translate(-50%,-50%) scale(.7)}
  \`;
  const bars = '<span class="dm-bars"><i></i><i></i><i></i><i></i><i></i></span>';
  const mount = () => {
    if (document.getElementById('dm-card')) return;
    const st = document.createElement('style'); st.textContent = css; document.head.appendChild(st);
    for (const id of ['dm-card','dm-user','dm-cap','dm-tag','dm-cur']) { const d = document.createElement('div'); d.id = id; document.body.appendChild(d); }
    addEventListener('mousemove', e => { const c = document.getElementById('dm-cur'); c.style.left = e.clientX+'px'; c.style.top = e.clientY+'px'; }, true);
    addEventListener('mousedown', () => document.getElementById('dm-cur').classList.add('down'), true);
    addEventListener('mouseup', () => document.getElementById('dm-cur').classList.remove('down'), true);
  };
  if (document.readyState === 'loading') addEventListener('DOMContentLoaded', mount); else mount();
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  window.__dm = {
    card(k, t, s, instant, foot) { mount(); const c = document.getElementById('dm-card');
      c.innerHTML = (k?'<div class="k">'+k+'</div>':'')+'<div class="t">'+t+'</div>'+(s?'<div class="s">'+s+'</div>':'')+(foot?'<div class="f">'+foot+'</div>':'');
      if (instant) { c.style.transition='none'; c.classList.add('on'); c.offsetHeight; c.style.transition=''; } else c.classList.add('on'); },
    hideCard() { document.getElementById('dm-card').classList.remove('on'); },
    tag(t) { mount(); const g = document.getElementById('dm-tag'); if (t) { g.textContent = t; g.classList.add('on'); } else g.classList.remove('on'); },
    user(name, initial, color, role, instant) { mount(); const u = document.getElementById('dm-user');
      u.innerHTML = '<div class="row"><div class="av" style="background:'+color+';color:'+color+'"><span style="color:#fff">'+initial+'</span></div>'+
        '<div><div class="nm">'+name+' <span style="font-weight:400;color:#9A948C">· '+role+'</span></div><div class="st"><span class="lb">Listening</span>'+bars+'</div></div></div><div class="tx"></div>';
      u.style.color = color;
      if (instant) { u.style.transition='none'; u.classList.add('on'); u.offsetHeight; u.style.transition=''; } else u.classList.add('on'); },
    hideUser() { document.getElementById('dm-user').classList.remove('on'); },
    async say(text, wps) { const u = document.getElementById('dm-user'); const tx = u.querySelector('.tx');
      u.classList.add('dm-on'); u.querySelector('.lb').textContent = 'Speaking'; tx.textContent = '';
      const w = text.split(' '); for (let i = 1; i <= w.length; i++) { tx.textContent = '“' + w.slice(0, i).join(' ') + (i === w.length ? '”' : ''); await sleep(1000 / wps); }
      u.classList.remove('dm-on'); u.querySelector('.lb').textContent = 'Listening'; },
    clearSaid() { const tx = document.querySelector('#dm-user .tx'); if (tx) tx.textContent = ''; },
    async reply(badge, color, who, text, wps) { mount(); const c = document.getElementById('dm-cap');
      c.innerHTML = '<div class="hd"><span class="b" style="background:'+color+'">'+badge+'</span><span class="who dm-on">'+who+' '+bars+'</span></div><div class="x"></div>';
      c.classList.add('on'); const x = c.querySelector('.x'); const w = text.split(' ');
      for (let i = 1; i <= w.length; i++) { x.textContent = w.slice(0, i).join(' '); await sleep(1000 / wps); }
      c.querySelector('.who').classList.remove('dm-on'); },
    hideReply() { document.getElementById('dm-cap').classList.remove('on'); },
  };
})();`;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function vaultReply(query) {
  const res = await fetch(`${API}/api/v1/vaults/${VAULT}/chat/stream`, {
    method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ query_text: query }),
  });
  const m = (await res.text()).match(/event: ui_sync\ndata: (.*)\n/);
  return JSON.parse(m[1]);
}

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: W, height: H }, recordVideo: { dir: outDir, size: { width: W, height: H } } });
  await ctx.addInitScript(OVERLAY);
  const page = await ctx.newPage();
  const t0 = Date.now();
  const timeline = { sync_marker: null, clips: [] };
  const paceFor = (id, text) => (manifest && manifest[id]) ? text.split(' ').length / manifest[id].duration : WPS;
  const mark = (id) => { if (manifest && manifest[id]) timeline.clips.push({ id, t: (Date.now() - t0) / 1000 }); };
  const dm = (fn, ...args) => page.evaluate(([fn, args]) => window.__dm[fn](...args), [fn, args]);
  const move = async (sel, steps = 25) => {
    const box = await page.locator(sel).first().boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, { steps });
  };
  // What the person said lands in the app's real input, as dictation would.
  const dictate = async (sel, text) => { await page.click(sel); await page.keyboard.type(text, { delay: 12 }); };

  // ---------- Opening ----------
  await page.goto(APP + '/');
  await page.waitForLoadState('networkidle');
  // Black frame flash: lets build.sh find the exact video time that matches t0-based timestamps.
  await page.evaluate(() => { const d = document.createElement('div'); d.id = 'dm-sync';
    d.style.cssText = 'position:fixed;inset:0;background:#000;z-index:2147483647'; document.body.appendChild(d); });
  await sleep(400);
  timeline.sync_marker = (Date.now() - t0) / 1000; // moment the black frame is removed
  await page.evaluate(() => document.getElementById('dm-sync').remove());
  const foot = 'Dramatised walkthrough: the people are simulated. Every answer comes from the running app.' +
    (manifest ? ' Voices are stock synthetic voices (Kokoro), not voice clones.' : '');
  await dm('card', 'Memories', '', '', true, foot);
  await sleep(500);
  await dm('card', 'Memories', 'A conversation across years', 'Wei Ming records his stories for his daughter. Years later, Chloe talks to them.', false, foot);
  await sleep(5200);

  // ---------- Dad records a memory ----------
  await dm('card', 'Part 1 · Wei Ming, today', 'He talks. It remembers.', '', false, foot);
  await sleep(2600);
  await page.goto(APP + '/creator');
  await page.waitForLoadState('networkidle');
  await dm('card', 'Part 1 · Wei Ming, today', 'He talks. It remembers.', '', true, foot);
  await dm('user', 'Wei Ming', 'W', '#3E5C76', 'recording for Chloe', true);
  await sleep(300);
  await dm('hideCard');
  await sleep(1200);
  await dm('tag', 'His voice is cloned only after his own spoken consent');
  await move('text=Voice cloned', 30);
  await sleep(2200);
  await dm('tag', 'He just talks: the story, the place, the day');
  const memory = 'Chloe’s first day of Primary One. She held my hand all the way to the gate at Tanjong Katong, then ran in without looking back.';
  await move('textarea', 25);
  mark('memory');
  await dm('say', memory, paceFor('memory', memory));
  await dictate('textarea', memory);
  await sleep(500);
  await dictate('input[placeholder="Place (optional)"]', 'Tanjong Katong, Singapore');
  await sleep(1500);
  await dm('clearSaid');
  await dm('tag', 'Some stories are sealed for later: an age, a wedding, a hard day');
  await page.mouse.wheel(0, 650);
  await sleep(2600);
  await page.mouse.wheel(0, 900);
  await sleep(2400);
  await dm('tag', null);
  await dm('hideUser');

  // ---------- Chloe talks to the vault ----------
  await dm('card', 'Part 2 · Chloe, years later', 'She asks. He answers.', 'Only from what he really lived and recorded.', false, foot);
  await sleep(3200);
  await page.goto(APP + '/vault');
  await page.waitForLoadState('networkidle');
  await dm('card', 'Part 2 · Chloe, years later', 'She asks. He answers.', 'Only from what he really lived and recorded.', true, foot);
  await dm('user', 'Chloe', 'C', '#B35C44', 'talking to Dad’s vault', true);
  await sleep(1200);
  await dm('hideCard');
  await sleep(2000);

  const turns = [
    { q: 'Dad, tell me about your birthday at Marina Barrage.', badge: 'REAL MEMORY · MARINA BARRAGE', color: '#3F7D58', hold: 2600 },
    { q: 'Remember our trip to Tokyo?', badge: 'NOT IN THE VAULT · NO MADE-UP MEMORIES', color: '#A87928', hold: 2600 },
    { q: 'What advice did you leave for my wedding day?', badge: 'SEALED · OPEN ON YOUR WEDDING DAY', color: '#6B5B95', hold: 2600 },
    { q: "Dad, I'm feeling lost lately.", badge: 'COMFORT CAPSULE · HENDERSON WAVES', color: '#B35C44', hold: 4200 },
  ];
  for (const [i, t] of turns.entries()) {
    const reply = await vaultReply(t.q);
    const qid = `q${i + 1}`, aid = `a${i + 1}`;
    await move('input[type=text]', 20);
    mark(qid);
    await dm('say', t.q, paceFor(qid, t.q));
    await dictate('input[type=text]', t.q);
    await sleep(250);
    await page.keyboard.press('Enter');
    await sleep(1500);
    if (manifest && manifest[aid] && manifest[aid].text !== reply.spoken_script) throw new Error(`voice clip ${aid} is stale; rerun make_voices.py`);
    mark(aid);
    await dm('reply', t.badge, t.color, 'Dad (Wei Ming)', reply.spoken_script, paceFor(aid, reply.spoken_script));
    await sleep(t.hold);
    await dm('hideReply');
    await dm('clearSaid');
    await sleep(1100);
  }
  await dm('hideUser');

  // ---------- Close ----------
  await dm('card', 'Memories', 'Keep their voice alive. Keep every word true.', 'Consent-locked voice · Grounded answers · Milestone capsules · Built with Gemini');
  await sleep(5000);

  const video = page.video();
  await ctx.close();
  fs.writeFileSync(path.join(outDir, 'timeline.json'), JSON.stringify(timeline, null, 2));
  console.log(await video.path());
  await browser.close();
})();
