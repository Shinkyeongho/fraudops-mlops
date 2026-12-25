/**
 * 폴더끼리 쓰는 방향이 한쪽인지 확인한다: 시작점 → console → features → shared · data → api
 * import 문만 읽으므로 빌드하지 않아도 된다.
 */
import assert from 'node:assert/strict';
import { readdirSync, readFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import ts from 'typescript';

const src = fileURLToPath(new URL('../src', import.meta.url));
const START = ['main.tsx', 'vite-env.d.ts'];
/** 각 폴더가 쓸 수 있는 다른 폴더. 새 폴더는 여기에 적어야 시험이 통과한다. */
const MAY_USE = {
  '(시작점)': ['console', 'features', 'shared', 'api', 'styles'],
  console: ['features', 'shared', 'api', 'data'],
  features: ['shared', 'api', 'data'],
  shared: [],
  api: [],
  data: ['api'],
  styles: [],
};

const files = readdirSync(src, { recursive: true, withFileTypes: true })
  .filter(entry => entry.isFile())
  .map(entry => relative(src, join(entry.parentPath, entry.name)));
const sources = files.filter(file => /\.tsx?$/.test(file));
const text = file => readFileSync(join(src, file), 'utf8');

/** 이 파일이 쓰는 src 안의 다른 파일 */
function uses(file) {
  return ts
    .preProcessFile(text(file))
    .importedFiles.map(({ fileName }) => fileName.replace(/\?raw$/, ''))
    .filter(name => name.startsWith('.'))
    .map(name => join(dirname(file), name))
    .map(path => files.find(known => [path, `${path}.ts`, `${path}.tsx`].includes(known)) ?? path);
}
const graph = Object.fromEntries(sources.map(file => [file, uses(file)]));
const folder = file => (file.includes('/') ? file.split('/')[0] : '(시작점)');

/** 처음 만나는 순환. 없으면 빈 배열 */
function circle(next) {
  const done = new Set();
  const visit = (name, trail) => {
    if (trail.includes(name)) return [...trail.slice(trail.indexOf(name)), name];
    if (done.has(name)) return [];
    for (const used of next[name] ?? []) {
      const found = visit(used, [...trail, name]);
      if (found.length) return found;
    }
    done.add(name);
    return [];
  };
  return Object.keys(next).reduce((found, name) => (found.length ? found : visit(name, [])), []);
}

test('폴더는 정해진 방향으로만 쓴다', () => {
  const wrong = Object.entries(graph).flatMap(([file, used]) =>
    used
      .filter(other => folder(other) !== folder(file) && !MAY_USE[folder(file)]?.includes(folder(other)))
      .map(other => `${file} → ${other}`),
  );
  assert.deepEqual(wrong, []);
});

test('서로 부르는 파일이 없다', () => assert.deepEqual(circle(graph), []));

test('기능 폴더끼리도 한 방향으로만 쓴다', () => {
  const feature = file => file.split('/').slice(0, 2).join('/');
  const features = {};
  for (const [file, used] of Object.entries(graph).filter(([file]) => folder(file) === 'features'))
    features[feature(file)] = [
      ...(features[feature(file)] ?? []),
      ...used.map(feature).filter(name => name.startsWith('features/') && name !== feature(file)),
    ];
  assert.deepEqual(circle(features), []);
});

test('쓰이지 않는 파일이 없다', () => {
  const used = new Set([...START, ...Object.values(graph).flat()]);
  assert.deepEqual(
    files.filter(file => !used.has(file)),
    [],
  );
});

test('다른 파일이 쓰지 않는 export가 없다', () => {
  const words = Object.fromEntries(sources.map(file => [file, new Set(text(file).match(/[\w$]+/g))]));
  const unused = sources.flatMap(file =>
    [...text(file).matchAll(/^export (?:async )?(?:function|const|class|type) ([\w$]+)/gm)]
      .map(match => match[1])
      .filter(name => !sources.some(other => other !== file && words[other].has(name)))
      .map(name => `${file}: ${name}`),
  );
  assert.deepEqual(unused, []);
});
