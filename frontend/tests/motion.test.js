/**
 * motion.test.js — sul telefono una finestra si chiude trascinandola giù dalla
 * maniglia: non da un pulsante, non per un tiro corto, non scorrendo il contenuto.
 */
import { beforeEach, expect, it, vi } from 'vitest';
import { celebrate, mountMotion } from '../js/motion.js';

let phone = true;
window.matchMedia = (query) => ({ matches: query.includes('max-width') ? phone : false });
mountMotion();

let dialog;
const touch = (type, y, target = dialog) => {
  const event = new Event(type, { bubbles: true, cancelable: true });
  event.touches = type === 'touchend' ? [] : [{ clientY: y }];
  target.dispatchEvent(event);
};
const pull = (from, to, target) => {
  touch('touchstart', from, target);
  touch('touchmove', to, target);
  touch('touchend', to, target);
};

beforeEach(() => {
  phone = true;
  document.body.innerHTML = '<dialog open><button>×</button><p>Testo</p></dialog>';
  dialog = document.querySelector('dialog');
  dialog.requestClose = vi.fn();   // jsdom non ce l'ha
});

it('tirata giù oltre la soglia si chiude, e gli stili del dito spariscono', () => {
  pull(20, 200);
  expect(dialog.requestClose).toHaveBeenCalledOnce();
  expect(dialog.style.translate).toBe('');
});

it('segue il dito, e per un tiro corto torna su', () => {
  touch('touchstart', 20);
  touch('touchmove', 80);
  expect(dialog.style.translate).toBe('0 60px');
  touch('touchend', 80);
  expect(dialog.requestClose).not.toHaveBeenCalled();
  expect(dialog.style.translate).toBe('');
});

it('non parte dal contenuto, da un pulsante, o su uno schermo largo', () => {
  pull(300, 600);
  pull(20, 200, dialog.querySelector('button'));
  phone = false;
  pull(20, 200);
  expect(dialog.requestClose).not.toHaveBeenCalled();
});

it('la festa senza un elemento, o senza animazioni nel browser, non fa niente', () => {
  expect(() => celebrate(null)).not.toThrow();
  celebrate(dialog);
  expect(document.querySelectorAll('.spark')).toHaveLength(0);
});
