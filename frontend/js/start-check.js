/**
 * start-check.js — Prima di "Avvia": chi resterebbe fuori, e perché.
 *
 * Il torneo parte con chi è a posto, e gli altri restavano a casa senza che
 * nessuno lo dicesse: con 4 iscritti e 2 paganti si giocava in 2. Lo usano la
 * Regia e il back-office.
 */
import { t as tr } from './i18n.js';

const REASONS = {
  'non ha pagato': () => tr('Non hanno pagato: {nomi}'),
  'non ha fatto il check-in': () => tr('Senza check-in: {nomi}'),
  'senza lista valida': () => tr('Senza una lista valida: {nomi}'),
};

/** Vero se si può avviare: nessuno resta fuori, o chi organizza ha detto che va bene. */
export async function confirmStart(apiFetch, tournamentId) {
  const check = await apiFetch(`/tournaments/${tournamentId}/start-check`);
  // In meno di due non si parte: il server lo rifiuta, e dice cosa manca.
  if (!check?.left_out?.length || check.playing < 2) return true;
  const lines = check.left_out.map(({ reason, names }) =>
    (REASONS[reason]?.() || `${reason}: {nomi}`).replace('{nomi}', names.join(', ')));
  return window.confirm([
    tr('Si parte in {n}. Questi iscritti restano fuori:', { n: check.playing }),
    lines.join('\n'),
    tr('Avviare lo stesso?'),
  ].join('\n\n'));
}
