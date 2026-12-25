/** 숫자와 시각을 글자로 바꾸는 한 곳 / Number and time formatting */
export const count = (value: number) => value.toLocaleString('en-US');
/** 달러 단위로 반올림 / Rounded to whole dollars: $1,234 */
export const dollars = (value: number) => '$' + count(Math.round(value));
/** 센트까지 표시 / With cents: $1,234.50 */
export const cents = (value: number) => value.toLocaleString('en-US', { style: 'currency', currency: 'USD' });
/** 비율(0~1)을 %로 / Ratio to percent */
export const percent = (ratio: number, digits = 1) => (100 * ratio).toFixed(digits) + '%';

export const dateTime = (iso: string | null) =>
  iso
    ? new Intl.DateTimeFormat('ko-KR', { timeZone: 'Asia/Seoul', dateStyle: 'short', timeStyle: 'medium' }).format(
        new Date(iso),
      )
    : '—';
export const clock = (at: Date) => at.toLocaleTimeString('ko-KR');
