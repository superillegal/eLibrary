import { randomInt } from 'node:crypto'
import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

async function findWork(page: Page, title: string) {
  await register(page, '/discover')
  await page.getByLabel('Название книги').fill(title)
  await page.getByRole('button', { name: 'Найти' }).click()
  await expect(page.getByRole('button', { name: 'Импортировать' })).toBeVisible()
}

async function deleteBook(page: Page, title: string) {
  await page.goto('/manage?tab=books')
  await page.getByRole('button', { name: `Удалить «${title}»`, exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('button', { name: 'Удалить', exact: true }).click()
  await expect(dialog).toBeHidden()
}

test('a repeated Open Library search finds deletions and opens the reimported book', async ({ context, page }) => {
  const title = 'Voyage ' + randomInt(1, 2 ** 46)
  const second = await context.newPage()
  await findWork(page, title)
  await findWork(second, title)

  const importButton = page.getByRole('button', { name: 'Импортировать' })
  const card = page.getByRole('link', { name: 'Открыть книгу' })
  const firstImport = page.waitForResponse('**/open-library/import/*')
  await importButton.click()
  const saved = await firstImport
  expect(saved.status()).toBe(201)
  const originalId = (await saved.json()).id
  await expect(card).toHaveAttribute('href', `/books/${originalId}`)

  const duplicate = second.waitForResponse('**/open-library/import/*')
  await second.getByRole('button', { name: 'Импортировать' }).click()
  expect((await duplicate).status()).toBe(409)
  await expect(second.getByRole('link', { name: 'Открыть книгу' })).toHaveAttribute('href', `/books/${originalId}`)

  const guest = await context.newPage()
  await guest.goto(page.url())
  await expect(guest.getByRole('link', { name: 'Открыть книгу' })).toHaveAttribute('href', `/books/${originalId}`)
  await deleteBook(second, title)
  expect((await page.request.get(`/api/books/${originalId}`)).status()).toBe(404)
  await page.getByRole('button', { name: 'Найти' }).click()
  await expect(importButton).toBeEnabled()
  await expect(card).toHaveCount(0)

  const reimport = page.waitForResponse('**/open-library/import/*')
  await importButton.click()
  const recreated = await reimport
  expect(recreated.status()).toBe(201)
  const newId = (await recreated.json()).id
  expect(newId).toBeGreaterThan(originalId)
  await expect(card).toHaveAttribute('href', `/books/${newId}`)
  await card.click()
  await expect(page).toHaveURL(`/books/${newId}`)
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
})

test('a repeated search sees deletion while the original import acknowledgement is in flight', async ({ context, page }) => {
  const title = 'Voyage ' + randomInt(1, 2 ** 46)
  await findWork(page, title)
  const other = await context.newPage()
  await register(other, '/manage')

  let release!: () => void
  const delivery = new Promise<void>(resolve => { release = resolve })
  let created = false
  await page.route('**/open-library/import/*', async route => {
    const response = await route.fetch()
    created = response.status() === 201
    await delivery
    await route.fulfill({ response })
  }, { times: 1 })

  const importButton = page.getByRole('button', { name: 'Импортировать' })
  await importButton.click()
  const search = page.waitForResponse('**/open-library/search?**')
  try {
    await expect.poll(() => created).toBe(true)
    await deleteBook(other, title)
    await page.getByRole('button', { name: 'Найти' }).click()
  } finally {
    release()
  }
  expect((await search).status()).toBe(200)
  await expect(importButton).toBeEnabled()
  await expect(page.getByRole('link', { name: 'Открыть книгу' })).toHaveCount(0)
})
