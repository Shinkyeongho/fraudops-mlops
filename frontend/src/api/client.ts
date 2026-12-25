/** 관리자 API(/api)를 부르는 한 곳 / The single place that calls the admin API */
/** 화면이 받는 호출 함수. 세션 만료 처리는 App이 덧붙여 넘긴다 / The call injected into screens; App adds session handling */
export type Api = <T>(path: string, init?: RequestInit) => Promise<T>;

const DEFAULT_TIMEOUT_MS = 15000;
const NETWORK_ERROR = '서버에 연결할 수 없거나 응답 시간이 초과되었습니다. 다시 시도해 주세요.';
const UNKNOWN_ERROR = '서버 오류가 발생했습니다. 잠시 후 다시 시도해 주세요.';
const ERROR_TEXT: Record<number, string> = {
  401: '세션이 만료되었거나 로그인 정보가 올바르지 않습니다.',
  403: '이 작업을 수행할 권한이 없습니다.',
  404: '요청한 항목 또는 API를 찾을 수 없습니다.',
  409: '요청이 충돌했습니다. 기존 거래를 확인해 주세요.',
  422: '입력값을 확인해 주세요.',
  503: '서비스가 일시적으로 이용 불가합니다.',
};

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch('/api' + path, {
      ...init,
      signal: init.signal ?? AbortSignal.timeout(DEFAULT_TIMEOUT_MS),
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', ...init.headers },
    });
  } catch {
    throw new ApiError(0, NETWORK_ERROR);
  }
  if (!response.ok) throw new ApiError(response.status, ERROR_TEXT[response.status] || UNKNOWN_ERROR);
  if (response.status === 204) return undefined as T;
  if (!response.headers.get('content-type')?.includes('application/json'))
    throw new ApiError(502, 'API 응답 형식이 올바르지 않습니다. 백엔드 연동을 확인해 주세요.');
  return response.json();
}
