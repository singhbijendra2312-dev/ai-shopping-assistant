/**
 * AI Shopping Assistant Widget
 * ─────────────────────────────
 * Embeds a floating chat bubble into any eCommerce page.
 *
 * Usage (single script tag):
 *   <script>
 *     window.ShopAssist = {
 *       clientId: 'your-store-id',
 *       apiUrl:   'http://localhost:8000',   // your backend URL
 *       title:    'Shopping Assistant',       // optional
 *       color:    '#6366f1',                  // optional accent color
 *     };
 *   </script>
 *   <script src="http://localhost:8000/static/widget.js"></script>
 */

(function () {
  'use strict';

  // ── Config ──────────────────────────────────────────────────────────────────
  const cfg = window.ShopAssist || {};
  const CLIENT_ID  = cfg.clientId || 'demo-store';
  const API_URL    = (cfg.apiUrl  || 'http://localhost:8000').replace(/\/$/, '');
  const API_KEY    = cfg.apiKey   || '';            // Phase 4: X-API-Key header
  const TITLE      = cfg.title    || 'Shopping Assistant';
  const ACCENT     = cfg.color    || '#6366f1';
  const SESSION_ID = 'sa-' + Math.random().toString(36).slice(2, 9);

  // ── State ───────────────────────────────────────────────────────────────────
  let isOpen    = false;
  let isLoading = false;

  // ── CSS ─────────────────────────────────────────────────────────────────────
  const css = `
    #sa-widget * { box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }

    /* Bubble button */
    #sa-bubble {
      position: fixed; bottom: 24px; right: 24px; z-index: 99999;
      width: 56px; height: 56px; border-radius: 50%;
      background: ${ACCENT}; color: #fff; border: none; cursor: pointer;
      box-shadow: 0 4px 20px rgba(0,0,0,0.25);
      display: flex; align-items: center; justify-content: center;
      transition: transform 0.2s, box-shadow 0.2s;
      font-size: 24px;
    }
    #sa-bubble:hover { transform: scale(1.08); box-shadow: 0 6px 24px rgba(0,0,0,0.3); }

    /* Panel */
    #sa-panel {
      position: fixed; bottom: 92px; right: 24px; z-index: 99998;
      width: 380px; height: 580px; max-height: 80vh;
      background: #fff; border-radius: 16px;
      box-shadow: 0 8px 40px rgba(0,0,0,0.18);
      display: flex; flex-direction: column; overflow: hidden;
      transform: scale(0.95) translateY(12px); opacity: 0;
      transition: transform 0.22s ease, opacity 0.22s ease;
      pointer-events: none;
    }
    #sa-panel.sa-open {
      transform: scale(1) translateY(0); opacity: 1; pointer-events: all;
    }

    /* Header */
    #sa-header {
      background: ${ACCENT}; color: #fff;
      padding: 14px 16px; display: flex; align-items: center; gap: 10px;
    }
    #sa-header-icon { font-size: 20px; }
    #sa-header-title { font-weight: 600; font-size: 15px; flex: 1; }
    #sa-header-close {
      background: none; border: none; color: #fff; cursor: pointer;
      font-size: 20px; line-height: 1; padding: 0 2px; opacity: 0.8;
    }
    #sa-header-close:hover { opacity: 1; }
    #sa-status { font-size: 11px; opacity: 0.75; }

    /* Messages */
    #sa-messages {
      flex: 1; overflow-y: auto; padding: 16px 14px;
      display: flex; flex-direction: column; gap: 10px;
      scroll-behavior: smooth;
    }
    #sa-messages::-webkit-scrollbar { width: 4px; }
    #sa-messages::-webkit-scrollbar-thumb { background: #e2e8f0; border-radius: 4px; }

    /* Bubbles */
    .sa-msg { display: flex; flex-direction: column; max-width: 85%; }
    .sa-msg.sa-user { align-self: flex-end; align-items: flex-end; }
    .sa-msg.sa-bot  { align-self: flex-start; align-items: flex-start; }
    .sa-bubble-text {
      padding: 10px 14px; border-radius: 16px; font-size: 13.5px; line-height: 1.5;
    }
    .sa-user .sa-bubble-text { background: ${ACCENT}; color: #fff; border-bottom-right-radius: 4px; }
    .sa-bot  .sa-bubble-text { background: #f1f5f9; color: #1e293b; border-bottom-left-radius: 4px; }
    .sa-msg-time { font-size: 10px; color: #94a3b8; margin-top: 3px; padding: 0 4px; }

    /* Typing indicator */
    .sa-typing { display: flex; gap: 4px; align-items: center; padding: 12px 14px; }
    .sa-dot {
      width: 7px; height: 7px; border-radius: 50%; background: #94a3b8;
      animation: sa-bounce 1.2s infinite;
    }
    .sa-dot:nth-child(2) { animation-delay: 0.2s; }
    .sa-dot:nth-child(3) { animation-delay: 0.4s; }
    @keyframes sa-bounce {
      0%, 60%, 100% { transform: translateY(0); }
      30% { transform: translateY(-6px); }
    }

    /* Product cards */
    .sa-products {
      display: flex; gap: 10px; overflow-x: auto;
      padding: 8px 14px 4px; scroll-snap-type: x mandatory;
    }
    .sa-products::-webkit-scrollbar { height: 3px; }
    .sa-products::-webkit-scrollbar-thumb { background: #e2e8f0; border-radius: 3px; }

    .sa-card {
      min-width: 160px; max-width: 160px; border-radius: 12px;
      border: 1px solid #e2e8f0; overflow: hidden; scroll-snap-align: start;
      background: #fff; transition: box-shadow 0.15s;
      flex-shrink: 0;
    }
    .sa-card:hover { box-shadow: 0 4px 16px rgba(0,0,0,0.1); }
    .sa-card-img {
      width: 100%; height: 110px; object-fit: cover;
      background: #f8fafc; display: block;
    }
    .sa-card-img-placeholder {
      width: 100%; height: 110px; background: linear-gradient(135deg, #f1f5f9, #e2e8f0);
      display: flex; align-items: center; justify-content: center;
      font-size: 32px;
    }
    .sa-card-body { padding: 10px; }
    .sa-card-name {
      font-size: 12px; font-weight: 600; color: #0f172a;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
      overflow: hidden; line-height: 1.4; margin-bottom: 6px;
    }
    .sa-card-brand { font-size: 10px; color: #64748b; margin-bottom: 4px; text-transform: uppercase; letter-spacing: 0.03em; }
    .sa-card-price { font-size: 14px; font-weight: 700; color: ${ACCENT}; }
    .sa-card-badges { display: flex; gap: 4px; margin-top: 6px; flex-wrap: wrap; }
    .sa-badge {
      font-size: 9px; font-weight: 600; padding: 2px 6px; border-radius: 20px;
      text-transform: uppercase; letter-spacing: 0.04em;
    }
    .sa-badge-stock   { background: #dcfce7; color: #16a34a; }
    .sa-badge-nostock { background: #fee2e2; color: #dc2626; }
    .sa-badge-score   { background: #f1f5f9; color: #64748b; }

    /* Input area */
    #sa-input-area {
      padding: 10px 12px; border-top: 1px solid #f1f5f9;
      display: flex; gap: 8px; align-items: flex-end;
    }
    #sa-input {
      flex: 1; border: 1.5px solid #e2e8f0; border-radius: 12px;
      padding: 9px 12px; font-size: 13.5px; resize: none; outline: none;
      max-height: 100px; line-height: 1.4; color: #1e293b;
      transition: border-color 0.15s;
    }
    #sa-input:focus { border-color: ${ACCENT}; }
    #sa-input::placeholder { color: #94a3b8; }
    #sa-send {
      width: 38px; height: 38px; border-radius: 10px;
      background: ${ACCENT}; color: #fff; border: none; cursor: pointer;
      display: flex; align-items: center; justify-content: center;
      flex-shrink: 0; transition: opacity 0.15s;
      font-size: 16px;
    }
    #sa-send:disabled { opacity: 0.4; cursor: not-allowed; }

    /* Suggestions */
    .sa-suggestions { display: flex; flex-wrap: wrap; gap: 6px; padding: 0 14px 10px; }
    .sa-suggestion {
      font-size: 12px; padding: 5px 10px; border-radius: 20px;
      border: 1.5px solid ${ACCENT}; color: ${ACCENT};
      background: #fff; cursor: pointer; transition: all 0.15s;
    }
    .sa-suggestion:hover { background: ${ACCENT}; color: #fff; }

    @media (max-width: 420px) {
      #sa-panel { width: calc(100vw - 16px); right: 8px; bottom: 80px; }
      #sa-bubble { right: 16px; bottom: 16px; }
    }
  `;

  // ── DOM helpers ─────────────────────────────────────────────────────────────
  function el(tag, attrs = {}, ...children) {
    const node = document.createElement(tag);
    Object.entries(attrs).forEach(([k, v]) => {
      if (k === 'cls') node.className = v;
      else if (k === 'html') node.innerHTML = v;
      else if (k === 'text') node.textContent = v;
      else node.setAttribute(k, v);
    });
    children.forEach(c => c && node.appendChild(typeof c === 'string' ? document.createTextNode(c) : c));
    return node;
  }

  function fmt(date) {
    return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  // ── Build widget DOM ─────────────────────────────────────────────────────────
  function buildWidget() {
    // Inject styles
    const style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);

    const wrapper = el('div', { id: 'sa-widget' });

    // Bubble button
    const bubble = el('button', { id: 'sa-bubble', 'aria-label': 'Open Shopping Assistant' }, '🛍️');
    bubble.onclick = togglePanel;

    // Panel
    const panel = el('div', { id: 'sa-panel' });

    // Header
    const header = el('div', { id: 'sa-header' });
    header.appendChild(el('span', { id: 'sa-header-icon' }, '🛍️'));
    const headerInfo = el('div', { style: 'flex:1' });
    headerInfo.appendChild(el('div', { id: 'sa-header-title' }, TITLE));
    headerInfo.appendChild(el('div', { id: 'sa-status' }, 'Powered by AI'));
    header.appendChild(headerInfo);
    const closeBtn = el('button', { id: 'sa-header-close', 'aria-label': 'Close' }, '×');
    closeBtn.onclick = togglePanel;
    header.appendChild(closeBtn);
    panel.appendChild(header);

    // Messages container
    const messages = el('div', { id: 'sa-messages' });
    panel.appendChild(messages);

    // Input area
    const inputArea = el('div', { id: 'sa-input-area' });
    const input = el('textarea', {
      id: 'sa-input', rows: '1',
      placeholder: 'Ask me anything... e.g. running shoes under ₹3000',
    });
    input.onkeydown = (e) => {
      if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMessage(); }
    };
    input.oninput = () => {
      input.style.height = 'auto';
      input.style.height = Math.min(input.scrollHeight, 100) + 'px';
    };
    const sendBtn = el('button', { id: 'sa-send', 'aria-label': 'Send' }, '➤');
    sendBtn.onclick = sendMessage;
    inputArea.appendChild(input);
    inputArea.appendChild(sendBtn);
    panel.appendChild(inputArea);

    wrapper.appendChild(bubble);
    wrapper.appendChild(panel);
    document.body.appendChild(wrapper);

    // Show welcome message + suggestions
    addBotMessage(
      `Hi! I'm your ${TITLE}. Tell me what you're looking for — product type, budget, brand — and I'll find the best options for you.`,
      []
    );
    showSuggestions([
      'Running shoes under ₹5000',
      'Wireless headphones',
      'Budget smartwatch',
      'Gym equipment',
    ]);
  }

  // ── Panel toggle ────────────────────────────────────────────────────────────
  function togglePanel() {
    isOpen = !isOpen;
    const panel = document.getElementById('sa-panel');
    const bubble = document.getElementById('sa-bubble');
    if (isOpen) {
      panel.classList.add('sa-open');
      bubble.textContent = '✕';
      document.getElementById('sa-input').focus();
    } else {
      panel.classList.remove('sa-open');
      bubble.textContent = '🛍️';
    }
  }

  // ── Message rendering ───────────────────────────────────────────────────────
  function addUserMessage(text) {
    const msg = el('div', { cls: 'sa-msg sa-user' });
    msg.appendChild(el('div', { cls: 'sa-bubble-text', text }));
    msg.appendChild(el('div', { cls: 'sa-msg-time', text: fmt(new Date()) }));
    getMessages().appendChild(msg);
    scrollBottom();
    return msg;
  }

  function addBotMessage(text, products = []) {
    const wrap = el('div', { style: 'display:flex;flex-direction:column;gap:6px' });

    const msg = el('div', { cls: 'sa-msg sa-bot' });
    msg.appendChild(el('div', { cls: 'sa-bubble-text', text }));
    msg.appendChild(el('div', { cls: 'sa-msg-time', text: fmt(new Date()) }));
    wrap.appendChild(msg);

    if (products && products.length > 0) {
      wrap.appendChild(buildProductCards(products));
    }

    getMessages().appendChild(wrap);
    scrollBottom();
    return wrap;
  }

  function showTyping() {
    const typing = el('div', { cls: 'sa-msg sa-bot', id: 'sa-typing' });
    const bubble = el('div', { cls: 'sa-bubble-text sa-typing' });
    bubble.appendChild(el('div', { cls: 'sa-dot' }));
    bubble.appendChild(el('div', { cls: 'sa-dot' }));
    bubble.appendChild(el('div', { cls: 'sa-dot' }));
    typing.appendChild(bubble);
    getMessages().appendChild(typing);
    scrollBottom();
  }

  function removeTyping() {
    const t = document.getElementById('sa-typing');
    if (t) t.remove();
  }

  function showSuggestions(items) {
    const existing = document.getElementById('sa-suggestions');
    if (existing) existing.remove();

    const row = el('div', { cls: 'sa-suggestions', id: 'sa-suggestions' });
    items.forEach(text => {
      const chip = el('button', { cls: 'sa-suggestion', text });
      chip.onclick = () => {
        row.remove();
        document.getElementById('sa-input').value = text;
        sendMessage();
      };
      row.appendChild(chip);
    });
    getMessages().after(row);
  }

  // ── Product cards ───────────────────────────────────────────────────────────
  function buildProductCards(products) {
    const row = el('div', { cls: 'sa-products' });
    products.forEach(p => {
      const card = el('div', { cls: 'sa-card' });

      // Image
      if (p.image_url) {
        const img = el('img', { cls: 'sa-card-img', src: p.image_url, alt: p.name });
        img.onerror = () => img.replaceWith(placeholder(p.category));
        card.appendChild(img);
      } else {
        card.appendChild(placeholder(p.category));
      }

      // Body
      const body = el('div', { cls: 'sa-card-body' });
      if (p.brand) body.appendChild(el('div', { cls: 'sa-card-brand', text: p.brand }));
      body.appendChild(el('div', { cls: 'sa-card-name', text: p.name }));
      body.appendChild(el('div', { cls: 'sa-card-price', text: '₹' + Number(p.price).toLocaleString('en-IN') }));

      const badges = el('div', { cls: 'sa-card-badges' });
      badges.appendChild(el('span', {
        cls: p.in_stock ? 'sa-badge sa-badge-stock' : 'sa-badge sa-badge-nostock',
        text: p.in_stock ? 'In Stock' : 'Out of Stock',
      }));
      if (p.score) {
        badges.appendChild(el('span', {
          cls: 'sa-badge sa-badge-score',
          text: 'Match ' + Math.round(p.score * 100) + '%',
        }));
      }
      body.appendChild(badges);
      card.appendChild(body);
      row.appendChild(card);
    });
    return row;
  }

  function placeholder(category) {
    const icons = {
      footwear: '👟', electronics: '🎧', clothing: '👕',
      bags: '🎒', sports: '⚽', general: '🛍️',
    };
    return el('div', {
      cls: 'sa-card-img-placeholder',
      text: icons[category] || '🛍️',
    });
  }

  // ── Send message ────────────────────────────────────────────────────────────
  async function sendMessage() {
    if (isLoading) return;
    const input = document.getElementById('sa-input');
    const text  = input.value.trim();
    if (!text) return;

    // Remove suggestions
    const sugg = document.getElementById('sa-suggestions');
    if (sugg) sugg.remove();

    input.value = '';
    input.style.height = 'auto';
    addUserMessage(text);
    setLoading(true);
    showTyping();

    try {
      const headers = { 'Content-Type': 'application/json' };
      if (API_KEY) headers['X-API-Key'] = API_KEY;

      const res = await fetch(`${API_URL}/api/v1/chat`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          client_id: CLIENT_ID,
          session_id: SESSION_ID,
          message: text,
        }),
      });

      if (!res.ok) throw new Error(`Server error ${res.status}`);
      const data = await res.json();

      removeTyping();
      addBotMessage(data.message, data.products || []);

    } catch (err) {
      removeTyping();
      addBotMessage('Sorry, I ran into a problem. Please try again in a moment.');
      console.error('[ShopAssist]', err);
    } finally {
      setLoading(false);
      input.focus();
    }
  }

  // ── Utilities ───────────────────────────────────────────────────────────────
  function getMessages() { return document.getElementById('sa-messages'); }
  function scrollBottom() {
    const m = getMessages();
    if (m) m.scrollTop = m.scrollHeight;
  }
  function setLoading(val) {
    isLoading = val;
    const btn = document.getElementById('sa-send');
    const inp = document.getElementById('sa-input');
    if (btn) btn.disabled = val;
    if (inp) inp.disabled = val;
    document.getElementById('sa-status').textContent = val ? 'Thinking...' : 'Powered by AI';
  }

  // ── Init ─────────────────────────────────────────────────────────────────────
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buildWidget);
  } else {
    buildWidget();
  }

})();
