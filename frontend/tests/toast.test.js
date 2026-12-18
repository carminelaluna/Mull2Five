/**
 * toast.test.js — L'avviso in basso esce davanti a tutto, anche a una finestra
 * aperta: dietro, "Nome e data obbligatori" non si leggeva e il pulsante
 * "Crea evento" sembrava rotto.
 */
import { describe, it, expect, vi, afterEach } from 'vitest';
import { toast } from '../js/catalog.js';

/** Un #toast finto che segna in che ordine viene chiamato. */
function fakeToast({ popovers = true } = {}) {
  const calls = [];
  let open = false;
  const el = {
    classList: {
      add: (c) => calls.push(`+${c}`), remove: (c) => calls.push(`-${c}`),
      // "ok" (la conferma col segno verde) si segna a parte, per non cambiare l'ordine.
      toggle: (c, on) => { el.flags[c] = on; },
    },
    flags: {},
    set textContent(text) { calls.push(text); },
  };
  if (popovers) {
    el.matches = () => open;
    el.showPopover = () => { open = true; calls.push('apre'); };
    el.hidePopover = () => { open = false; calls.push('chiude'); };
  }
  vi.stubGlobal('document', { querySelector: () => el });
  return { el, calls };
}

describe('avviso in basso', () => {
  afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

  it('si apre sopra le finestre, e prima di scrivere il testo', () => {
    vi.useFakeTimers();
    const { el, calls } = fakeToast();
    toast('Nome e data obbligatori.');
    expect(el.popover).toBe('manual');
    expect(calls).toEqual(['apre', 'Nome e data obbligatori.', '+show']);
  });

  it('un secondo avviso torna davanti alla finestra aperta nel frattempo', () => {
    vi.useFakeTimers();
    const { calls } = fakeToast();
    toast('uno');
    calls.length = 0;
    toast('due');
    expect(calls).toEqual(['chiude', 'apre', 'due', '+show']);
    vi.advanceTimersByTime(3200);
    expect(calls.at(-1)).toBe('-show');
  });

  it('un browser vecchio lo mostra come prima', () => {
    vi.useFakeTimers();
    const { calls } = fakeToast({ popovers: false });
    toast('ciao');
    expect(calls).toEqual(['ciao', '+show']);
  });

  it('una conferma col ✓ in fondo ha il segno verde, e il ✓ non si ripete nel testo', () => {
    vi.useFakeTimers();
    const { el, calls } = fakeToast();
    toast('Aggiornato ✓');
    expect(el.flags.ok).toBe(true);
    expect(calls).toContain('Aggiornato');
    toast('Nome e data obbligatori.');
    expect(el.flags.ok).toBe(false);
  });
});
