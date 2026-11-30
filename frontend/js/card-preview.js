/**
 * card-preview.js — L'immagine della carta che segue il puntatore.
 *
 * Basta che l'elemento sotto il mouse abbia `data-image` e corrisponda al
 * selettore: l'anteprima compare accanto al puntatore, dal lato dove c'è posto.
 * La usano l'editor delle liste (decks.js) e il Metagame dell'archivio
 * (decklists.js). Al tocco, sul telefono, il browser simula lo stesso mouseover.
 */
const WIDTH = 244;     // come .card-preview in app.css
const HEIGHT = 340;
const GAP = 24;

export function bindCardPreview(selector) {
  const box = document.createElement('div');
  box.className = 'card-preview';
  box.hidden = true;
  box.innerHTML = '<img alt="" />';
  document.body.append(box);
  const img = box.querySelector('img');
  document.addEventListener('mouseover', (e) => {
    const target = e.target.closest?.(selector);
    if (!target?.dataset.image) { box.hidden = true; return; }
    if (img.getAttribute('src') !== target.dataset.image) img.src = target.dataset.image;
    img.alt = target.textContent.trim();
    box.hidden = false;
  });
  document.addEventListener('mousemove', (e) => {
    if (box.hidden) return;
    const x = e.clientX + GAP + WIDTH > innerWidth ? e.clientX - WIDTH - GAP : e.clientX + GAP;
    const y = Math.min(Math.max(8, e.clientY - HEIGHT / 2), innerHeight - HEIGHT - 8);
    box.style.left = `${Math.max(8, x)}px`;
    box.style.top = `${y}px`;
  });
  return box;
}
