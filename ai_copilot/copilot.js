/**
 * BandLab Local — Universal Cross-App AI Copilot Widget (Served from :5177/copilot.js)
 * Works seamlessly across Practice Studio (:5173), Production Workshop (:5174),
 * Media Downloader (:5175), and Auto-Player (:5176).
 */
(function () {
  if (window.__BANDLAB_COPILOT_LOADED__) return;
  window.__BANDLAB_COPILOT_LOADED__ = true;

  const AI_BASE = 'http://localhost:5177';
  const port = String(window.location.port || '');
  const CURRENT_APP =
    port === '5173' ? 'studio' :
    port === '5174' ? 'workshop' :
    port === '5175' ? 'downloader' : 'player';

  const style = document.createElement('style');
  style.textContent = `
    .bl-ai-fab-wrap {
      position: fixed; right: 20px; bottom: 16px; z-index: 9500;
      display: flex; flex-direction: column; align-items: center; gap: 6px;
      pointer-events: none; touch-action: none; user-select: none;
      transition: left 1.2s cubic-bezier(.34,1.3,.64,1), top 1.2s cubic-bezier(.34,1.3,.64,1);
    }
    .bl-ai-fab-wrap.dragging { transition: none !important; }
    .bl-ai-bubble {
      pointer-events: auto; cursor: pointer;
      background: rgba(24, 21, 38, 0.96); backdrop-filter: blur(8px);
      border: 1px solid #8b6fd4; border-radius: 14px;
      padding: 6px 12px; color: #f5efff; font: 700 11.5px/1.25 Inter, "Segoe UI", sans-serif;
      box-shadow: 0 8px 24px rgba(0,0,0,.55), 0 0 18px rgba(169,139,255,.32);
      max-width: 220px; white-space: nowrap;
      transition: opacity .25s ease, transform .25s cubic-bezier(.34,1.56,.64,1);
    }
    .bl-ai-bubble.pop { transform: scale(1.08) translateY(-3px); }
    .bl-ai-bubble.hide { opacity: 0; transform: translateY(6px) scale(.92); pointer-events: none; }
    .bl-ai-fab {
      pointer-events: auto; position: relative;
      width: 72px; height: 82px; padding: 0; border: 0; background: transparent;
      cursor: grab; display: grid; place-items: center; touch-action: none;
      filter: drop-shadow(0 8px 16px rgba(0,0,0,.6)) drop-shadow(0 0 16px rgba(169,139,255,.36));
      transition: filter .18s;
      animation: blFloat 2.1s ease-in-out infinite;
    }
    .bl-ai-fab-wrap.dragging .bl-ai-fab { cursor: grabbing; animation: none; transform: scale(1.12) rotate(-6deg); }
    .bl-ai-fab img { width: 66px; height: auto; pointer-events: none; user-select: none; -webkit-user-drag: none; }
    .bl-prov-row { background: #141822; border: 1px solid #2b3144; border-radius: 9px; padding: 8px 9px; margin-bottom: 7px; }
    .bl-prov-top { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 5px; font-size: 11.5px; }
    .bl-prov-badge { font-size: 9.5px; font-weight: 700; padding: 2px 6px; border-radius: 999px; background: #242938; color: #959eb5; }
    .bl-prov-badge.ok { background: #133128; color: #6ee7b7; border: 1px solid #215e49; }
    .bl-prov-link { font-size: 10px; color: #a78bfa; text-decoration: none; font-weight: 650; }
    .bl-prov-link:hover { text-decoration: underline; }
    .bl-ai-fab:hover {
      filter: drop-shadow(0 12px 24px rgba(0,0,0,.7)) drop-shadow(0 0 24px rgba(169,139,255,.6));
    }
    .bl-ai-fab.act-hop { animation: blHop .7s cubic-bezier(.28,.84,.42,1) 1 !important; }
    .bl-ai-fab.act-wiggle { animation: blWiggle .75s ease-in-out 1 !important; }
    .bl-ai-fab.act-tiltL { animation: blTiltL 1.1s ease-in-out 1 !important; }
    .bl-ai-fab.act-tiltR { animation: blTiltR 1.1s ease-in-out 1 !important; }
    .bl-ai-fab.act-spin { animation: blSpin .85s cubic-bezier(.34,1.4,.64,1) 1 !important; }
    .bl-ai-fab.act-dance { animation: blDance 1.0s ease-in-out 1 !important; }
    @keyframes blFloat {
      0%, 100% { transform: translateY(0) rotate(-3deg); }
      50% { transform: translateY(-10px) rotate(4deg); }
    }
    @keyframes blHop {
      0% { transform: translateY(0) scale(1,1); }
      20% { transform: translateY(4px) scale(1.15,.85); }
      50% { transform: translateY(-28px) scale(.92,1.1) rotate(-8deg); }
      80% { transform: translateY(3px) scale(1.1,.9); }
      100% { transform: translateY(0) scale(1,1); }
    }
    @keyframes blWiggle {
      0%, 100% { transform: rotate(0deg) scale(1); }
      20% { transform: rotate(-18deg) scale(1.07); }
      40% { transform: rotate(18deg) scale(1.08); }
      60% { transform: rotate(-13deg) scale(1.05); }
      80% { transform: rotate(10deg) scale(1.03); }
    }
    @keyframes blTiltL {
      0%, 100% { transform: rotate(0deg) translateX(0); }
      40%, 65% { transform: rotate(-20deg) translateX(-8px) translateY(-6px); }
    }
    @keyframes blTiltR {
      0%, 100% { transform: rotate(0deg) translateX(0); }
      40%, 65% { transform: rotate(20deg) translateX(8px) translateY(-6px); }
    }
    @keyframes blSpin {
      0% { transform: translateY(0) rotate(0deg) scale(1); }
      45% { transform: translateY(-24px) rotate(190deg) scale(1.14); }
      100% { transform: translateY(0) rotate(360deg) scale(1); }
    }
    @keyframes blDance {
      0%, 100% { transform: translateY(0) rotate(0deg); }
      25% { transform: translateY(-12px) rotate(-14deg) scale(1.06); }
      50% { transform: translateY(0) rotate(0deg) scale(1.08, .92); }
      75% { transform: translateY(-12px) rotate(14deg) scale(1.06); }
    }
    .bl-ai-drawer {
      position: fixed; right: 18px; bottom: 100px; z-index: 9501;
      width: min(390px, calc(100vw - 24px)); height: min(520px, calc(100vh - 96px));
      background: #141720; border: 1px solid #353b4d; border-radius: 16px;
      box-shadow: 0 22px 60px rgba(0,0,0,.75); display: none; flex-direction: column;
      overflow: hidden; font-family: Inter, "Segoe UI", sans-serif; color: #eceef4;
    }
    .bl-ai-drawer.open { display: flex; }
    .bl-ai-head {
      padding: 12px 14px; background: #191d28; border-bottom: 1px solid #2a2f3e;
      display: flex; align-items: center; justify-content: space-between; gap: 8px;
    }
    .bl-ai-head strong { font-size: 13.5px; display: block; color: #f3f0ff; }
    .bl-ai-head small { font-size: 10px; color: #959eb3; display: block; }
    .bl-ai-tabs { display: flex; gap: 4px; padding: 8px 12px 0; background: #141720; }
    .bl-ai-tab {
      flex: 1; padding: 6px 8px; border-radius: 8px; border: 1px solid #2b3040; background: #1a1e29;
      color: #9ba3b8; font-size: 11px; font-weight: 650; cursor: pointer;
    }
    .bl-ai-tab.active { border-color: #a98bff; background: #29223a; color: #d6c5ff; }
    .bl-ai-chat { flex: 1; overflow-y: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px; }
    .bl-msg { padding: 9px 11px; border-radius: 11px; font-size: 12px; line-height: 1.45; max-width: 92%; white-space: pre-wrap; }
    .bl-msg.user { align-self: flex-end; background: #332752; border: 1px solid #59448d; color: #f3ecff; }
    .bl-msg.ai { align-self: flex-start; background: #1b202c; border: 1px solid #2c3345; color: #e2e6f0; }
    .bl-msg-meta { margin-top: 5px; font-size: 10px; color: #9ca4b8; display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
    .bl-msg-link {
      display: inline-block; padding: 3px 8px; border-radius: 6px; background: #2d2444;
      border: 1px solid #6b53a6; color: #d7c7ff; text-decoration: none; font-weight: 650; font-size: 10.5px;
    }
    .bl-ai-chips { display: flex; gap: 5px; flex-wrap: wrap; padding: 0 12px 8px; }
    .bl-chip {
      padding: 4px 8px; border-radius: 14px; border: 1px solid #2f3546; background: #181c26;
      color: #b7bfd2; font-size: 10.5px; cursor: pointer;
    }
    .bl-chip:hover { border-color: #a98bff; color: #dfd2ff; }
    .bl-ai-form { display: flex; gap: 6px; padding: 10px 12px; border-top: 1px solid #282d3b; background: #171b24; }
    .bl-ai-form input {
      flex: 1; min-width: 0; height: 34px; padding: 0 10px; border-radius: 8px;
      border: 1px solid #353c4f; background: #10131a; color: #eef0f6; font-size: 12px; outline: none;
    }
    .bl-ai-form input:focus { border-color: #a98bff; }
    .bl-ai-send {
      height: 34px; padding: 0 13px; border-radius: 8px; border: 0;
      background: #a98bff; color: #191224; font-weight: 750; font-size: 12px; cursor: pointer;
    }
    .bl-train-pane { display: none; flex: 1; overflow-y: auto; padding: 12px; flex-direction: column; gap: 10px; font-size: 12px; }
    .bl-train-pane.active { display: flex; }
    .bl-train-box { background: #191d28; border: 1px solid #2b3142; border-radius: 10px; padding: 10px; }
    .bl-train-box label { display: block; font-size: 10.5px; color: #9ca3b5; font-weight: 700; margin-bottom: 4px; text-transform: uppercase; }
    .bl-train-box input, .bl-train-box select {
      width: 100%; height: 32px; border-radius: 7px; border: 1px solid #343b4e; background: #11141c;
      color: #eef0f6; padding: 0 8px; font-size: 12px; margin-bottom: 8px;
    }
  `;
  document.head.appendChild(style);

  const fabWrap = document.createElement('div');
  fabWrap.className = 'bl-ai-fab-wrap';
  const bubble = document.createElement('div');
  bubble.className = 'bl-ai-bubble';
  bubble.textContent = 'Ask Neon Bot anything! ⚡';
  const fab = document.createElement('button');
  fab.className = 'bl-ai-fab';
  fab.title = 'Ask Neon Bot AI anything! (BandLab Local)';
  fab.innerHTML = `<img src="${AI_BASE}/neon_bot.svg" alt="Neon Bot AI" />`;
  fabWrap.appendChild(bubble);
  fabWrap.appendChild(fab);
  document.body.appendChild(fabWrap);

  const drawer = document.createElement('div');
  drawer.className = 'bl-ai-drawer';
  const quickChips =
    CURRENT_APP === 'studio'
      ? ['i mute yung vocals', 'solo drums', 'karaoke mode', 'lakasan yung bass']
      : CURRENT_APP === 'workshop'
      ? ['gawa ka ng worship song sa G major 74 bpm', 'gawa ka ng hiphop beat parang where is the love', 'gawa ka ng lofi chill beat', 'dagdag ka ng piano']
      : ['hanap ka ng kanta ni bruno marz', 'gawa ka ng worship song sa G major', 'i mute yung vocals', 'download mo lahat ng nasa queue'];

  drawer.innerHTML = `
    <div class="bl-ai-head">
      <div style="display:flex;align-items:center;gap:8px">
        <img src="${AI_BASE}/neon_bot.svg" alt="" style="width:28px;height:auto;flex:none" />
        <div>
          <strong>Neon Bot AI</strong>
          <small id="blAiSub">Free Cloud AI + Cross-App (${CURRENT_APP.toUpperCase()})</small>
        </div>
      </div>
      <div style="display:flex;gap:5px;align-items:center">
        <button id="blAiClear" title="Clear chat history" style="border:1px solid #343a4d;background:#222736;color:#cbd2e2;border-radius:7px;padding:4px 8px;cursor:pointer;font-size:11px">🗑 Clear</button>
        <button id="blAiClose" style="border:1px solid #343a4d;background:#222736;color:#cbd2e2;border-radius:7px;padding:4px 8px;cursor:pointer;font-size:11px">✕</button>
      </div>
    </div>
    <div class="bl-ai-tabs">
      <button class="bl-ai-tab active" data-bl-tab="chat">💬 Chat & Command</button>
      <button class="bl-ai-tab" data-bl-tab="keys">⚙ API Keys</button>
      <button class="bl-ai-tab" data-bl-tab="train">🧠 Train</button>
    </div>
    <div id="blChatPane" style="display:flex;flex-direction:column;flex:1;min-height:0">
      <div id="blAiChat" class="bl-ai-chat">
        <div class="bl-msg ai">Kumusta! Ako si <b>Neon Bot AI</b> ⚡ (Multi-Provider Free Cloud AI + Cross-App Copilot). Pwede ka magtanong ng kahit ano o utusan akong mag-mute/solo, gumawa ng kahit anong beat sa Workshop, mag-search, o mag-download!</div>
      </div>
      <div class="bl-ai-chips">
        ${quickChips.map(c => `<button class="bl-chip" data-bl-chip="${c.replace(/"/g, '&quot;')}">${c}</button>`).join('')}
      </div>
      <form id="blAiForm" class="bl-ai-form">
        <input id="blAiInput" type="text" placeholder="Ask Neon Bot (hal. gawa horror beat, vocal only)…" autocomplete="off" />
        <button class="bl-ai-send" type="submit">Send</button>
      </form>
    </div>
    <div id="blKeysPane" class="bl-train-pane">
      <div class="bl-train-box">
        <label>Active Cloud AI Strategy:</label>
        <select id="blPrefProv">
          <option value="auto">⚡ Auto-Failover (Gemini → Groq → OpenRouter → Mistral → NVIDIA → Cerebras)</option>
          <option value="gemini">Google Gemini 2.5 Flash</option>
          <option value="groq">Groq (Llama 3.3 70B)</option>
          <option value="openrouter">OpenRouter (Free Models)</option>
          <option value="mistral">Mistral AI (Small Latest)</option>
          <option value="nvidia">NVIDIA NIM (Llama 3.3 70B)</option>
          <option value="cerebras">Cerebras (Llama 3.3 70B)</option>
        </select>
        <div id="blProvidersList">Loading free providers…</div>
        <button id="blSaveKeysBtn" class="bl-ai-send" style="width:100%;margin-top:4px">💾 Save API Keys to Local .env</button>
        <div id="blKeysMsg" style="margin-top:7px;font-size:11px;color:#6ee7b7"></div>
      </div>
    </div>
    <div id="blTrainPane" class="bl-train-pane">
      <div class="bl-train-box" id="blModelStats">Loading GPU model stats…</div>
      <div class="bl-train-box">
        <label>Turuan si BandLab AI ng bagong Taglish/English utos:</label>
        <input id="blTeachText" type="text" placeholder="hal. patayin mo yung boses sa practice" />
        <label>Target Action / Intent:</label>
        <select id="blTeachIntent"></select>
        <button id="blTeachBtn" class="bl-ai-send" style="width:100%">⚡ Teach & Retrain on RTX 4050</button>
        <div id="blTeachMsg" style="margin-top:7px;font-size:11px;color:#6ee7b7"></div>
      </div>
    </div>
  `;
  document.body.appendChild(drawer);

  const chatEl = drawer.querySelector('#blAiChat');
  const inputEl = drawer.querySelector('#blAiInput');
  const chatHistory = [];

  function addMsg(role, text, metaHtml = '') {
    const div = document.createElement('div');
    div.className = `bl-msg ${role}`;
    div.innerHTML = text.replace(/\*\*(.+?)\*\*/g, '<b>$1</b>') + (metaHtml ? `<div class="bl-msg-meta">${metaHtml}</div>` : '');
    chatEl.appendChild(div);
    chatEl.scrollTop = chatEl.scrollHeight;
    return div;
  }

  async function executeLocalBridge(cmd) {
    if (cmd.action === 'general_chat') return true;
    if (cmd.action === 'navigate_app' && cmd.payload?.url) {
      window.open(cmd.payload.url, '_blank');
      return true;
    }
    if (window.BANDLAB_APP_BRIDGE && typeof window.BANDLAB_APP_BRIDGE.execute === 'function') {
      try {
        await window.BANDLAB_APP_BRIDGE.execute(cmd);
        return true;
      } catch (e) {
        console.warn('[BandLab AI Bridge]', e);
      }
    }
    return false;
  }

  async function sendPrompt(text) {
    const prompt = (text || '').trim();
    if (!prompt) return;
    addMsg('user', prompt);
    inputEl.value = '';
    const thinkingEl = addMsg('ai', '⚡ Neon Bot is thinking…');
    const nowTitle = document.getElementById('nowTitle')?.textContent?.trim() || '';
    const appCtx = nowTitle ? `Now Playing: ${nowTitle}` : '';
    try {
      const res = await fetch(`${AI_BASE}/api/ai/command`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ prompt, current_app: CURRENT_APP, history: chatHistory.slice(-8), app_context: appCtx }),
      });
      const data = await res.json();
      thinkingEl.remove();
      if (!res.ok) throw new Error(data.detail || 'AI error');
      chatHistory.push({ role: 'user', content: prompt }, { role: 'assistant', content: data.reply || '' });
      let meta = data.action === 'general_chat'
        ? `<span>⚡ ${data.payload?.llm_model || 'Cloud AI'}</span>`
        : `<span>🧠 ${data.intent} (${Math.round((data.confidence || 0) * 100)}%)</span>`;
      if (data.cross_app && data.target_url) {
        meta += `<a class="bl-msg-link" href="${data.target_url}" target="_blank">Open ${data.target_app.toUpperCase()} ↗</a>`;
      } else {
        await executeLocalBridge(data);
      }
      addMsg('ai', data.reply || 'Done!', meta);
    } catch (e) {
      thinkingEl.remove();
      addMsg('ai', 'Hindi ma-reach ang BandLab AI Brain (:5177). Siguraduhing naka-run ang start_ai.bat o start.bat!');
    }
  }

  const WELCOME_HTML = 'Kumusta! Ako si <b>Neon Bot AI</b> ⚡ (Multi-Provider Free Cloud AI + Cross-App Copilot). Pwede ka magtanong ng kahit ano o utusan akong mag-mute/solo, gumawa ng kahit anong beat sa Workshop, mag-search, o mag-download!';

  async function restoreSharedHistory() {
    try {
      const res = await fetch(`${AI_BASE}/api/ai/history`);
      if (!res.ok) return;
      const data = await res.json();
      const msgs = Array.isArray(data.messages) ? data.messages : [];
      if (!msgs.length) return;
      chatEl.innerHTML = `<div class="bl-msg ai">${WELCOME_HTML}</div>`;
      chatHistory.length = 0;
      for (const m of msgs) {
        chatHistory.push({ role: m.role, content: m.content });
        if (m.role === 'user') {
          addMsg('user', m.content);
        } else {
          let meta = m.meta ? `<span>${m.meta}</span>` : '';
          if (m.cross_app && m.target_url) {
            meta += `<a class="bl-msg-link" href="${m.target_url}" target="_blank">Open ${(m.target_app || '').toUpperCase()} ↗</a>`;
          }
          addMsg('ai', m.content, meta);
        }
      }
    } catch { /* ignore when AI server offline */ }
  }

  drawer.querySelector('#blAiClear').addEventListener('click', async () => {
    try { await fetch(`${AI_BASE}/api/ai/history`, { method: 'DELETE' }); } catch { /* ignore */ }
    chatHistory.length = 0;
    chatEl.innerHTML = `<div class="bl-msg ai">${WELCOME_HTML}</div>`;
  });

  const openToggle = () => {
    drawer.classList.toggle('open');
    const isOpen = drawer.classList.contains('open');
    bubble.classList.toggle('hide', isOpen);
    if (isOpen) {
      void restoreSharedHistory();
      inputEl.focus();
    }
  };
  bubble.addEventListener('click', openToggle);
  drawer.querySelector('#blAiClose').addEventListener('click', () => {
    drawer.classList.remove('open');
    bubble.classList.remove('hide');
  });

  // --- Draggable Piggy Mascot (Distinguishes Drag vs Click so bubble NEVER disappears on drag!) ---
  let homePos = {
    x: Math.max(12, window.innerWidth - 155),
    y: Math.max(12, window.innerHeight - 135),
  };
  try {
    const savedPos = JSON.parse(localStorage.getItem('bandlab_piggy_pos') || 'null');
    if (savedPos && Number.isFinite(savedPos.x) && Number.isFinite(savedPos.y)) {
      homePos.x = Math.max(10, Math.min(window.innerWidth - 130, savedPos.x));
      homePos.y = Math.max(10, Math.min(window.innerHeight - 125, savedPos.y));
    }
  } catch { /* ignore */ }

  function setWrapPos(x, y) {
    const cx = Math.max(8, Math.min(window.innerWidth - 125, x));
    const cy = Math.max(8, Math.min(window.innerHeight - 120, y));
    fabWrap.style.right = 'auto';
    fabWrap.style.bottom = 'auto';
    fabWrap.style.left = `${cx}px`;
    fabWrap.style.top = `${cy}px`;
    return { x: cx, y: cy };
  }
  setWrapPos(homePos.x, homePos.y);

  let dragState = null;
  let justDragged = false;

  fab.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    e.preventDefault();
    fab.setPointerCapture(e.pointerId);
    const rect = fabWrap.getBoundingClientRect();
    dragState = {
      pointerId: e.pointerId,
      startX: e.clientX,
      startY: e.clientY,
      origLeft: rect.left,
      origTop: rect.top,
      moved: false,
    };
  });

  fab.addEventListener('pointermove', e => {
    if (!dragState || e.pointerId !== dragState.pointerId) return;
    const dx = e.clientX - dragState.startX;
    const dy = e.clientY - dragState.startY;
    if (!dragState.moved && Math.hypot(dx, dy) > 6) {
      dragState.moved = true;
      fabWrap.classList.add('dragging');
      bubble.classList.remove('hide');
      bubble.textContent = 'Wheee! ⚡🤖';
    }
    if (dragState.moved) {
      setWrapPos(dragState.origLeft + dx, dragState.origTop + dy);
    }
  });

  function finishDrag(e) {
    if (!dragState || e.pointerId !== dragState.pointerId) return;
    const wasDrag = dragState.moved;
    dragState = null;
    fabWrap.classList.remove('dragging');
    if (wasDrag) {
      justDragged = true;
      const rect = fabWrap.getBoundingClientRect();
      homePos = setWrapPos(rect.left, rect.top);
      try { localStorage.setItem('bandlab_piggy_pos', JSON.stringify(homePos)); } catch { /* ignore */ }
      if (!drawer.classList.contains('open')) {
        bubble.classList.remove('hide');
        bubble.textContent = BUBBLE_MSGS[msgIdx];
        bubble.classList.add('pop');
        setTimeout(() => bubble.classList.remove('pop'), 320);
      }
      setTimeout(() => { justDragged = false; }, 120);
    } else {
      openToggle();
    }
  }
  fab.addEventListener('pointerup', finishDrag);
  fab.addEventListener('pointercancel', finishDrag);
  fab.addEventListener('dragstart', e => e.preventDefault());
  window.addEventListener('resize', () => {
    homePos = setWrapPos(homePos.x, homePos.y);
  });

  // --- Cute Random Idle Movements & Rotating "Ask Neon Bot anything!" Speech Bubble ---
  const BUBBLE_MSGS = [
    'Ask Neon Bot anything! ⚡',
    'Gawa tayo ng beat? 🎹',
    'Mute vocals? Sabihin mo lang! 🎚',
    'Need chords or lyrics? 🎸',
    'Hanap tayo ng song? 🎵',
    'Ask me anything! 💜🤖',
    'Ready mag-practice? 🥁',
    'Click mo lang ako! ✨',
  ];
  const MOVE_CLASSES = ['act-hop', 'act-wiggle', 'act-tiltL', 'act-tiltR', 'act-spin', 'act-dance'];
  let msgIdx = 0;

  function triggerRandomMove() {
    if (drawer.classList.contains('open') || dragState) return;
    const cls = MOVE_CLASSES[Math.floor(Math.random() * MOVE_CLASSES.length)];
    fab.classList.remove(...MOVE_CLASSES);
    void fab.offsetWidth;
    fab.classList.add(cls);
    setTimeout(() => fab.classList.remove(cls), 1150);

    // Playful little roam around current home position (stays safely inside screen)
    const ox = Math.round((Math.random() - 0.5) * 70);
    const oy = Math.round((Math.random() - 0.5) * 36);
    setWrapPos(homePos.x + ox, homePos.y + oy);
  }

  function scheduleNextMove() {
    const delay = 2100 + Math.floor(Math.random() * 2200);
    setTimeout(() => {
      triggerRandomMove();
      scheduleNextMove();
    }, delay);
  }
  setTimeout(triggerRandomMove, 900);
  scheduleNextMove();

  setInterval(() => {
    if (drawer.classList.contains('open') || dragState) return;
    bubble.classList.remove('hide');
    msgIdx = (msgIdx + 1) % BUBBLE_MSGS.length;
    bubble.textContent = BUBBLE_MSGS[msgIdx];
    bubble.classList.add('pop');
    setTimeout(() => bubble.classList.remove('pop'), 320);
  }, 4200);
  drawer.querySelector('#blAiForm').addEventListener('submit', e => { e.preventDefault(); void sendPrompt(inputEl.value); });
  drawer.querySelectorAll('[data-bl-chip]').forEach(btn => {
    btn.addEventListener('click', () => void sendPrompt(btn.dataset.blChip));
  });

  async function loadProvidersUi() {
    try {
      const res = await fetch(`${AI_BASE}/api/ai/providers`);
      if (!res.ok) return;
      const data = await res.json();
      drawer.querySelector('#blPrefProv').value = data.preferred || 'auto';
      const box = drawer.querySelector('#blProvidersList');
      box.innerHTML = (data.providers || []).map(p => `
        <div class="bl-prov-row">
          <div class="bl-prov-top">
            <strong>${p.name}</strong>
            <span class="bl-prov-badge ${p.configured ? 'ok' : ''}">${p.configured ? '🟢 Ready' : '⚪ Not Set'}</span>
          </div>
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:5px">
            <small style="font-size:10px;color:#8e96ac">${p.note}</small>
            <a class="bl-prov-link" href="${p.signup_url}" target="_blank" rel="noopener">Get Free Key ↗</a>
          </div>
          <input type="password" data-env-key="${p.env_key}" placeholder="${p.configured ? 'Saved (' + p.masked_key + ') — paste new key to replace' : 'Paste ' + p.env_key + '…'}" style="margin-bottom:0" />
        </div>
      `).join('');
    } catch { /* ignore */ }
  }

  async function loadStats() {
    try {
      const res = await fetch(`${AI_BASE}/api/ai/status`);
      const data = await res.json();
      const r = data.report || {};
      const readyN = data.providers?.ready_count ?? 0;
      drawer.querySelector('#blAiSub').textContent = readyN > 0
        ? `⚡ ${readyN} Cloud Provider${readyN > 1 ? 's' : ''} Ready · Cross-App (${CURRENT_APP.toUpperCase()})`
        : `⚙ Add Free API Key in Keys Tab · Cross-App (${CURRENT_APP.toUpperCase()})`;
      drawer.querySelector('#blModelStats').innerHTML = `
        <b>Cloud Brain:</b> ${readyN} Free Provider(s) Connected<br>
        <b>Command Router:</b> BandLabNeuralBrain (${r.val_accuracy_pct || 100}% Acc)<br>
        <b>Training Samples:</b> ${r.num_samples || 0} (${r.user_taught_samples || 0} user-taught)
      `;
      const sel = drawer.querySelector('#blTeachIntent');
      if (!sel.options.length && Array.isArray(data.intents)) {
        sel.innerHTML = data.intents.map(i => `<option value="${i}">${i}</option>`).join('');
      }
    } catch {
      drawer.querySelector('#blModelStats').textContent = 'Neon Bot AI (:5177) offline — run start_ai.bat or start.bat.';
    }
  }

  drawer.querySelectorAll('.bl-ai-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      drawer.querySelectorAll('.bl-ai-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      const target = tab.dataset.blTab;
      drawer.querySelector('#blChatPane').style.display = target === 'chat' ? 'flex' : 'none';
      drawer.querySelector('#blKeysPane').classList.toggle('active', target === 'keys');
      drawer.querySelector('#blTrainPane').classList.toggle('active', target === 'train');
      if (target === 'keys') void loadProvidersUi();
      if (target === 'train') void loadStats();
    });
  });

  drawer.querySelector('#blSaveKeysBtn').addEventListener('click', async () => {
    const preferred = drawer.querySelector('#blPrefProv').value;
    const keys = {};
    drawer.querySelectorAll('#blProvidersList input[data-env-key]').forEach(inp => {
      const val = inp.value.trim();
      if (val) keys[inp.dataset.envKey] = val;
    });
    const msg = drawer.querySelector('#blKeysMsg');
    msg.textContent = 'Saving to local ai_copilot/.env…';
    try {
      const res = await fetch(`${AI_BASE}/api/ai/providers`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ preferred, keys }),
      });
      if (!res.ok) throw new Error('Could not save keys');
      const data = await res.json();
      msg.textContent = `✅ Saved! ${data.ready_count} free provider(s) active (preferred: ${data.preferred}).`;
      void loadProvidersUi();
      void loadStats();
    } catch (e) {
      msg.textContent = '❌ ' + e.message;
    }
  });

  drawer.querySelector('#blTeachBtn').addEventListener('click', async () => {
    const text = drawer.querySelector('#blTeachText').value.trim();
    const intent = drawer.querySelector('#blTeachIntent').value;
    const msg = drawer.querySelector('#blTeachMsg');
    if (!text) return;
    msg.textContent = 'Training on RTX 4050 GPU…';
    try {
      const res = await fetch(`${AI_BASE}/api/ai/teach`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text, intent }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Retrain failed');
      drawer.querySelector('#blTeachText').value = '';
      msg.textContent = `✅ Retrained in ${data.report.elapsed_sec}s! New Val Accuracy: ${data.report.val_accuracy_pct}%`;
      void loadStats();
    } catch (e) {
      msg.textContent = '❌ ' + e.message;
    }
  });

  // Poll Cross-App Command Bus so commands sent from ANOTHER BandLab tab execute automatically!
  setInterval(async () => {
    if (document.hidden) return;
    try {
      const res = await fetch(`${AI_BASE}/api/ai/bus/${CURRENT_APP}`);
      if (!res.ok) return;
      const data = await res.json();
      if (Array.isArray(data.actions) && data.actions.length) {
        for (const act of data.actions) {
          await executeLocalBridge(act);
          addMsg('ai', `⚡ Executed cross-app command: **${act.prompt}**`);
        }
      }
    } catch { /* ignore when AI server offline */ }
  }, 2200);

  void loadStats();
  void restoreSharedHistory();
})();
