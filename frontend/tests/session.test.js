/**
 * session.test.js — Il modulo della sessione: token, chiamate all'API e rinnovo.
 *
 * I token qui sono finti (la firma non conta: la verifica la fa il server),
 * fetch è sostituita da una spia.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  apiRequest, askLogout, clearToken, decodeToken, errorText, finishGoogleLogin, getSession, getToken,
  refreshSession, requireSession, safeNext, setToken, syncRole, tellLanguage, watchAccount,
  TOKEN_KEY,
} from '../js/session.js';
import { actingAs, setActing } from '../js/acting.js';
import { ready } from '../js/i18n.js';

/* Un token con le rivendicazioni date: intestazione finta, firma finta. */
function fakeToken(claims) {
  const body = btoa(JSON.stringify(claims)).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  return `header.${body}.signature`;
}

const now = () => Math.floor(Date.now() / 1000);

function response(status, body = {}) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  };
}

beforeEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe('il token', () => {
  it('si legge e si decodifica', () => {
    expect(getToken()).toBe(null);
    setToken(fakeToken({ sub: '7', email: 'a@b.it', exp: now() + 100 }));
    expect(decodeToken().email).toBe('a@b.it');
    expect(getSession().sub).toBe('7');
    clearToken();
    expect(getSession()).toBe(null);
  });

  it('scaduto non è una sessione', () => {
    setToken(fakeToken({ sub: '7', exp: now() - 10 }));
    expect(decodeToken()).not.toBe(null);
    expect(getSession()).toBe(null);
  });

  it('rotto non rompe la pagina', () => {
    setToken('non-e-un-token');
    expect(decodeToken()).toBe(null);
    expect(getSession()).toBe(null);
  });
});

describe('gli errori del server', () => {
  it('sono una frase o la lista dei campi non validi', () => {
    expect(errorText('Torneo non trovato')).toBe('Torneo non trovato');
    expect(errorText([{ msg: 'campo obbligatorio' }, { msg: 'troppo lungo' }]))
      .toBe('campo obbligatorio · troppo lungo');
    expect(errorText(undefined, 'Errore')).toBe('Errore');
  });

  it('con un nome o un numero dentro si traducono, nomi delle caselle compresi', async () => {
    await ready('en');
    expect(errorText('…', '', [{ label: '', text: 'A torneo avviato non si cambiano: {campi}', params: { campi: 'Capienza, Gioco' } }]))
      .toBe("Once the tournament has started these can't change: Capacity, Game");
    expect(errorText('…', '', [{ label: '', text: 'Al massimo {n} profili per account', params: { n: '5' } }]))
      .toBe('At most 5 profiles per account');
    await ready('it');
  });
});

describe('apiRequest', () => {
  it('manda il token e restituisce il JSON', async () => {
    setToken(fakeToken({ sub: '1', exp: now() + 100 }));
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, { id: 3 }));
    const data = await apiRequest('/tournaments/3');
    expect(data).toEqual({ id: 3 });
    const [url, opts] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/tournaments/3');
    expect(opts.headers.Authorization).toMatch(/^Bearer /);
  });

  it('senza sessione non manda intestazioni di accesso', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(204));
    expect(await apiRequest('/tournaments')).toBe(null);
    expect(fetchMock.mock.calls[0][1].headers.Authorization).toBe(undefined);
  });

  it("porta con sé lo stato dell'errore", async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(409, { detail: 'Email già registrata' }));
    await expect(apiRequest('/auth/register', { method: 'POST' })).rejects.toMatchObject({
      message: 'Email già registrata', status: 409,
    });
  });

  it('con requireLogin un 401 chiude la sessione', async () => {
    setToken(fakeToken({ sub: '1', exp: now() + 100 }));
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(401, { detail: 'scaduto' }));
    await expect(apiRequest('/auth/me', { requireLogin: true })).rejects.toThrow();
    expect(getToken()).toBe(null);
  });

  it('senza requireLogin un 401 è solo un errore', async () => {
    setToken(fakeToken({ sub: '1', exp: now() + 100 }));
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(401, { detail: 'scaduto' }));
    await expect(apiRequest('/tournaments/1/my-registration')).rejects.toThrow();
    expect(getToken()).not.toBe(null);
  });
});

describe('il rinnovo del token', () => {
  it('non chiede niente a un token appena emesso', async () => {
    setToken(fakeToken({ sub: '1', iat: now(), exp: now() + 3600 }));
    const fetchMock = vi.spyOn(globalThis, 'fetch');
    expect(await refreshSession()).toBe(false);
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('dopo mezza giornata ne chiede uno nuovo', async () => {
    const old = fakeToken({ sub: '1', iat: now() - 13 * 3600, exp: now() + 3600 });
    setToken(old);
    const fresh = fakeToken({ sub: '1', iat: now(), exp: now() + 86400 });
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, { access_token: fresh }));
    expect(await refreshSession()).toBe(true);
    expect(getToken()).toBe(fresh);
  });

  it('se il server rifiuta il token, la sessione si chiude', async () => {
    setToken(fakeToken({ sub: '1', iat: now() - 13 * 3600, exp: now() + 3600 }));
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(401));
    expect(await refreshSession()).toBe(false);
    expect(getToken()).toBe(null);
  });
});

describe('syncRole', () => {
  const withRole = (role) => fakeToken({ sub: '1', role, iat: now(), exp: now() + 3600 });

  it('chi è stato abilitato a organizzare prende il ruolo nuovo, anche col token fresco', async () => {
    setToken(withRole('player'));
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, { access_token: withRole('organizer') }));
    expect(await syncRole()).toBe(true);
    expect(getSession().role).toBe('organizer');
  });

  it('se il ruolo è lo stesso, o il server non risponde, la pagina non si ricarica', async () => {
    setToken(withRole('player'));
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, { access_token: withRole('player') }));
    expect(await syncRole()).toBe(false);
    fetchMock.mockRejectedValue(new TypeError('offline'));
    expect(await syncRole()).toBe(false);
    expect(getSession().role).toBe('player');
  });
});

describe("quando l'account cambia", () => {
  const token = (sub) => fakeToken({ sub, iat: now(), exp: now() + 3600 });
  const otherTab = () => window.dispatchEvent(new StorageEvent('storage', { key: TOKEN_KEY }));
  let reload;
  let stop;
  afterEach(() => stop?.());
  beforeEach(() => {
    reload = vi.fn();
    document.documentElement.style.visibility = '';
    vi.spyOn(window, 'location', 'get').mockReturnValue({ reload, pathname: '/organizer.html', search: '' });
  });

  it("in un'altra scheda, la pagina si nasconde e si ricarica", () => {
    setToken(token('1'));
    stop = watchAccount();
    setToken(token('2'));
    otherTab();
    expect(reload).toHaveBeenCalled();
    expect(document.documentElement.style.visibility).toBe('hidden');
  });

  it('anche se si esce soltanto, o se la pagina torna dal tasto Indietro', () => {
    setToken(token('3'));
    stop = watchAccount();
    clearToken();
    window.dispatchEvent(new PageTransitionEvent('pageshow', { persisted: true }));
    expect(reload).toHaveBeenCalled();
  });

  it('un token rinnovato dello stesso account non tocca niente', () => {
    setToken(token('4'));
    stop = watchAccount();
    setToken(fakeToken({ sub: '4', iat: now() + 5, exp: now() + 9000 }));
    otherTab();
    setToken(fakeToken({ sub: '4', iat: now() - 9000, exp: now() - 1 }));   // scaduto: è sempre lui
    document.dispatchEvent(new Event('visibilitychange'));
    expect(reload).not.toHaveBeenCalled();
    expect(document.documentElement.style.visibility).toBe('');
  });

  it('uscendo si smette di agire per un profilo', () => {
    setToken(token('5'));
    setActing({ id: 9, name: 'Figlio' });
    clearToken();
    expect(actingAs()).toBe(null);
  });

  it('un rinnovo che arriva tardi non rimette dentro chi è uscito', async () => {
    setToken(fakeToken({ sub: '6', iat: now() - 13 * 3600, exp: now() + 3600 }));
    vi.spyOn(globalThis, 'fetch').mockImplementation(async () => {
      setToken(token('7'));   // intanto è entrato un altro
      return response(200, { access_token: token('6') });
    });
    expect(await refreshSession()).toBe(false);
    expect(decodeToken().sub).toBe('7');
  });
});

describe('le pagine riservate', () => {
  it('senza sessione mandano al login e fermano lo script', () => {
    const replace = vi.fn();
    vi.spyOn(window, 'location', 'get').mockReturnValue({
      replace, pathname: '/organizer.html', search: '',
    });

    // Deve interrompersi qui: `location.replace` avvia la navigazione ma non
    // ferma il modulo, e chi chiama usa subito `session.role` o `session.email`.
    expect(() => requireSession()).toThrow();
    expect(replace).toHaveBeenCalledOnce();
    expect(replace.mock.calls[0][0]).toContain('login.html');
    expect(replace.mock.calls[0][0]).toContain('next=organizer.html');
  });

  it('con una sessione valida la restituiscono', () => {
    setToken(fakeToken({ sub: '7', email: 'a@b.it', role: 'organizer', exp: now() + 3600 }));
    expect(requireSession().email).toBe('a@b.it');
  });
});

describe('Esci', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('chiede conferma, e chi annulla resta dentro', () => {
    setToken(fakeToken({ sub: '7', exp: now() + 100 }));
    const ask = vi.fn(() => false);
    vi.stubGlobal('confirm', ask);
    askLogout('index.html');
    expect(ask).toHaveBeenCalledOnce();
    expect(getToken()).not.toBe(null);
    expect(location.replace).not.toHaveBeenCalled();
  });

  it('chi conferma esce e torna alla pagina indicata', () => {
    setToken(fakeToken({ sub: '7', exp: now() + 100 }));
    vi.stubGlobal('confirm', () => true);
    askLogout('index.html');
    expect(getToken()).toBe(null);
    expect(location.replace).toHaveBeenCalledWith('index.html');
  });
});

describe('safeNext', () => {
  it('tiene le pagine di questo sito', () => {
    expect(safeNext('event.html?id=3')).toBe('event.html?id=3');
    expect(safeNext('my-registrations.html')).toBe('my-registrations.html');
  });

  it('accetta la barra davanti che mandano le pagine (location.pathname)', () => {
    // "Accedi per iscriverti" e il QR dell'iscrizione: senza, si finiva su "Le mie iscrizioni".
    expect(safeNext('/event.html?id=3&iscriviti=1')).toBe('event.html?id=3&iscriviti=1');
  });

  it('non segue altri siti né javascript:', () => {
    for (const next of ['https://altrove.example', '//altrove.example', '///altrove.example',
      '/\\altrove.example', 'javascript:alert(1)', '/javascript:alert(1)', '']) {
      expect(safeNext(next, 'fallback.html')).toBe('fallback.html');
    }
  });
});

describe('la lingua delle email', () => {
  const enter = (sub) => setToken(fakeToken({ sub, iat: now(), exp: now() + 3600 }));

  it('si dice al server una volta sola per account', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(204));
    await tellLanguage();
    expect(fetchMock).not.toHaveBeenCalled();   // da visitatore non c'è niente da dire
    enter('7');
    await tellLanguage();
    await tellLanguage();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, options] = fetchMock.mock.calls[0];
    expect([url, options.method, options.body]).toEqual(['/api/auth/me/language', 'PUT', '{"language":"it"}']);
    enter('8');
    await tellLanguage();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('se il server non risponde si riprova alla pagina dopo', async () => {
    const fetchMock = vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('offline'));
    enter('7');
    await tellLanguage();
    await tellLanguage();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

describe('ritorno da Google', () => {
  it('salva il token quando si entra', async () => {
    const token = fakeToken({ sub: '4', email: 'g@b.it', exp: now() + 3600 });
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, { access_token: token }));
    await finishGoogleLogin();
    expect(getToken()).toBe(token);
  });

  it('senza token lascia la sessione com\'è: la registrazione è da completare', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValue(response(200, {
      access_token: null, signup_email: 'nuovo@b.it', signup_name: 'Nuovo',
    }));
    const result = await finishGoogleLogin();
    expect(result.signup_email).toBe('nuovo@b.it');
    expect(getToken()).toBe(null);
  });
});
