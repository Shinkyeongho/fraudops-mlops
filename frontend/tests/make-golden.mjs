/** 비교 기준을 만든다: node tests/make-golden.mjs <빌드한 화면 폴더> */
import { writeFileSync } from 'node:fs';
import { record, summary } from './recorder.mjs';
import scenarios from './scenarios.mjs';

const result = summary(await record(process.argv[2], scenarios));
writeFileSync(new URL('golden/original-screens.json', import.meta.url), JSON.stringify(result, null, 1) + '\n');
console.log(`${Object.keys(result).length}가지 순서, ${Object.values(result).flat().length}단계`);
