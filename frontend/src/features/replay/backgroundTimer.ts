// 이 탭이 뒤로 가도(대시보드 탭을 보고 있어도) 보내기가 멈추지 않게 Worker 안의 타이머를 씀
// Browsers throttle timers in background tabs; a worker timer keeps the feed going while the dashboard tab is in front
let worker: Worker | null = null,
  seq = 0;
const waits = new Map<number, () => void>();
/** ms 뒤에 fn을 부른다. 돌려받은 함수를 부르면 취소 / Call fn after ms; returns cancel */
export function later(fn: () => void, ms: number) {
  if (!worker) {
    worker = new Worker(
      URL.createObjectURL(
        new Blob(['onmessage=e=>setTimeout(()=>postMessage(e.data[0]),e.data[1])'], { type: 'text/javascript' }),
      ),
    );
    worker.onmessage = e => {
      const f = waits.get(e.data);
      waits.delete(e.data);
      f?.();
    };
  }
  const id = ++seq;
  waits.set(id, fn);
  worker.postMessage([id, ms]);
  return () => {
    waits.delete(id);
  };
}
