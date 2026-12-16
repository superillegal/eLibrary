import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

async function catalogSetup(page: Page, credentials: { username: string, password: string }) {
  const login = await page.request.post('/api/auth/login', { data: credentials })
  await expect(login).toBeOK()
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  return async (path: string, data: object): Promise<number> => {
    const response = await page.request.post(`/api/${path}`, { headers, data })
    await expect(response).toBeOK()
    return (await response.json()).id
  }
}

async function openEditors(first: Page, second: Page) {
  const credentials = await register(first, '/manage')
  const create = await catalogSetup(first, credentials)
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

test('namesakes can be assigned and filtered by birth year', async ({ page }) => {
  const credentials = await register(page, '/manage')
  const create = await catalogSetup(page, credentials)
  const name = `Автор ${credentials.username}`
  const title = `Книга ${credentials.username}`
  await create('authors', { full_name: name, birth_year: 1900 })
  const laterId = await create('authors', { full_name: name, birth_year: 1950 })
  await create('categories', { name: credentials.username })

  await page.reload()
  await page.getByRole('button', { name: 'Добавить книгу' }).click()
  const dialog = page.getByRole('dialog')
  const earlier = `${name} (1900 г. р.)`
  const later = `${name} (1950 г. р.)`
  const author = dialog.getByLabel('Автор', { exact: true })
  await expect(author.getByRole('option', { name: earlier, exact: true })).toHaveCount(1)
  await author.selectOption({ label: later })
  await dialog.getByLabel('Название').fill(title)
  await dialog.getByLabel('Категория').selectOption({ label: credentials.username })
  await dialog.getByLabel('Год издания').fill('2001')
  await dialog.getByLabel('Описание').fill('Книга второго автора.')
  const saved = page.waitForResponse(response =>
    response.url().endsWith('/api/books') && response.request().method() === 'POST',
  )
  await dialog.getByRole('button', { name: 'Сохранить', exact: true }).click()
  expect(await (await saved).json()).toMatchObject({ title, author_id: laterId })
  await expect(dialog).toBeHidden()

  await page.goto('/')
  const filter = page.getByLabel('Фильтр по автору')
  await filter.selectOption({ label: later })
  await expect(page.getByRole('heading', { name: title, exact: true })).toBeVisible()
  await filter.selectOption({ label: earlier })
  await expect(page.getByRole('heading', { name: 'Книги не найдены' })).toBeVisible()
})

test('reconciling a draft preserves a newly assigned author and category', async ({ page }) => {
  const credentials = await register(page, '/manage')
  const create = await catalogSetup(page, credentials)
  const title = `Сверка ${credentials.username}`
  const bookId = await create('books', {
    title, description: 'Исходный текст', publication_year: 2000,
    author_id: await create('authors', { full_name: credentials.username, birth_year: 1920 }),
    category_id: await create('categories', { name: credentials.username }),
  })
  await page.reload()
  await page.getByRole('button', { name: `Изменить «${title}»`, exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Описание').fill('Мой черновик')

  const newName = `Новый ${credentials.username}`
  const author_id = await create('authors', { full_name: newName, birth_year: 1960 })
  const category_id = await create('categories', { name: newName })
  const login = await page.request.post('/api/auth/login', { data: credentials })
  const path = `/api/books/${bookId}`
  const altered = await page.request.patch(path, {
    headers: { Authorization: `Bearer ${(await login.json()).access_token}` },
    data: { author_id, category_id, description: 'Правка другого редактора' },
  })
  await expect(altered).toBeOK()
  await dialog.getByRole('button', { name: 'Сохранить', exact: true }).click()
  await expect(dialog.getByRole('alert')).toContainText('Сверьте черновик')
  await expect(dialog.getByLabel('Автор', { exact: true })).toHaveValue(String(author_id))
  await expect(dialog.getByLabel('Категория', { exact: true })).toHaveValue(String(category_id))
  await expect(dialog.getByLabel('Описание')).toHaveValue('Мой черновик')
  await dialog.getByRole('button', { name: 'Сохранить после сверки' }).click()
  await expect(dialog).toBeHidden()
  expect(await (await page.request.get(path)).json()).toMatchObject({
    author_id, category_id, description: 'Мой черновик',
  })
})
