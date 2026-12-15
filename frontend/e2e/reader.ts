import { randomUUID } from 'node:crypto'
import { expect, type Page } from '@playwright/test'

export async function register(page: Page, destination: string) {
  const username = `reader-${randomUUID()}`
  const password = 'browser-test-password'
  await page.goto(`/register?next=${encodeURIComponent(destination)}`)
  await page.getByLabel('Имя', { exact: true }).fill('Саша')
  await page.getByLabel('Фамилия', { exact: true }).fill('Тестов')
  await page.getByLabel('Логин').fill(username)
  await page.getByLabel('Пароль').fill(password)
  await page.getByRole('button', { name: 'Создать аккаунт' }).click()
  await expect(page).toHaveURL(destination)
  return { username, password }
}
