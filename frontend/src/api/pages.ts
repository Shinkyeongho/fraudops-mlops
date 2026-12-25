/** 다음 쪽을 이어 붙인다. 같은 번호가 다시 오면 새 값으로 바꾼다 / Append a page; a repeated id keeps the newer value */
export function mergeById<T>(before: T[], next: T[], id: (item: T) => number): T[] {
  return [...new Map([...before, ...next].map(item => [id(item), item])).values()];
}
