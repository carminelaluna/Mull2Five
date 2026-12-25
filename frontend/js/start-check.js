/**
 * start-check.js — Prima di "Avvia": chi resterebbe fuori, e perché.
 *
 * Il torneo parte con chi è a posto, e gli altri restavano a casa senza che
 * nessuno lo dicesse: con 4 iscritti e 2 paganti si giocava in 2. E prima del
 * giorno in calendario un tocco per sbaglio lo faceva partire, avvisando tutti.
 * Lo usano la Regia e il back-office.
 */
import { t as tr } from './i18n.js';
import { dayText, daysTo } from './when.js';

const REASONS = {
  'non ha pagato': () => tr('Non hanno pagato: {nomi}'),
  'non ha fatto il check-in': () => tr('Senza check-in: {nomi}'),
  'senza lista valida': () => tr('Senza una lista valida: {nomi}'),
};

/** Vero se si può avviare: è il giorno giusto e nessuno resta fuori, o chi organizza ha detto che va bene. */
export async function confirmStart(apiFetch, tournamentId, startsOn) {
  const check = await apiFetch(`/tournaments/${tournamentId}/start-check`);
  // In meno di due non si parte: il server lo rifiuta, e dice cosa manca.
  if (!check || check.playing < 2) return true;
  const parts = [];
  if (startsOn && daysTo(startsOn) > 0) {
    parts.push(tr("Il torneo è in calendario per {giorno}. Se lo avvii adesso, gli iscritti ricevono subito l'avviso.",
      { giorno: dayText(startsOn, { long: true }) }));
  }
  if (check.left_out?.length) {
    const lines = check.left_out.map(({ reason, names }) =>
      (REASONS[reason]?.() || `${reason}: {nomi}`).replace('{nomi}', names.join(', ')));
    parts.push(tr('Si parte in {n}. Questi iscritti restano fuori:', { n: check.playing }), lines.join('\n'));
  }
  return !parts.length || window.confirm([...parts, tr('Avviare lo stesso?')].join('\n\n'));
}
