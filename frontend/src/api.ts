import { ref } from 'vue'

export interface User {
  id: number
  username: string
  first_name: string
  last_name: string
}
export interface Category {
  id: number
  name: string
}
export interface Author {
  id: number
  full_name: string
  birth_year: number
  categories: Category[]
}
export interface Book {
  id: number
  title: string
  description: string
  author_id: number
  category_id: number
  publication_year: number
  open_library_id?: string | null
  cover_url?: string | null
  average_rating?: number | null
}
export interface Review {
  id: number
  user_id: number
  book_id: number
  rating: number
  text: string
}
export interface BookDetail extends Book {
  reviews: Review[]
}
export type ReadingStatus = 'not_started' | 'reading' | 'completed'
export interface Favorite {
  id: number
  user_id: number
  book_id: number
  reading_status: ReadingStatus
  book: Book
}
export interface Recommendation extends Book {
  author_name: string
  score: number
  relevance: number
  reasons: string[]
}
interface Tokens {
  access_token: string
  refresh_token: string
}

const sessionKey = 'pereplet.session'
function storedTokens(): Tokens | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(sessionKey) ?? 'null')
    return typeof saved?.access_token === 'string' &&
      typeof saved?.refresh_token === 'string'
      ? saved
      : null
  } catch {
    return null
  }
}
let tokens = storedTokens()
let refreshing: Promise<void> | null = null
export const user = ref<User | null>(null)
export const sessionUnavailable = ref(false)
let restoring: Promise<void> | null = null

function saveTokens(value: Tokens | null) {
  tokens = value
  if (value) sessionStorage.setItem(sessionKey, JSON.stringify(value))
  else sessionStorage.removeItem(sessionKey)
}

export function logout() {
  saveTokens(null)
  user.value = null
  sessionUnavailable.value = false
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
    public retryAfter: number | null = null,
    public localBookId: number | null = null,
    public invalidToken = false,
  ) {
    super(message)
  }
}

export function readableError(reason: unknown): string {
  return reason instanceof ApiError
    ? reason.message
    : 'Не удалось связаться с библиотекой. Попробуйте ещё раз.'
}

export function jsonBody(method: string, body: unknown): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

async function send<T>(
  path: string,
  opts: RequestInit,
  token?: string,
): Promise<T> {
  const headers = new Headers(opts.headers)
  if (token) headers.set('Authorization', 'Bearer ' + token)
  const target = path.startsWith('/open-library/') ? path : '/api' + path
  const response = await fetch(target, { ...opts, headers })
  if (!response.ok) {
    const messages: Record<number, string> = {
      401: 'Проверьте логин и пароль или войдите снова.',
      403: 'У вас нет доступа к этой записи.',
      404: 'Запись не найдена.',
      409: 'Запись уже существует или связана с другими записями каталога.',
      422: 'Проверьте значения полей и попробуйте ещё раз.',
    }
    const error = await response.json().catch(() => null)
    const detail =
      typeof error?.detail === 'string' && /[А-Яа-яЁё]/.test(error.detail)
        ? error.detail
        : undefined
    const wait = response.headers.get('Retry-After')
    const card = response.headers
      .get('Location')
      ?.match(/^\/api\/books\/([1-9]\d*)$/)
    throw new ApiError(
      response.status,
      detail ??
        messages[response.status] ??
        'Ошибка сервера. Попробуйте ещё раз.',
      wait && /^\d+$/.test(wait) ? Number(wait) : null,
      card ? Number(card[1]) : null,
      response.headers.get('WWW-Authenticate')?.includes('error="invalid_token"') ?? false,
    )
  }
  return response.status === 204
    ? (undefined as T)
    : ((await response.json()) as T)
}

async function refresh(previous: Tokens) {
  try {
    const next = await send<Tokens>(
      '/auth/refresh',
      jsonBody('POST', { refresh_token: previous.refresh_token }),
    )
    if (tokens === previous) saveTokens(next)
  } catch (reason) {
    if (
      reason instanceof ApiError &&
      reason.status === 401 &&
      tokens === previous
    )
      logout()
    throw reason
  }
}

export async function request<T = void>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const previous = tokens
  const reader = user.value
  try {
    return await send<T>(path, options, previous?.access_token)
  } catch (reason) {
    if (
      !(reason instanceof ApiError) ||
      reason.status !== 401 ||
      !reason.invalidToken ||
      !previous
    ) throw reason
    if (tokens === previous) {
      refreshing ??= refresh(previous).finally(() => {
        refreshing = null
      })
      await refreshing
    }
    if (!tokens || user.value !== reader) throw reason
    return send<T>(path, options, tokens.access_token)
  }
}

export async function login(username: string, password: string) {
  const next = await send<Tokens>(
    '/auth/login',
    jsonBody('POST', { username, password }),
  )
  const profile = await send<User>('/auth/me', {}, next.access_token)
  saveTokens(next)
  user.value = profile
  sessionUnavailable.value = false
}

export async function restoreSession() {
  if (!tokens || user.value) return
  restoring ??= request<User>('/auth/me')
    .then((profile) => {
      if (tokens && !user.value) user.value = profile
      sessionUnavailable.value = false
    })
    .catch(() => {
      // A rejected refresh clears the credentials. A network failure leaves them retryable.
      sessionUnavailable.value = Boolean(tokens && !user.value)
    })
    .finally(() => {
      restoring = null
    })
  await restoring
}

export async function listAll<T>(path: string): Promise<T[]> {
  const rows: T[] = []
  const separator = path.includes('?') ? '&' : '?'
  for (let offset = 0; ; offset += 100) {
    const page = await request<T[]>(
      path + separator + 'limit=100&offset=' + offset,
    )
    rows.push(...page)
    if (page.length < 100) return rows
  }
}
