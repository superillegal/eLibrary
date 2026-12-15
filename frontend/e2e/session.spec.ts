import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

const profilePath = '/account?tab=profile'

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
