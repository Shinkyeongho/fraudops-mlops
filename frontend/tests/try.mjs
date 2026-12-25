import { writeFileSync, mkdirSync } from 'node:fs';
import { record } from './recorder.mjs';
import scenarios from './scenarios.mjs';
const [dist, out, only, shots] = process.argv.slice(2);
if (shots) mkdirSync(shots, { recursive: true });
const started = Date.now();
const result = await record(
  dist,
  scenarios.filter(s => !only || only === '-' || s.name.includes(only)),
  {
    shot:
      shots &&
      ((page, name) =>
        page.screenshot({ path: `${shots}/${name.replaceAll('/', '_')}.png`, fullPage: true, animations: 'disabled' })),
  },
);
writeFileSync(out, JSON.stringify(result, null, 1));
let steps = 0;
for (const [name, list] of Object.entries(result))
  for (const step of list) {
    steps++;
    if (step.errors.length) console.log(name, '|', step.name, step.errors);
  }
console.log(Object.keys(result).length, 'scenarios', steps, 'steps', (Date.now() - started) / 1000, 's');
