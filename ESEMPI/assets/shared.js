/**
 * Helper condivisi dai mockup ESEMPI.
 * Dati: window.MOCK, generato da META27 (staging).
 */
export const TODAY = new Date('2026-11-28T12:00:00Z');

export const PERIODS = [
  { value: 30, label: 'Ultimi 30 giorni', short: '30 giorni' },
  { value: 90, label: 'Ultimi 3 mesi', short: '3 mesi' },
  { value: 365, label: 'Ultimo anno', short: '1 anno' },
  { value: 0, label: 'Da sempre', short: 'sempre' },
];

export const TOPS = [
  { value: 0, label: 'Tutte le posizioni', short: 'tutte' },
  { value: 8, label: 'Solo Top 8', short: 'Top 8' },
  { value: 1, label: 'Solo i vincitori', short: 'vincitori' },
];

const nf0 = new Intl.NumberFormat('it-IT', { maximumFractionDigits: 0 });
const nf1 = new Intl.NumberFormat('it-IT', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const MONTHS = ['gen', 'feb', 'mar', 'apr', 'mag', 'giu', 'lug', 'ago', 'set', 'ott', 'nov', 'dic'];

export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
}[char]));

export const num = (value) => nf0.format(Number(value) || 0);
export const pct = (value, digits = 1) => {
  const number = Number(value) || 0;
  const formatted = digits === 0 || Number.isInteger(number) ? nf0.format(number) : nf1.format(number);
  return `${formatted}%`;
};
export const copies = (value) => nf1.format(Number(value) || 0);

export const formatName = (format) => (format === 'Modern' ? 'Modern' : 'Standard');
export const periodLabel = (days) => PERIODS.find((p) => p.value === Number(days))?.label || 'Ultimi 3 mesi';
export const periodShort = (days) => PERIODS.find((p) => p.value === Number(days))?.short || '3 mesi';
export const topLabel = (top) => TOPS.find((t) => t.value === Number(top))?.short || 'tutte';

export const getFormat = (format) => window.MOCK.formats[format] || window.MOCK.formats.Modern;

export function cutoffIso(days) {
  if (!Number(days)) return null;
  const cutoff = new Date(TODAY);
  cutoff.setUTCDate(cutoff.getUTCDate() - Number(days));
  return cutoff.toISOString().slice(0, 10);
}

export function formatDate(iso, { year = true, short = false } = {}) {
  if (!iso) return '—';
  const [y, m, d] = String(iso).slice(0, 10).split('-').map(Number);
  const month = MONTHS[(m || 1) - 1];
  return short ? `${d} ${month}` : `${d} ${month}${year ? ` ${y}` : ''}`;
}

export function periodMeta(format, days) {
  return getFormat(format).periods[String(days)] || getFormat(format).periods['90'];
}

export function archetypeMeta(format, days) {
  return periodMeta(format, days).archetypes;
}

export function conversion(archetype) {
  return archetype.lists ? (archetype.top8 / archetype.lists) * 100 : 0;
}

export function filterDecks(state) {
  const cutoff = cutoffIso(state.days);
  const query = (state.q || '').trim().toLowerCase();
  const top = Number(state.top) || 0;
  let decks = getFormat(state.format).decks.filter((deck) => {
    if (cutoff && deck.date < cutoff) return false;
    if (state.archetype && deck.archetype !== state.archetype) return false;
    if (state.card && !deck.cards.includes(state.card)) return false;
    if (top === 8 && deck.position > 8) return false;
    if (top === 1 && deck.position !== 1) return false;
    if (query) {
      const haystack = `${deck.player} ${deck.archetype} ${deck.tournament} ${deck.store} ${deck.date}`.toLowerCase();
      if (!haystack.includes(query)) return false;
    }
    return true;
  });
  const sort = state.sort || 'recent';
  decks = decks.slice().sort((a, b) => {
    if (sort === 'player') return a.player.localeCompare(b.player, 'it');
    if (sort === 'position') return a.position - b.position || b.date.localeCompare(a.date);
    return b.date.localeCompare(a.date) || a.position - b.position;
  });
  return decks;
}

export function topCards(format, days, archetype = '', limit = 8) {
  if (!archetype) {
    return periodMeta(format, days).topCards.slice(0, limit).map((card) => ({ ...card }));
  }
  const cutoff = cutoffIso(days);
  const decks = getFormat(format).decks.filter((deck) => {
    if (cutoff && deck.date < cutoff) return false;
    return deck.archetype === archetype;
  });
  const map = new Map();
  for (const deck of decks) {
    const seen = new Set();
    for (const [qty, name] of deck.main) {
      if (!map.has(name)) map.set(name, { name, lists: 0, copies: 0 });
      const entry = map.get(name);
      entry.copies += qty;
      if (!seen.has(name)) {
        entry.lists += 1;
        seen.add(name);
      }
    }
  }
  const total = decks.length || 1;
  return [...map.values()]
    .map((card) => ({
      name: card.name,
      lists: card.lists,
      share: Math.round((card.lists / total) * 1000) / 10,
      copies: Math.round((card.copies / card.lists) * 10) / 10,
    }))
    .sort((a, b) => b.lists - a.lists || b.copies - a.copies || a.name.localeCompare(b.name, 'it'))
    .slice(0, limit);
}

export function signatureCards(format, archetype, limit = 4) {
  return topCards(format, 90, archetype, limit);
}

export function averagePosition(format, days, archetype) {
  const cutoff = cutoffIso(days);
  const decks = getFormat(format).decks.filter((deck) => {
    if (cutoff && deck.date < cutoff) return false;
    return !archetype || deck.archetype === archetype;
  });
  if (!decks.length) return null;
  return decks.reduce((sum, deck) => sum + deck.position, 0) / decks.length;
}

export function statsFor(format, days) {
  const meta = periodMeta(format, days);
  const cutoff = cutoffIso(days);
  const decks = getFormat(format).decks.filter((deck) => !cutoff || deck.date >= cutoff);
  return {
    lists: meta.total,
    archetypes: meta.archetypes.length,
    tournaments: new Set(decks.map((deck) => deck.tournament)).size,
    players: new Set(decks.map((deck) => deck.player)).size,
    decks,
  };
}

export function debounce(fn, ms = 250) {
  let timer;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), ms);
  };
}

export function animateNumber(el, to, { decimals = 0, suffix = '', duration = 620 } = {}) {
  if (!el) return;
  const target = Number(to) || 0;
  const from = Number(el.dataset.value) || 0;
  el.dataset.value = String(target);
  if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) {
    el.textContent = `${decimals ? nf1.format(target) : nf0.format(target)}${suffix}`;
    return;
  }
  const start = performance.now();
  const step = (now) => {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const value = from + (target - from) * eased;
    el.textContent = `${decimals ? nf1.format(value) : nf0.format(value)}${suffix}`;
    if (t < 1) requestAnimationFrame(step);
    else el.textContent = `${decimals ? nf1.format(target) : nf0.format(target)}${suffix}`;
  };
  requestAnimationFrame(step);
}

export function growBars(root, selector = '[data-width]') {
  const bars = [...root.querySelectorAll(selector)];
  bars.forEach((bar, index) => {
    bar.style.transitionDelay = `${Math.min(index * 34, 260)}ms`;
    requestAnimationFrame(() => {
      bar.style.width = `${Math.max(0, Number(bar.dataset.width) || 0)}%`;
    });
  });
}

export function stagger(nodes, ms = 30) {
  [...nodes].forEach((node, index) => {
    node.style.animationDelay = `${index * ms}ms`;
  });
}

export function segmented(root, onChange) {
  if (!root) return;
  const buttons = [...root.querySelectorAll('button[data-value]')];
  const activate = (button, emit = true) => {
    buttons.forEach((item) => item.setAttribute('aria-pressed', String(item === button)));
    if (emit) onChange?.(button.dataset.value, button);
  };
  buttons.forEach((button) => {
    button.addEventListener('click', () => activate(button));
    button.addEventListener('keydown', (event) => {
      if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
      event.preventDefault();
      const index = buttons.indexOf(button);
      const next = event.key === 'Home' ? 0
        : event.key === 'End' ? buttons.length - 1
        : event.key === 'ArrowRight' ? (index + 1) % buttons.length
        : (index - 1 + buttons.length) % buttons.length;
      buttons[next].focus();
      activate(buttons[next]);
    });
  });
}

export function syncSegmented(root, value) {
  if (!root) return;
  root.querySelectorAll('button[data-value]').forEach((button) => {
    button.setAttribute('aria-pressed', String(String(button.dataset.value) === String(value)));
  });
}

export function cardChips(container, cards, { active = '', onPick } = {}) {
  if (!container) return;
  const max = Math.max(...cards.map((card) => card.share), 1);
  container.innerHTML = cards.map((card) => `
    <button class="card-chip" type="button" data-card="${esc(card.name)}" aria-pressed="${card.name === active}">
      <span class="cc-name">${esc(card.name)}</span>
      <span class="cc-share">${pct(card.share)}</span>
      <span class="cc-meta">${num(card.lists)} liste · ${copies(card.copies)} copie</span>
      <span class="cc-bar"><i data-width="${Math.round((card.share / max) * 100)}"></i></span>
    </button>`).join('');
  growBars(container, '.cc-bar i');
  container.querySelectorAll('[data-card]').forEach((button) => {
    button.addEventListener('click', () => onPick?.(button.dataset.card, button));
  });
}

export function renderChips(container, chips, onRemove) {
  if (!container) return;
  container.innerHTML = chips.map((chip) => `
    <span class="chip${chip.accent ? ' accent' : ''}">${esc(chip.label)}
      <button type="button" data-kind="${esc(chip.kind)}" aria-label="Togli ${esc(chip.label)}">×</button>
    </span>`).join('');
  container.querySelectorAll('[data-kind]').forEach((button) => {
    button.addEventListener('click', () => onRemove?.(button.dataset.kind));
  });
}

export function buildRaw(deck) {
  const main = deck.main.map(([qty, name]) => `${qty} ${name}`).join('\n');
  const side = deck.side.map(([qty, name]) => `${qty} ${name}`).join('\n');
  return side ? `${main}\n\nSideboard\n${side}` : main;
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.append(area);
    area.select();
    const ok = document.execCommand('copy');
    area.remove();
    return ok;
  }
}

export function createDeckDialog() {
  let dialog = document.getElementById('deckModal');
  if (!dialog) {
    dialog = document.createElement('dialog');
    dialog.id = 'deckModal';
    dialog.className = 'deck-modal';
    dialog.setAttribute('aria-labelledby', 'deckModalTitle');
    dialog.innerHTML = `
      <div class="deck-modal-card">
        <header class="deck-modal-head">
          <div>
            <div class="dm-kicker"><span id="dmPos"></span><span>·</span><span id="dmTournament"></span></div>
            <h2 id="deckModalTitle"></h2>
            <p id="dmSub"></p>
          </div>
          <button class="icon-btn" type="button" data-close aria-label="Chiudi">×</button>
        </header>
        <div class="deck-modal-meta" id="dmMeta"></div>
        <div class="deck-modal-cols">
          <section class="deck-modal-col">
            <h3>Mainboard <span id="dmMainCount"></span></h3>
            <ol class="deck-list" id="dmMain"></ol>
          </section>
          <section class="deck-modal-col">
            <h3>Sideboard <span id="dmSideCount"></span></h3>
            <ol class="deck-list" id="dmSide"></ol>
          </section>
        </div>
        <footer class="deck-modal-foot">
          <button class="btn" type="button" data-copy>Copia lista</button>
          <span class="note">Mockup · dati reali META27</span>
        </footer>
      </div>`;
    document.body.append(dialog);
    dialog.querySelector('[data-close]').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
  }

  let current = null;
  const mainList = dialog.querySelector('#dmMain');
  const sideList = dialog.querySelector('#dmSide');
  const copyButton = dialog.querySelector('[data-copy]');

  const renderList = (target, cards) => {
    target.innerHTML = cards.map(([qty, name]) => `
      <li><span class="qty">${qty}</span><span class="cname">${esc(name)}</span></li>`).join('');
  };

  copyButton.onclick = async () => {
    if (!current) return;
    const ok = await copyText(buildRaw(current));
    copyButton.textContent = ok ? 'Copiato ✓' : 'Copia non riuscita';
    setTimeout(() => { copyButton.textContent = 'Copia lista'; }, 1600);
  };

  return {
    open(deck) {
      current = deck;
      dialog.querySelector('#dmPos').textContent = `${deck.position}° / ${deck.players}`;
      dialog.querySelector('#dmTournament').textContent = deck.tournament;
      dialog.querySelector('#deckModalTitle').textContent = `${deck.archetype} — ${deck.player}`;
      dialog.querySelector('#dmSub').textContent = `${formatDate(deck.date)} · ${deck.store} · ${deck.format || ''}`.replace(/ · $/, '');
      dialog.querySelector('#dmMeta').innerHTML = `
        <span class="pill accent">${esc(deck.record)}</span>
        <span class="pill">${num(deck.points)} punti</span>
        <span class="pill">${deck.main_count} main</span>
        <span class="pill">${deck.side_count} side</span>
        <span class="pill">${num(deck.players)} giocatori</span>`;
      dialog.querySelector('#dmMainCount').textContent = deck.main_count;
      dialog.querySelector('#dmSideCount').textContent = deck.side_count;
      renderList(mainList, deck.main);
      renderList(sideList, deck.side);
      copyButton.textContent = 'Copia lista';
      if (!dialog.open) dialog.showModal();
    },
  };
}

export function makeDeck(deck, format) {
  return { ...deck, format };
}
