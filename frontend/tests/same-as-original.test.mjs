/**
 * 지금 화면이 리팩토링 전 화면과 같은지 확인한다. 먼저 `npm run build`로 dist를 만든다.
 * - 비교 기준: 팀 최종 코드(fce59f1)를 빌드해 같은 순서로 눌러 본 기록 golden/original-screens.json
 * - 글자와 요청은 그대로, HTML은 해시로 비교한다. 화면을 일부러 바꿨으면 기록을 새로 만든다:
 *   node tests/make-golden.mjs dist
 */
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import { record, summary } from './recorder.mjs';
import scenarios from './scenarios.mjs';

const here = path => fileURLToPath(new URL(path, import.meta.url));
const original = JSON.parse(readFileSync(here('golden/original-screens.json'), 'utf8'));
const now = summary(await record(here('../dist'), scenarios));

test('시나리오가 기록과 같은 순서다', () => assert.deepEqual(Object.keys(now), Object.keys(original)));
for (const [name, steps] of Object.entries(original)) {
  test(name, () => {
    assert.deepEqual(
      now[name].map(step => step.name),
      steps.map(step => step.name),
    );
    steps.forEach((step, i) => assert.deepEqual(now[name][i], step, `${name} / ${step.name}`));
  });
}
