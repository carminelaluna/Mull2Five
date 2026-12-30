/**
 * payment-options.js — Se su questo sito si paga anche online o solo al banco.
 *
 * Con i pagamenti online spenti (ONLINE_PAYMENTS_ENABLED, GET /api/payments/options)
 * le caselle Stripe e PayPal del back-office spariscono (app.css, `.pay-online`):
 * il server non le salverebbe comunque, e una casella che non fa niente confonde.
 * Lo stesso per PayPal da solo, e per la carta se il negozio non ha collegato
 * Stripe (`data-cards`, da `myStore`): lì compare come si fa.
 */
import { apiRequest } from './session.js';

if (typeof document !== 'undefined') {
  apiRequest('/payments/options')
    .then((options) => {
      const page = document.documentElement.dataset;
      page.onlinePayments = options?.online === false ? 'off' : 'on';
      if (options?.paypal === false) page.paypal = 'off';
    })
    .catch(() => {});   // senza risposta restano visibili: decide comunque il server
}
