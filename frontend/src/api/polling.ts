/**
 * 조회를 바로 한 번 하고, 끝난 뒤 정해진 시간이 지나면 다시 한다. 돌려받은 함수를 부르면 멈춘다.
 * Run now, then again after each run has finished plus a delay. Returns the stop function.
 * - 앞 조회가 끝나야 다음 시간을 재므로 느린 서버에 요청이 쌓이지 않는다.
 * - 화면이 사라지면 signal이 취소된다. 늦게 온 응답은 signal.aborted로 확인해 버린다.
 */
export function startPolling(task: (signal: AbortSignal) => Promise<void>, delayMs: number) {
  const controller = new AbortController();
  const { signal } = controller;
  let timer: ReturnType<typeof setTimeout>;
  async function loop() {
    try {
      await task(signal);
    } finally {
      if (!signal.aborted) timer = setTimeout(loop, delayMs);
    }
  }
  void loop();
  return () => {
    controller.abort();
    clearTimeout(timer);
  };
}

/** 화면이 사라지거나 정해진 시간이 지나면 요청을 취소한다 / Cancel on unmount or after a timeout */
export const withTimeout = (signal: AbortSignal, timeoutMs: number) =>
  AbortSignal.any([signal, AbortSignal.timeout(timeoutMs)]);
