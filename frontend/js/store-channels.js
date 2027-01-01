/**
 * store-channels.js — I link con cui un negozio sa da dove arriva la gente (`&da=instagram`).
 *
 * Il canale resta nell'indirizzo, dalla pagina del negozio al torneo e oltre l'accesso, fino
 * all'iscrizione: nel browser non si salva niente. L'elenco è quello di services/store_channels.py.
 */
import { t as tr } from './i18n.js';

export const CHANNELS = ['instagram', 'facebook', 'whatsapp', 'telegram', 'discord', 'tiktok', 'email', 'sito', 'volantino'];

export const channelLabel = (channel) => ({
  instagram: 'Instagram', facebook: 'Facebook', whatsapp: 'WhatsApp', telegram: 'Telegram', discord: 'Discord',
  tiktok: 'TikTok', email: 'Email', sito: tr('Il tuo sito'), volantino: tr('Volantino o locandina'),
}[channel]);

/** Il canale scritto nell'indirizzo della pagina, o "" se manca o non è dei nostri. */
export function arrivedFrom(search = location.search) {
  const channel = new URLSearchParams(search).get('da');
  return CHANNELS.includes(channel) ? channel : '';
}

/** `link`, che ha già i suoi parametri, con il canale in fondo. */
export const withChannel = (link, channel) => (channel ? `${link}&da=${channel}` : link);
