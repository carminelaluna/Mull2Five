import { afterEach, beforeEach, describe, it, expect, vi } from 'vitest';
import { pushRowHtml } from '../js/inbox.js';
import { disablePush, enablePush, isIosTab, pushStatus, syncPush, urlBase64ToUint8Array } from '../js/push.js';
import { logout, PUSH_KEY, TOKEN_KEY } from '../js/session.js';

describe('push — urlBase64ToUint8Array', () => {
  it('decodifica base64url in Uint8Array della lunghezza attesa', () => {
    // "hello" in base64 standard = "aGVsbG8="; in base64url senza padding = "aGVsbG8"
    const out = urlBase64ToUint8Array('aGVsbG8');
    expect(out).toBeInstanceOf(Uint8Array);
    expect([...out]).toEqual([...'hello'].map((c) => c.charCodeAt(0)));
  });

  it('gestisce i caratteri base64url - e _ (al posto di + e /)', () => {
    // Byte che in base64 standard producono + e / → in base64url diventano - e _
    const bytes = [0xfb, 0xff, 0xbf];           // base64 standard: "+/+/" → url: "-_-_"
    const b64url = btoa(String.fromCharCode(...bytes))
      .replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
    expect(b64url).toContain('-');
    expect(b64url).toContain('_');
    const out = urlBase64ToUint8Array(b64url);
    expect([...out]).toEqual(bytes);
  });
});

/* ── Un browser finto: il permesso, il service worker e il server ── */
const IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 18_5 like Mac OS X) Version/18.5 Mobile/15E148 Safari/604.1';
const token = (claims) => `x.${btoa(JSON.stringify({ exp: Date.now() / 1000 + 3600, ...claims }))}.x`;
let steps; let subscription; let enabled;

function login(claims) { localStorage.setItem(TOKEN_KEY, token(claims)); }

beforeEach(() => {
  steps = []; subscription = null; enabled = true;
  const made = {
    endpoint: 'https://web.push.apple.com/abc',
    toJSON: () => ({ keys: { p256dh: 'p', auth: 'a' } }),
    unsubscribe: async () => { steps.push('browser spento'); subscription = null; },
  };
  const registration = { pushManager: {
    getSubscription: async () => subscription,
    subscribe: async () => { steps.push('iscritto'); subscription = made; return made; },
  } };
  vi.stubGlobal('navigator', { userAgent: 'Chrome', serviceWorker: {
    register: async () => { steps.push('registrato'); return registration; },
    getRegistration: async () => registration,
    ready: Promise.resolve(registration),
  } });
  vi.stubGlobal('PushManager', class {});
  vi.stubGlobal('Notification', { permission: 'default', requestPermission: async () => {
    steps.push('permesso');
    Notification.permission = 'granted';
    return 'granted';
  } });
  vi.stubGlobal('fetch', async (url, opts = {}) => {
    steps.push(`${url}${opts.body ? ` ${opts.headers.Authorization ? 'con sessione' : 'senza sessione'}` : ''}`);
    return { ok: true, json: async () => ({ enabled, public_key: 'aGVsbG8' }) };
  });
});
afterEach(() => vi.unstubAllGlobals());

describe('push — accendere e spegnere', () => {
  it('chiede il permesso prima di ogni attesa, come vuole Safari', async () => {
    login({ sub: '1', tv: 0 });
    expect(await enablePush()).toBe(true);
    expect(steps).toEqual(['permesso', '/api/push/vapid-key', 'registrato', 'iscritto', '/api/push/subscribe con sessione']);
    expect(await pushStatus()).toBe('subscribed');
  });

  it('ridice al server chi è e che sessione ha solo se è cambiato qualcosa, o dopo un giorno', async () => {
    login({ sub: '1', tv: 0 });
    await enablePush();
    const told = async (now) => { steps = []; await syncPush(now); return steps.some((s) => s.includes('subscribe')); };
    expect(await told()).toBe(false);
    expect(await told(Date.now() + 25 * 3600 * 1000)).toBe(true);
    login({ sub: '2', tv: 0 });
    expect(await told()).toBe(true);
    login({ sub: '2', tv: 1 });
    expect(await told()).toBe(true);
    expect(await told()).toBe(false);
  });

  it('chi non le ha accese non registra niente', async () => {
    login({ sub: '1', tv: 0 });
    Notification.permission = 'granted';
    await syncPush();
    expect(steps).toEqual([]);
  });

  it("uscendo dall'account si spengono, finché la sessione c'è ancora", async () => {
    login({ sub: '1', tv: 0 });
    await enablePush();
    steps = [];
    await logout('login.html');
    expect(steps).toEqual(['/api/push/unsubscribe con sessione', 'browser spento']);
    expect([localStorage.getItem(PUSH_KEY), localStorage.getItem(TOKEN_KEY)]).toEqual([null, null]);
  });

  it('senza rete il browser smette lo stesso', async () => {
    login({ sub: '1', tv: 0 });
    await enablePush();
    vi.stubGlobal('fetch', async () => { throw new TypeError('offline'); });
    await disablePush();
    expect(subscription).toBeNull();
  });
});

describe('push — iPhone', () => {
  it("in Safari prima serve l'icona in Home; dall'icona no", async () => {
    expect(isIosTab({ userAgent: IPHONE })).toBe(true);
    expect(isIosTab({ userAgent: IPHONE, standalone: true })).toBe(false);
    expect(isIosTab({ userAgent: 'Macintosh', platform: 'MacIntel', maxTouchPoints: 5 })).toBe(true);   // iPad
    expect(isIosTab({ userAgent: 'Macintosh', platform: 'MacIntel', maxTouchPoints: 0 })).toBe(false);
    navigator.userAgent = IPHONE;
    expect(await pushStatus()).toBe('install');
    enabled = false;
    expect(await pushStatus()).toBe('disabled');
  });

  it('la riga nella campanella dice cosa si può fare', () => {
    expect(pushRowHtml('install')).toContain('href="/iphone.html"');
    expect(pushRowHtml('default')).toContain('<button');
    expect(pushRowHtml('denied')).not.toContain('<button');
    expect(pushRowHtml('unsupported') + pushRowHtml('disabled')).toBe('');
  });
});
