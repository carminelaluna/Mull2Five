/**
 * organizer-fields.test.js — Le domande all'iscrizione non si cancellano per sbaglio.
 *
 * Se il caricamento falliva la pagina mostrava un elenco vuoto, e "Salva le
 * domande" lo salvava: sparivano le domande, con le risposte già date.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiFetch = vi.hoisted(() => vi.fn());
vi.mock('../js/organizer-common.js', () => ({ apiFetch }));

import { renderFieldsEditor } from '../js/organizer-fields.js';

const FIELDS = [
  { id: 7, label: 'Allergie', kind: 'text', options: [], required: false },
  { id: 8, label: 'Taglia', kind: 'choice', options: ['S', 'M'], required: true },
];
const calls = (method) => apiFetch.mock.calls.filter(([, options]) => options?.method === method);
const click = async (box, selector) => {
  box.querySelector(selector).click();
  await vi.waitFor(() => {});
};
let box;

beforeEach(() => {
  apiFetch.mockReset();
  document.body.innerHTML = '<div id="box"></div>';
  box = document.querySelector('#box');
});

describe("domande all'iscrizione", () => {
  it('se non si caricano lo dice, e non c\'è niente da salvare', async () => {
    apiFetch.mockRejectedValueOnce(new Error('rete assente')).mockResolvedValue(FIELDS);
    await renderFieldsEditor(box, 3);
    expect(box.textContent).toContain('Le domande non si sono caricate: rete assente');
    expect(box.querySelector('#fSave')).toBeNull();

    await click(box, '#fRetry');
    await vi.waitFor(() => expect(box.querySelectorAll('.field-row')).toHaveLength(2));
    expect(calls('PUT')).toHaveLength(0);
  });

  it('quella tolta si conferma, e si dice al server quale', async () => {
    apiFetch.mockImplementation(async (path, options) => (options ? [FIELDS[1]] : FIELDS));
    await renderFieldsEditor(box, 3);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true);
    await click(box, '[data-remove]');
    await click(box, '#fSave');
    expect(calls('PUT')).toHaveLength(0);

    await click(box, '#fSave');
    const [[path, options]] = calls('PUT');
    expect(path).toBe('/tournaments/3/fields?removed=7');
    expect(JSON.parse(options.body).map((f) => f.id)).toEqual([8]);
    confirm.mockRestore();
  });

  it('una domanda svuotata è una domanda tolta: prima spariva senza chiedere', async () => {
    apiFetch.mockImplementation(async () => FIELDS);
    await renderFieldsEditor(box, 3);
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    const label = box.querySelector('[data-k="label"]');
    label.value = '  ';
    label.dispatchEvent(new Event('input'));
    await click(box, '#fSave');
    expect(confirm).toHaveBeenCalledTimes(1);
    expect(calls('PUT')).toHaveLength(0);
    confirm.mockRestore();
  });
});
