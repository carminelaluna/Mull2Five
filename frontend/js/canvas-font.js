/**
 * canvas-font.js — Il font del sito nelle immagini da condividere.
 *
 * Una pagina si ridisegna quando il font arriva, un canvas no: chi disegna aspetta `canvasFontReady`.
 */
export const CANVAS_FONT = 'Archivo, system-ui, sans-serif';

/** Un file solo per tutti i pesi. Se non arriva, l'immagine si fa col font del dispositivo. */
export const canvasFontReady = () => document.fonts?.load(`16px ${CANVAS_FONT}`).catch(() => {});
