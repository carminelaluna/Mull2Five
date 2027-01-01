/**
 * organizer-eventlink.test.js — Il file degli iscritti che il negozio carica su EventLink:
 * una colonna, l'email Wizards o il nome, nessun doppione.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
const downloadText = vi.hoisted(() => vi.fn());
vi.mock('../js/organizer-common.js', () => ({
  apiFetch, downloadText, $: (selector) => document.querySelector(selector),
}));

import { eventLinkRows, openEventLinkDialog } from '../js/organizer-eventlink.js';

let id = 0;
const player = (display_name, wizards_account = '', more = {}) => ({ id: ++id, player: { display_name }, wizards_account, ...more });
const lines = (...players) => eventLinkRows(players).map((r) => r.line);
const $ = (selector) => document.querySelector(selector);
const settle = () => new Promise((resolve) => { setTimeout(resolve); });

describe('le righe del file', () => {
  it("l'email Wizards se c'è, altrimenti il nome", () => {
    expect(lines(player('Nicolò', ' nicolo@example.com '), player('Giulia'), player('Ada', '5801234567'), player('Bruno', 'Bruno#12345')))
      .toEqual(['nicolo@example.com', 'Giulia', 'Ada', 'Bruno']);
    expect(eventLinkRows([player('Ada', '5801234567')])[0].email).toBe('');
  });

  it("chi aspetta in lista e chi si è ritirato resta fuori", () => {
    expect(lines(player('Ada'), player('Bruno', '', { waitlisted: true }), player('Carla', '', { dropped: true }))).toEqual(['Ada']);
  });

  it('EventLink rifiuta i doppioni: la seconda email va col nome, i nomi uguali prendono un numero', () => {
    expect(lines(player('Ada', 'x@example.com'), player('Bruno', 'X@example.com'), player('Bruno (2)'), player('bruno')))
      .toEqual(['x@example.com', 'Bruno', 'Bruno (2)', 'bruno (3)']);
  });

  it('un nome resta una colonna sola, e non diventa una formula', () => {
    expect(lines(player('Rossi, Mario "Red"'), player('=1+1'), player('a\r\nb'))).toEqual(['Rossi Mario Red', '1+1', 'a b']);
  });
});

describe('la finestra', () => {
  beforeEach(() => {
    apiFetch.mockReset();
    downloadText.mockReset();
    document.body.innerHTML = '<dialog id="boDialog"></dialog><div id="toast"></div>';
    $('#boDialog').showModal = vi.fn();
  });

  it("dice chi è senza email, lo lascia correggere e poi scarica", async () => {
    apiFetch.mockResolvedValue({});
    const giulia = player('Giulia');
    openEventLinkDialog({ id: 3 }, [player('Ada', 'ada@example.com'), giulia], 'eventlink-prova.csv');
    expect($('#elCount').textContent).toBe("Con l'email Wizards: 1. Solo col nome: 1.");
    const first = $('[data-el]');   // chi manca sta in cima
    expect(first.textContent).toContain('Giulia');
    first.querySelector('input').value = 'giulia@example.com';
    first.querySelector('form').requestSubmit();
    await settle();
    expect(apiFetch.mock.calls[0][0]).toBe(`/tournaments/3/registrations/${giulia.id}/publisher-id`);
    expect(JSON.parse(apiFetch.mock.calls[0][1].body)).toEqual({ publisher_id: 'giulia@example.com' });
    expect($('#elCount').textContent).toBe("Con l'email Wizards: 2. Solo col nome: 0.");
    $('#elGo').click();
    expect(downloadText).toHaveBeenCalledWith('eventlink-prova.csv', 'ada@example.com\r\ngiulia@example.com\r\n');
  });

  it('se il salvataggio non riesce il conto non cambia', async () => {
    apiFetch.mockRejectedValue(new Error('Rete assente'));
    openEventLinkDialog({ id: 3 }, [player('Giulia')], 'x.csv');
    $('[data-el] input').value = 'giulia@example.com';
    $('[data-el] form').requestSubmit();
    await settle();
    expect($('#elCount').textContent).toContain('Solo col nome: 1');
  });

  it('senza iscritti non si scarica un file vuoto', () => {
    openEventLinkDialog({ id: 3 }, [], 'x.csv');
    expect($('#elGo').disabled).toBe(true);
  });
});
