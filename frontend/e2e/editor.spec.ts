import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

async function openEditors(first: Page, second: Page) {
  const credentials = await register(first, '/manage')
  const login = await first.request.post('/api/auth/login', { data: credentials })
  await expect(login).toBeOK()
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  async function create(path: string, data: object): Promise<number> {
    const response = await first.request.post(`/api/${path}`, { headers, data })
    await expect(response).toBeOK()
    return (await response.json()).id
  }
  const title = `Книга ${credentials.username}`
  const author_id = await create('authors', { full_name: credentials.username, birth_year: 1975 })
  const category_id = await create('categories', { name: credentials.username })
  const id = await create('books', {
    title, description: 'Первое описание', publication_year: 2020, author_id, category_id,
  })

  await first.reload()
  await register(second, '/manage')
  for (const page of [first, second]) {
    await page.getByRole('button', { name: `Изменить «${title}»`, exact: true }).click()
  }
  return `/api/books/${id}`
}

test('independent edits from two open dialogs both reach the catalog', async ({ context, page }) => {
  const second = await context.newPage()
  const path = await openEditors(page, second)
  const left = page.getByRole('dialog')
  const right = second.getByRole('dialog')
  await left.getByLabel('Год издания').fill('2025')
  await right.getByLabel('Описание').fill('Новое описание')
  await left.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(left).toBeHidden()
  await right.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(right).toBeHidden()
  expect(await (await page.request.get(path)).json()).toMatchObject({
    publication_year: 2025, description: 'Новое описание',
  })
})

test('a stale editor keeps the draft until the reader reconciles it', async ({ context, page }) => {
  const second = await context.newPage()
  const path = await openEditors(page, second)
  const left = page.getByRole('dialog')
  const right = second.getByRole('dialog')
  await left.getByLabel('Описание').fill('Описание первого редактора')
  await left.getByLabel('Год издания').fill('2025')
  await right.getByLabel('Описание').fill('Личный черновик второго редактора')
  await left.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(left).toBeHidden()
  await right.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(right.getByRole('alert')).toContainText('Сверьте черновик')
  await expect(right.getByText('Описание первого редактора', { exact: true })).toBeVisible()
  await expect(right.getByLabel('Описание')).toHaveValue('Личный черновик второго редактора')
  await expect(right.getByLabel('Год издания')).toHaveValue('2025')
  expect(await (await page.request.get(path)).json()).toMatchObject({
    publication_year: 2025, description: 'Описание первого редактора',
  })

  await right.getByLabel('Описание').fill('Согласованное описание')
  await right.getByRole('button', { name: 'Сохранить после сверки' }).click()
  await expect(right).toBeHidden()
  expect(await (await page.request.get(path)).json()).toMatchObject({
    publication_year: 2025, description: 'Согласованное описание',
  })
})
