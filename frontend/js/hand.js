/**
 * hand.js — Le carte della home: una aperta, le altre girate di lato.
 *
 * Le carte chiuse dicono il loro nome e un numero; toccandole si aprono e l'altra
 * si chiude. Sul telefono stanno una sotto l'altra. Le carte che non sono per chi
 * guarda (il back-office a chi non organizza) hanno `hidden` e non contano.
 */
const STACKED = '(max-width: 960px)';   // la stessa misura di home.css

export function mountHand(hand) {
  const small = window.matchMedia(STACKED);
  const cards = () => [...hand.children].filter((card) => !card.hidden);

  /* Il contenuto è largo da subito quanto la carta aperta: aprendola si scopre,
     non si stira. */
  function measure() {
    const shown = cards();
    hand.dataset.count = shown.length;
    if (small.matches) { hand.style.removeProperty('--open'); return; }
    const closed = parseFloat(getComputedStyle(shown[0]).flexBasis) || 0;
    const gap = parseFloat(getComputedStyle(hand).columnGap) || 0;
    hand.style.setProperty('--open', `${hand.clientWidth - (shown.length - 1) * (closed + gap)}px`);
  }

  let chosen = false;      // chi guarda ha già scelto una carta: la pagina non gliela cambia
  const isOpen = (card) => card.classList.contains('on');

  function open(card, { focus = false } = {}) {
    if (!card || card.hidden) return;
    for (const other of hand.children) {
      other.classList.toggle('on', other === card);
      other.querySelector('.hand-tab').setAttribute('aria-expanded', String(other === card));
    }
    if (!focus) return;
    chosen = true;
    history.replaceState(null, '', `#carta-${card.id}`);
    const title = card.querySelector('h2');
    title.tabIndex = -1;
    title.focus({ preventScroll: true });
    bringIntoView(card);
  }

  /* Sul telefono, chiudendosi quella sopra, la carta aperta può finire fuori dallo
     schermo: la si riporta sotto l'intestazione, che resta ferma in alto. */
  function bringIntoView(card) {
    const under = (document.querySelector('.public-header')?.getBoundingClientRect().bottom || 0) + 12;
    const top = card.getBoundingClientRect().top;
    if (top >= under && top < window.innerHeight * (small.matches ? 0.5 : 0.6)) return;
    const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollBy({ top: top - under, behavior: calm ? 'auto' : 'smooth' });
  }

  hand.addEventListener('click', (e) => {
    const tab = e.target.closest('.hand-tab');
    if (tab) open(tab.parentElement, { focus: true });
  });
  // Frecce fra una carta e l'altra, partendo dal nome o dalla frase di una carta.
  hand.addEventListener('keydown', (e) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (!step || !e.target.matches('h2, .hand-tab')) return;
    const shown = cards();
    const next = shown[shown.findIndex(isOpen) + step];
    if (!next) return;
    e.preventDefault();
    open(next, { focus: true });
  });
  window.addEventListener('resize', measure);
  measure();

  return {
    measure,
    /** Apre una carta quando arrivano i dati, se nel frattempo nessuno ha scelto. */
    suggest(id) { if (!chosen) open(document.getElementById(id)); },
  };
}

/** La carta chiesta dall'indirizzo: index.html#carta-metagame. */
export const cardFromHash = (hash) => /^#carta-([a-z]+)$/.exec(hash || '')?.[1] || '';
