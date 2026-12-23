// velocita-avviso.mjs — Quando una pagina è diventata molto più lenta, e come dirlo.
//
// Le misure ballano da un giro all'altro, quindi si confronta con il valore di
// mezzo delle ultime settimane, e serve un salto grande. C'è anche un tetto che
// non dipende da prima: senza, un sito che rallenta un poco a settimana non
// farebbe mai scattare niente.
const WEEKS = 6;
const TIMES = 1.5;        // una volta e mezza il solito…
const AT_LEAST = 700;     // …e almeno 0,7 secondi in più
const CEILING = 4000;     // oltre, è lenta comunque
const SHIFT = 0.1;        // oltre, la pagina "salta" (la soglia di Google)

const middle = (values) => [...values].sort((a, b) => a - b)[values.length >> 1];
const seconds = (ms) => `${(ms / 1000).toFixed(1).replace('.', ',')} s`;

/** Il solito di una pagina: [si vede, completa, salti], o null se è la prima volta. */
export function usual(history, name) {
  const past = history.slice(-WEEKS).map((week) => week.pages[name]).filter(Boolean);
  return past.length ? [0, 1, 2].map((i) => middle(past.map((p) => p[i]))) : null;
}

/** Le pagine peggiorate parecchio, ognuna con la sua frase. */
export function slower(pages, history) {
  const out = [];
  for (const [name, [, filled, shift]] of Object.entries(pages)) {
    const before = usual(history, name);
    const jumped = before && filled > before[1] * TIMES && filled - before[1] > AT_LEAST;
    if (jumped || filled > CEILING) {
      out.push({ name, text: `${name} si completa in ${seconds(filled)}${before ? ` (di solito ${seconds(before[1])})` : ''}` });
    } else if (shift > SHIFT && !(before && before[2] > SHIFT)) {
      out.push({ name, text: `${name} si sposta mentre si riempie (${shift.toFixed(2).replace('.', ',')}, il limite è 0,10)` });
    }
  }
  return out;
}

export function message(found, { trial = false, commit = '' } = {}) {
  if (!found.length) return trial ? '🧪 Prova: la misura della velocità funziona, e il sito va come al solito.' : '';
  return `🐢 mull2five.it è più lento del solito, da un telefono con rete lenta: ${found.map((f) => f.text).join('; ')}.`
    + `${commit ? ` In produzione c'è ${commit.slice(0, 7)}.` : ''} Per rivederlo: .\\m2f velocita`;
}

/** Negli errori mai l'indirizzo, che contiene il token: finirebbe nel log, che è pubblico. */
export async function sendTelegram(text, { token, chat }) {
  let answer;
  try {
    answer = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: AbortSignal.timeout(20_000),
      body: JSON.stringify({ chat_id: chat, text, disable_web_page_preview: true }),
    });
  } catch (err) { throw new Error(`Telegram non raggiungibile: ${err.name}`); }
  if (!answer.ok) throw new Error(`Telegram ha rifiutato il messaggio: HTTP ${answer.status}`);
}
