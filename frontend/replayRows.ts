/**
 * 개발 서버 전용: IEEE-CIS 원본 CSV에서 131~161일차 거래를 필요한 만큼만 잘라 줌
 * Dev-server only: serves IEEE-CIS rows for days 131-161 in small slices, so the browser never loads the whole file.
 * - GET /replay-rows?offset=0&limit=50 → { total, fraud, items: [{ source_id, day, amount, label, features }] }
 * - &only=fraud 이면 같은 기간의 실제 사기 거래만 (시연용 사기 섞기) / only=fraud → real fraud rows of the same period
 * - 처음 요청 때 파일을 한 번 훑어 해당 구간 행의 위치(byte)만 기억. 행 내용은 요청 때마다 그 위치만 읽음
 * - 원본 파일: ../ieee-fraud-detection/train_transaction.csv (깃에 없음, 각자 PC에 있어야 함)
 */
import { createReadStream, existsSync, openSync, readSync } from 'node:fs';
import { resolve } from 'node:path';
import type { Plugin } from 'vite';

const FILE = resolve(__dirname, '../ieee-fraud-detection/train_transaction.csv');
const LO = 131 * 86400,
  HI = 162 * 86400;
type Index = { header: string[]; rows: [number, number][]; fraudRows: [number, number][]; fraud: number };
let index: Promise<Index> | null = null;

function build(): Promise<Index> {
  return new Promise((done, fail) => {
    const rows: [number, number][] = [],
      fraudRows: [number, number][] = [];
    let header: string[] = [],
      fraud = 0,
      pos = 0,
      carry = Buffer.alloc(0),
      carryStart = 0;
    const line = (buf: Buffer, start: number) => {
      const text = buf.toString('utf8').replace(/\r$/, '');
      if (!header.length) {
        header = text.replace(/^﻿/, '').split(',');
        return;
      }
      const a = text.indexOf(','),
        b = text.indexOf(',', a + 1),
        c = text.indexOf(',', b + 1);
      const dt = Number(text.slice(b + 1, c));
      if (dt >= LO && dt < HI) {
        rows.push([start, buf.length]);
        if (text.slice(a + 1, b) === '1') {
          fraud++;
          fraudRows.push([start, buf.length]);
        }
      }
    };
    createReadStream(FILE)
      .on('data', (chunk: Buffer) => {
        const data = carry.length ? Buffer.concat([carry, chunk]) : chunk;
        const base = carry.length ? carryStart : pos;
        let from = 0,
          nl;
        while ((nl = data.indexOf(10, from)) !== -1) {
          line(data.subarray(from, nl), base + from);
          from = nl + 1;
        }
        carry = Buffer.from(data.subarray(from));
        carryStart = base + from;
        pos += chunk.length;
      })
      .on('end', () => {
        if (carry.length) line(carry, carryStart);
        done({ header, rows, fraudRows, fraud });
      })
      .on('error', fail);
  });
}

function parse(header: string[], text: string) {
  const v = text.replace(/\r$/, '').split(','),
    features: Record<string, string | number | null> = {};
  header.forEach((k, i) => {
    if (['TransactionID', 'TransactionAmt', 'isFraud', 'label_status'].includes(k)) return;
    const x = v[i] ?? '';
    features[k] = x === '' ? null : Number.isFinite(Number(x)) ? Number(x) : x;
  });
  const col = (k: string) => v[header.indexOf(k)];
  return {
    source_id: Number(col('TransactionID')),
    day: Math.floor(Number(col('TransactionDT')) / 86400),
    amount: Number(col('TransactionAmt')),
    label: Number(col('isFraud')),
    features,
  };
}

export function replayRows(): Plugin {
  return {
    name: 'fraudops-replay-rows',
    configureServer(server) {
      server.middlewares.use('/replay-rows', async (req, res) => {
        res.setHeader('Content-Type', 'application/json; charset=utf-8');
        if (!existsSync(FILE)) {
          res.statusCode = 404;
          res.end(JSON.stringify({ detail: '원본 CSV가 없습니다: ieee-fraud-detection/train_transaction.csv' }));
          return;
        }
        try {
          index ??= build();
          const ix = await index,
            { header, fraud } = ix;
          const q = new URL(req.url || '', 'http://x').searchParams;
          const rows = q.get('only') === 'fraud' ? ix.fraudRows : ix.rows;
          const offset = Math.max(0, Number(q.get('offset')) || 0),
            limit = Math.min(200, Math.max(1, Number(q.get('limit')) || 50));
          const fd = openSync(FILE, 'r');
          const items = rows.slice(offset, offset + limit).map(([start, len]) => {
            const buf = Buffer.alloc(len);
            readSync(fd, buf, 0, len, start);
            return parse(header, buf.toString('utf8'));
          });
          res.end(JSON.stringify({ total: rows.length, fraud, items }));
        } catch (e) {
          index = null;
          res.statusCode = 500;
          res.end(JSON.stringify({ detail: (e as Error).message }));
        }
      });
    },
  };
}
