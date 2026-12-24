/**
 * collaudo-report.mjs — Dagli esiti di "m2f collaudo" a un foglio che si legge.
 *   node collaudo-report.mjs <cartella degli esiti> <file .md da scrivere>
 */
import fs from 'node:fs';
import path from 'node:path';

const [dir, target] = process.argv.slice(2);
const read = (name) => { try { return JSON.parse(fs.readFileSync(path.join(dir, name), 'utf8').replace(/^\uFEFF/, '')); } catch { return null; } };
const plain = (s) => String(s || '').replace(/\u001b\[[\d;]*[A-Za-z]/g, '');
const unxml = (s) => s.replace(/&#10;|&#xA;/gi, '\n').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');

/** Ogni gruppo: quante passate, quali fallite e con che parole. */
const groups = [];
const shaky = [];
const group = (name) => { const g = { name, passed: 0, skipped: 0, failed: [] }; groups.push(g); return g; };

for (const [kind, title] of [['sqlite', 'Server, su SQLite'], ['postgres', 'Server, su PostgreSQL']]) {
  const files = fs.readdirSync(dir).filter((f) => f.startsWith(`${kind}-`) && f.endsWith('.xml'));
  if (!files.length) continue;
  const g = group(title);
  // Quelle rifatte da sole (suite.sh): conta la seconda volta.
  const again = files.filter((f) => f.includes('.bis.')).map((f) => fs.readFileSync(path.join(dir, f), 'utf8')).join('');
  const recovered = (attrs) => new RegExp(`<testcase [^>]*${attrs.match(/classname="[^"]*" name="[^"]*"/)?.[0].replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}[^>]*/>`).test(again);
  for (const file of files.filter((f) => !f.includes('.bis.'))) {
    for (const [, attrs, , body = ''] of fs.readFileSync(path.join(dir, file), 'utf8').matchAll(/<testcase ([^>]*?)(\/>|>([\s\S]*?)<\/testcase>)/g)) {
      const at = (key) => unxml(attrs.match(new RegExp(`(?:^| )${key}="([^"]*)"`))?.[1] || '');
      const bad = body.match(/<(failure|error) message="([^"]*)"/);
      if (bad && again && recovered(attrs)) { g.passed += 1; shaky.push(`${at('classname').replace(/^tests\./, '')} › ${at('name')}`); }
      else if (bad) g.failed.push({ name: `${at('classname').replace(/^tests\./, '')} › ${at('name')}`, why: unxml(bad[2]) });
      else if (/<skipped/.test(body)) g.skipped += 1;
      else g.passed += 1;
    }
  }
}
const site = read('sito.json');
if (site) {
  const g = group('Sito, funzioni una per una');
  for (const file of site.testResults) for (const t of file.assertionResults) {
    if (t.status === 'passed') g.passed += 1;
    else if (t.status === 'failed') g.failed.push({ name: `${path.basename(file.name)} › ${t.fullName}`, why: plain(t.failureMessages?.[0]) });
    else g.skipped += 1;
  }
}
for (const [file, title] of [['browser.json', 'Browser, tutto il sito'], ['e2e.json', 'Browser, le prove della CI']]) {
  const data = read(file);
  if (!data) continue;
  const g = group(title);
  const walk = (suite) => {
    (suite.suites || []).forEach(walk);
    for (const spec of suite.specs || []) {
      const last = spec.tests[0].results.at(-1);
      if (last?.status === 'passed') { g.passed += 1; if (spec.tests[0].results.length > 1) shaky.push(`${spec.file} › ${spec.title}`); }
      else if (!last || last.status === 'skipped') g.skipped += 1;
      else g.failed.push({ name: `${spec.file} › ${spec.title}`, why: plain(last.error?.message || last.status) });
    }
  };
  data.suites.forEach(walk);
}

/** Le righe che contano di un errore: quelle in più rispetto a quello che si aspettava, o la prima. */
function reasons(why) {
  const extra = why.split('\n').filter((line) => /^\+ {2,}\S/.test(line)).map((line) => line.replace(/^\+\s+"?|",?$/g, ''));
  if (extra.length) return extra;
  const lines = why.split('\n').map((line) => line.trim()).filter(Boolean);
  return [lines.slice(0, 4).join(' · ')];
}

const run = read('giro.json') || { parts: [], skipped: [] };
const total = (key) => groups.reduce((sum, g) => sum + (Array.isArray(g[key]) ? g[key].length : g[key]), 0);
const out = [`# Collaudo del ${new Date().toLocaleString('it-IT', { dateStyle: 'long', timeStyle: 'short' })}`, '',
  `Commit \`${run.commit}\`${run.changed ? `, con ${run.changed} file non ancora salvati` : ''} · ${run.minutes} minuti · **${total('passed')} passate, ${total('failed')} fallite**, ${total('skipped')} saltate.`, '',
  '| Gruppo | Passate | Fallite | Saltate |', '|---|---:|---:|---:|', ...groups.map((g) => `| ${g.name} | ${g.passed} | ${g.failed.length} | ${g.skipped} |`), ''];
const others = run.parts.filter((p) => ['ruff', 'eslint', 'app', 'online'].includes(p.name));
if (others.length) out.push(others.map((p) => `${p.name}: ${p.code === 0 ? 'a posto' : '**non va** (il log è nella cartella degli esiti)'}`).join(' · '), '');
if (run.skipped.length) out.push(`Non provato: ${run.skipped.join('; ')}.`, '');

const seen = { routes: {}, all: new Set(), lines: {}, total: {} };
for (const file of fs.readdirSync(dir).filter((f) => f.endsWith('.routes.json'))) {
  const data = read(file);
  data.all.forEach((r) => seen.all.add(r));
  for (const [r, codes] of Object.entries(data.routes)) for (const c of Object.keys(codes)) (seen.routes[r.replace(/^(\w+) \/api/, '$1 ')] ??= new Set()).add(c);
  for (const [f, lines] of Object.entries(data.lines)) lines.forEach((n) => (seen.lines[f] ??= new Set()).add(n));
  Object.assign(seen.total, data.total);
}
if (seen.all.size) {
  const codes = (r) => [...(seen.routes[r.replace(/^(\w+) \/api/, '$1 ')] || [])];
  const never = [...seen.all].filter((r) => !codes(r).length);
  const onlyNo = [...seen.all].filter((r) => codes(r).length && !codes(r).some((c) => c.startsWith('2') || c.startsWith('3')));
  const lines = Object.entries(seen.total).map(([f, all]) => [f, all.length, all.filter((n) => !seen.lines[f]?.has(n)).length]);
  const [sum, missing] = [1, 2].map((i) => lines.reduce((n, l) => n + l[i], 0));
  out.push('## Quanto è coperto', '', `- **Rotte dell'API:** ${seen.all.size - never.length} su ${seen.all.size} chiamate almeno una volta.${never.length ? ` Mai: ${never.join(', ')}.` : ''}`);
  if (onlyNo.length) out.push(`- **Provate solo quando dicono di no:** ${onlyNo.join(', ')}.`);
  out.push(`- **Righe del server:** ${(100 * (1 - missing / sum)).toFixed(1)}%. Le meno coperte: ${lines.filter((l) => l[1] > 40).sort((a, b) => b[2] - a[2]).slice(0, 5).map((l) => `${l[0]} (${l[2]} righe)`).join(', ')}.`);
  const js = read('copertura/coverage-summary.json');
  if (js) out.push(`- **Righe del sito, senza browser:** ${js.total.lines.pct}%. Il resto lo provano le prove nel browser, che non si contano in righe.`);
  out.push('');
}

if (shaky.length) out.push('## Passate solo la seconda volta', '', 'Di solito è il computer carico; se capita sempre alla stessa, va guardata.', '', ...shaky.map((name) => `- \`${name}\``), '');
out.push('## Cosa fallisce', '');
if (!total('failed')) out.push('Niente.');
for (const g of groups.filter((x) => x.failed.length)) {
  // Lo stesso motivo in venti pagine è un guasto solo.
  const causes = new Map();
  for (const f of g.failed) for (const why of reasons(f.why)) causes.set(why, [...(causes.get(why) || []), f.name]);
  out.push(`### ${g.name}: ${g.failed.length} prove, ${causes.size} motivi`, '');
  for (const [why, where] of [...causes].sort((a, b) => b[1].length - a[1].length)) {
    out.push(`- ${why.slice(0, 500)}`, ...[...new Set(where)].slice(0, 6).map((name) => `  - \`${name}\``));
    if (new Set(where).size > 6) out.push(`  - e altre ${new Set(where).size - 6}`);
  }
  out.push('');
}
fs.writeFileSync(target, `${out.join('\n')}\n`);
console.log(`  ${total('passed')} passate, ${total('failed')} fallite, ${total('skipped')} saltate`);
