// tocca.mjs — Chi usa i file cambiati, seguendo gli import. Lo lancia "m2f tocca".
import { execFileSync } from 'node:child_process';
import { readFileSync, readdirSync } from 'node:fs';
import { basename, join } from 'node:path';

const git = (...args) => execFileSync('git', ['-c', 'core.quotepath=off', ...args], { encoding: 'utf8' }).split('\n').filter(Boolean);
const since = process.argv[2];
const changed = [...new Set([...git('diff', '--name-only', since), ...git('ls-files', '--others', '--exclude-standard')])]
  .filter((file) => !file.startsWith('mockup di esempio/'));

// Da ogni file del sito a quelli che carica: import, script e fogli di stile.
const uses = {};
const read = (folder, ending) => readdirSync(folder).filter((f) => f.endsWith(ending)).map((f) => join(folder, f).replaceAll('\\', '/'));
for (const file of [...read('frontend', '.html'), ...read('frontend/js', '.js'), ...read('frontend', '.css')]) {
  const text = readFileSync(file, 'utf8');
  uses[file] = [...text.matchAll(/(?:from\s*|import\s*\(?\s*|@import\s*(?:url\()?|(?:src|href)=)["']([^"']+\.(?:js|css))["']/g)]
    .map((m) => basename(m[1]));
}
const usersOf = (name) => Object.keys(uses).filter((file) => uses[file].includes(name));
function reach(file) {
  const found = new Set();
  const todo = [file];
  while (todo.length) for (const user of usersOf(basename(todo.pop()))) if (!found.has(user)) { found.add(user); todo.push(user); }
  return [...found];
}
const short = (list, max = 12) => list.slice(0, max).join(', ') + (list.length > max ? ` e altri ${list.length - max}` : '');

const quiet = [];
const tools = [];
for (const file of changed.sort()) {
  if (/^(tests|docs|frontend\/tests|frontend\/e2e|frontend\/locales)\/|\.md$/.test(file)) { quiet.push(file); continue; }
  if (/^(scripts\/|m2f\.ps1|\.git)/.test(file)) { tools.push(file); continue; }
  console.log(`\n${file}`);
  if (/^frontend\/(js\/.*\.js|[^/]+\.css)$/.test(file)) {
    const all = reach(file);
    const pages = all.filter((f) => f.endsWith('.html')).map((f) => basename(f));
    console.log(`    pagine (${pages.length}): ${short(pages) || 'nessuna'}`);
    const direct = usersOf(basename(file)).filter((f) => f.endsWith('.js')).map((f) => basename(f));
    if (direct.length) console.log(`    lo usano: ${short(direct)}`);
  } else if (/^backend\/app\/.*\.py$/.test(file)) {
    const module = file.slice(0, -3).split('/');
    const name = module.pop();
    const pattern = `from ${module.join('\\.')}(\\.${name} import|\\s+import .*\\b${name}\\b)`;
    let users = [];
    try { users = git('grep', '-lE', pattern, '--', 'backend'); } catch { /* git grep esce con 1 quando non trova niente */ }
    console.log(`    lo usano: ${short(users.map((f) => f.replace('backend/app/', ''))) || 'solo l\'avvio'}`);
    if (file.includes('/routers/')) console.log('    rotte: chi le chiama si cerca con git grep "/indirizzo" in frontend/js e android/');
  } else if (/^frontend\/[^/]+\.html$/.test(file)) console.log('    è la pagina stessa');
  else if (file.startsWith('android/')) console.log('    app Android: serve una versione nuova su Google Play');
  else if (file.startsWith('migrations/')) console.log('    database: al prossimo deploy la applica prepara_database.py');
}
if (quiet.length) console.log(`\nTest, documenti e traduzioni (${quiet.length}): ${short(quiet)}`);
if (tools.length) console.log(`\nStrumenti, non il sito (${tools.length}): ${short(tools)}`);
if (!changed.length) console.log('Nessuna modifica.');
