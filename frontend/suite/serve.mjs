/**
 * serve.mjs — Il sito compilato (la cartella data) e davanti l'API, come online.
 *   node suite/serve.mjs <cartella> <porta> <porta dell'API>
 */
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';

const [dir, port, api] = process.argv.slice(2);
const TYPES = {
  html: 'text/html; charset=utf-8', js: 'text/javascript', css: 'text/css', json: 'application/json', svg: 'image/svg+xml',
  png: 'image/png', webp: 'image/webp', woff2: 'font/woff2', webmanifest: 'application/manifest+json', ico: 'image/x-icon',
};

http.createServer((req, res) => {
  const url = req.url.split('?')[0];
  if (/^\/(api\/|health|robots\.txt|sitemap\.xml)/.test(url)) {
    const forward = http.request({ host: '127.0.0.1', port: api, path: req.url, method: req.method, headers: req.headers },
      (answer) => { res.writeHead(answer.statusCode, answer.headers); answer.pipe(res); });
    forward.on('error', () => { res.writeHead(502); res.end(); });
    req.pipe(forward);
    return;
  }
  const file = path.join(dir, path.normalize(url === '/' ? '/index.html' : decodeURIComponent(url)));
  fs.readFile(file, (err, body) => {
    if (err) {
      res.writeHead(404, { 'content-type': TYPES.html });
      res.end(fs.readFileSync(path.join(dir, '404.html')));
      return;
    }
    res.writeHead(200, { 'content-type': TYPES[file.split('.').pop()] || 'application/octet-stream' });
    res.end(body);
  });
}).listen(+port, '127.0.0.1');
