import { expect, test } from '@playwright/test'
import { register } from './reader'

test('submitting the same search shows catalog changes from another session', async ({ page }) => {
  const credentials = await register(page, '/')
  const login = await page.request.post('/api/auth/login', { data: credentials })
  await expect(login).toBeOK()
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  async function create(resource: string, data: object): Promise<number> {
    const response = await page.request.post(`/api/${resource}`, { data, headers })
    await expect(response).toBeOK()
    return (await response.json()).id
  }

  const title = `Новая книга ${credentials.username}`
  const writer = `Писатель ${credentials.username}`
  const genre = `Жанр ${credentials.username}`
  await page.getByLabel('Поиск по названию').fill(title)
  const search = page.getByRole('button', { name: 'Искать', exact: true })
  await search.click()
  await expect(page.getByRole('heading', { name: 'Книги не найдены' })).toBeVisible()

  const author_id = await create('authors', { full_name: writer, birth_year: 1900 })
  const category_id = await create('categories', { name: genre })
  const id = await create('books', { title, description: 'Рассказы', publication_year: 1950, author_id, category_id })
  await search.click()
  const card = page.locator(`a[href="/books/${id}"]`)
  await expect(card).toContainText(title)
  await expect(card).toContainText(writer)
  await expect(card).toContainText(genre)

  expect((await page.request.delete(`/api/books/${id}`, { headers })).status()).toBe(204)
  await search.click()
  await expect(page.getByRole('heading', { name: 'Книги не найдены' })).toBeVisible()
})
