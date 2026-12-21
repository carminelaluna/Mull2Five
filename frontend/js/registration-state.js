/**
 * registration-state.js — "Le mie iscrizioni": quali tornei mostrare, in che ordine,
 * e la riga del check-in. Separato dalla pagina, che senza un accesso non parte.
 */
import { esc } from './escape.js';
import { t as tr } from './i18n.js';
import { daysTo } from './when.js';

/** I tornei ancora da giocare: quello in corso, poi dal più vicino. I conclusi stanno
    nello storico, sotto: caricarne qui turni e classifiche voleva dire decine di
    richieste prima di vedere il torneo di domani. Un torneo annullato resta fino al
    suo giorno, così chi doveva venire lo sa; chi si è ritirato sta in fondo. */
export function upcomingFirst(rows, now = new Date()) {
  const rank = ({ tournament: t, reg }) => (reg.dropped ? 2 : t.status === 'running' ? 0 : 1);
  const when = ({ tournament: t }) => `${t.starts_on}T${t.start_time || ''}`;
  return rows
    .filter(({ tournament: t }) => t.status !== 'completed' && (t.status !== 'cancelled' || daysTo(t.starts_on, now) >= 0))
    .sort((a, b) => rank(a) - rank(b) || when(a).localeCompare(when(b)));
}

/** Il check-in: il pulsante se l'organizzatore lascia farlo da soli, sennò dove si fa. */
export function checkInRow(t, reg) {
  const active = ['published', 'running'].includes(t.status) && !reg.dropped && !reg.waitlisted;
  if (!active || !(t.check_in_required || t.self_check_in_enabled)) return '';
  const body = reg.checked_in ? `<span class="badge ok">${esc(tr('Fatto ✓'))}</span>`
    : t.self_check_in_enabled
      ? `<button class="primary" data-action="check-in" data-tournament-id="${t.id}" type="button">${esc(tr('Fai il check-in'))}</button>`
      : `<span class="badge">${esc(tr('Si fa al banco, quando arrivi'))}</span>`;
  return `<div class="reg-row"><span class="reg-label">${esc(tr('Check-in'))}</span><span class="reg-row-body">${body}</span></div>`;
}
