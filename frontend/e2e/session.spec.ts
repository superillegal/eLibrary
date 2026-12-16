import { randomUUID } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

const profilePath = '/account?tab=profile'

async function fillRegistration(page: Page) {
  const username = `reader-${randomUUID()}`
  const password = 'browser-test-password'
  await page.goto(`/register?next=${encodeURIComponent(profilePath)}`)
  await page.getByLabel('Имя', { exact: true }).fill('Саша')
  await page.getByLabel('Фамилия', { exact: true }).fill('Тестов')
  await page.getByLabel('Логин').fill(username)
  await page.getByLabel('Пароль').fill(password)
  return { username, password }
}

for (const endpoint of ['login', 'me']) {
  test(`registration can recover when automatic sign-in loses the ${endpoint} response`, async ({ page }) => {
    const { username, password } = await fillRegistration(page)
    let registrations = 0
    page.on('request', request => {
      if (new URL(request.url()).pathname === '/api/auth/register') registrations++
    })
    await page.route(`**/api/auth/${endpoint}`, route => route.abort('failed'), { times: 1 })
    const created = page.waitForResponse('**/api/auth/register')
    await page.getByRole('button', { name: 'Создать аккаунт' }).click()
    expect((await created).status()).toBe(201)

    await expect(page.getByRole('heading', { name: 'Вход в библиотеку' })).toBeVisible()
    await expect(page.getByRole('status')).toContainText('Аккаунт создан. Введите пароль')
    await expect(page.getByRole('alert')).toContainText('Не удалось связаться')
    expect(new URL(page.url()).searchParams.get('next')).toBe(profilePath)
    await expect(page.getByLabel('Логин')).toHaveValue(username)
    await expect(page.getByLabel('Пароль')).toHaveValue('')
    await page.getByLabel('Пароль').fill(password)
    await page.getByRole('button', { name: 'Войти', exact: true }).click()
    await expect(page).toHaveURL(profilePath)
    await expect(page.getByText(username, { exact: true })).toBeVisible()
    expect(registrations).toBe(1)
  })
}

for (const interruptLogin of [false, true]) {
  test(`a lost registration acknowledgement is recovered by ${interruptLogin ? 'retrying sign-in' : 'automatic sign-in'}`, async ({ page }) => {
    const { username, password } = await fillRegistration(page)
    const registrationStatuses: number[] = []
    await page.route('**/api/auth/register', async route => {
      const response = await route.fetch()
      registrationStatuses.push(response.status())
      await route.abort('failed')
    })
    if (interruptLogin) {
      await page.route('**/api/auth/login', route => route.abort('failed'), { times: 1 })
    }

    await page.getByRole('button', { name: 'Создать аккаунт' }).click()
    if (interruptLogin) {
      await expect(page.getByRole('status')).toContainText('Результат регистрации неизвестен')
      await expect(page.getByRole('alert')).toContainText('Не удалось связаться')
      await expect(page.getByLabel('Логин')).toHaveValue(username)
      await page.getByLabel('Пароль').fill(password)
      await page.getByRole('button', { name: 'Войти', exact: true }).click()
    }
    await expect(page).toHaveURL(profilePath)
    await expect(page.getByText(username, { exact: true })).toBeVisible()
    expect(registrationStatuses).toEqual([201])
  })
}

test('a registration request that never reached the server can be retried after sign-in is rejected', async ({ page }) => {
  const { username, password } = await fillRegistration(page)
  await page.route('**/api/auth/register', route => route.abort('failed'), { times: 1 })
  const signIn = page.waitForResponse('**/api/auth/login')
  await page.getByRole('button', { name: 'Создать аккаунт' }).click()
  expect((await signIn).status()).toBe(401)
  await expect(page.getByRole('heading', { name: 'Регистрация' })).toBeVisible()
  await expect(page.getByRole('alert')).toContainText('Проверьте данные и повторите регистрацию')
  await expect(page.getByLabel('Логин')).toHaveValue(username)
  await expect(page.getByLabel('Пароль')).toHaveValue(password)
  const created = page.waitForResponse('**/api/auth/register')
  await page.getByRole('button', { name: 'Создать аккаунт' }).click()
  expect((await created).status()).toBe(201)
  await expect(page).toHaveURL(profilePath)
  await expect(page.getByText(username, { exact: true })).toBeVisible()
})

test('a username conflict stays on registration without attempting sign-in', async ({ page }) => {
  const { username } = await fillRegistration(page)
  const existing = await page.request.post('/api/auth/register', {
    data: { username, password: 'different-password', first_name: 'Другой', last_name: 'Читатель' },
  })
  expect(existing.status()).toBe(201)
  const authPaths: string[] = []
  page.on('request', request => {
    const path = new URL(request.url()).pathname
    if (path.startsWith('/api/auth/')) authPaths.push(path)
  })
  const conflict = page.waitForResponse('**/api/auth/register')
  await page.getByRole('button', { name: 'Создать аккаунт' }).click()
  expect((await conflict).status()).toBe(409)
  await expect(page.getByRole('alert')).toContainText('Имя пользователя уже занято')
  await expect(page.getByRole('heading', { name: 'Регистрация' })).toBeVisible()
  expect(authPaths).toEqual(['/api/auth/register'])
})

async function invalidateAccess(page: Page, invalidateRefresh = false) {
  // Skip waiting for JWT expiry. The actual API rejects these credentials with 401.
  await page.evaluate((both) => {
    const key = 'pereplet.session'
    const tokens = JSON.parse(sessionStorage.getItem(key)!)
    tokens.access_token = 'invalid-access'
    if (both) tokens.refresh_token = 'invalid-refresh'
    sessionStorage.setItem(key, JSON.stringify(tokens))
  }, invalidateRefresh)
}

test('a rejected access token is refreshed when restoring a protected page', async ({ page }) => {
  const { username } = await register(page, profilePath)
  await invalidateAccess(page)
  const refresh = page.waitForResponse('**/api/auth/refresh')
  await page.reload()
  expect((await refresh).status()).toBe(200)
  await expect(page.getByText(username, { exact: true })).toBeVisible()
  await expect(page).toHaveURL(profilePath)
})

test('a rejected refresh returns the reader to login with a return address', async ({ page }) => {
  await register(page, profilePath)
  await invalidateAccess(page, true)
  const refresh = page.waitForResponse('**/api/auth/refresh')
  await page.reload()
  expect((await refresh).status()).toBe(401)
  await expect(page.getByRole('heading', { name: 'Вход в библиотеку' })).toBeVisible()
  expect(new URL(page.url()).searchParams.get('next')).toBe(profilePath)
  expect(await page.evaluate(() => sessionStorage.getItem('pereplet.session'))).toBeNull()
})

test('a temporary connection failure allows the reader to retry on the same page', async ({ page }) => {
  const { username } = await register(page, profilePath)
  await page.route('**/api/auth/me', route => route.abort('failed'))
  await page.reload()
  await expect(page.getByRole('alert')).toContainText('Не удалось восстановить сеанс')
  await expect(page).toHaveURL(profilePath)
  await page.unroute('**/api/auth/me')
  await page.getByRole('button', { name: 'Повторить' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(page.getByText(username, { exact: true })).toBeVisible()
})

test('wrong current password gives one error and keeps the reader signed in', async ({ page }) => {
  const { username, password } = await register(page, profilePath)
  const authCalls: string[] = []
  page.on('request', request => {
    const path = new URL(request.url()).pathname
    if (path === '/api/auth/password' || path === '/api/auth/refresh') authCalls.push(path)
  })
  await page.getByLabel('Текущий пароль').fill('wrong-password')
  await page.getByLabel('Новый пароль').fill('new-browser-password')
  await page.getByRole('button', { name: 'Изменить пароль' }).click()
  await expect(page.getByRole('alert')).toHaveText('Неверный текущий пароль.')
  expect(authCalls).toEqual(['/api/auth/password'])
  await expect(page.getByText(username, { exact: true })).toBeVisible()

  await page.getByLabel('Текущий пароль').fill(password)
  await page.getByRole('button', { name: 'Изменить пароль' }).click()
  await expect(page.getByRole('status')).toContainText('Пароль изменён')
  await page.getByLabel('Логин').fill(username)
  await page.getByLabel('Пароль').fill('new-browser-password')
  await page.getByRole('button', { name: 'Войти', exact: true }).click()
  await expect(page).toHaveURL('/account')
})
