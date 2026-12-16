import { expect, test, type Page } from '@playwright/test'
import { register } from './reader'

async function setupBook(page: Page, initialReview = true) {
  const credentials = await register(page, '/')
  const login = await page.request.post('/api/auth/login', { data: credentials })
  await expect(login).toBeOK()
  const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
  async function create(resource: string, data: object): Promise<number> {
    const result = await page.request.post(`/api/${resource}`, { data, headers })
    await expect(result).toBeOK()
    return (await result.json()).id
  }
  const id = await create('books', {
    title: 'Книга с отзывом', description: 'Рассказы', publication_year: 2005,
    author_id: await create('authors', { full_name: credentials.username, birth_year: 1960 }),
    category_id: await create('categories', { name: credentials.username }),
  })
  const path = `/books/${id}`
  if (initialReview) {
    await expect(await page.request.put(`/api${path}/review`, {
      data: { rating: 3, text: 'Первый текст' }, headers,
    })).toBeOK()
  }
  return { path, credentials }
}

async function openTwoTabs(first: Page, second: Page) {
  const { path, credentials } = await setupBook(first)
  await first.goto(path)
  await second.goto(`/login?next=${encodeURIComponent(path)}`)
  await second.getByLabel('Логин').fill(credentials.username)
  await second.getByLabel('Пароль').fill(credentials.password)
  await second.getByRole('button', { name: 'Войти', exact: true }).click()
  for (const page of [first, second]) {
    await expect(page.getByLabel('Текст отзыва')).toHaveValue('Первый текст')
  }
  return path
}

async function save(page: Page) {
  await page.getByRole('button', { name: 'Сохранить отзыв' }).click()
  await expect(page.getByRole('status')).toHaveText('Отзыв сохранён.')
}

test('one reader can change the rating and text in two tabs', async ({ context, page }) => {
  const second = await context.newPage()
  const path = await openTwoTabs(page, second)
  await page.getByLabel('Оценка', { exact: true }).selectOption('5')
  await second.getByLabel('Текст отзыва').fill('Новый текст')
  await save(page)
  await save(second)
  await expect(second.getByLabel('Оценка', { exact: true })).toHaveValue('5')
  expect((await (await page.request.get(`/api${path}`)).json()).reviews).toMatchObject([
    { rating: 5, text: 'Новый текст' },
  ])
})

test('the conflicting draft survives a failed read and an explicit comparison', async ({ context, page }) => {
  const second = await context.newPage()
  const path = await openTwoTabs(page, second)
  const draft = second.getByLabel('Текст отзыва')
  await draft.fill('Мой черновик')
  await page.getByLabel('Оценка', { exact: true }).selectOption('5')
  await page.getByLabel('Текст отзыва').fill('Опубликованный текст')
  await save(page)
  await second.route(`**/api${path}`, route => route.fulfill({ status: 503 }), { times: 1 })
  await second.getByRole('button', { name: 'Сохранить отзыв' }).click()
  await expect(second.getByRole('alert')).toContainText('Не удалось загрузить отзыв для сверки')
  await expect(draft).toHaveValue('Мой черновик')
  await second.getByRole('button', { name: 'Загрузить отзыв для сверки' }).click()
  await expect(second.getByRole('alert')).toContainText('Сверьте черновик')
  await expect(second.locator('form').getByText('Опубликованный текст')).toBeVisible()
  await expect(second.getByLabel('Оценка', { exact: true })).toHaveValue('5')
  await expect(draft).toHaveValue('Мой черновик')
  expect((await (await page.request.get(`/api${path}`)).json()).reviews[0].text).toBe('Опубликованный текст')
  await second.getByRole('button', { name: 'Сохранить после сверки' }).click()
  await expect(second.getByRole('status')).toHaveText('Отзыв сохранён.')
  expect((await (await page.request.get(`/api${path}`)).json()).reviews[0]).toMatchObject({
    rating: 5, text: 'Мой черновик',
  })
})

test('retrying favorites and the published list preserves drafts', async ({ page, context }) => {
  const { path } = await setupBook(page, false)
  await page.route('**/api/favorites?book_id=*', route => route.fulfill({ status: 503 }), { times: 1 })
  await page.goto(path)
  const rating = page.getByLabel('Оценка', { exact: true })
  const draft = page.getByLabel('Текст отзыва')
  await rating.selectOption('4')
  await draft.fill('Черновик отзыва')
  await page.getByRole('button', { name: 'Обновить', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Добавить в избранное' })).toBeEnabled()
  await expect(draft).toHaveValue('Черновик отзыва')
  await expect(rating).toHaveValue('4')

  const other = await context.newPage()
  await register(other, path)
  await other.getByLabel('Оценка', { exact: true }).selectOption('2')
  await other.getByLabel('Текст отзыва').fill('Отзыв другого читателя')
  await save(other)

  await page.route(`**/api${path}`, route => route.fulfill({ status: 503 }), { times: 1 })
  await save(page)
  await expect(page.getByRole('alert')).toContainText('Не удалось обновить список отзывов')
  await draft.fill('Следующая правка')
  await page.getByRole('button', { name: 'Обновить отзывы' }).click()
  await expect(page.getByText('Отзыв другого читателя', { exact: true })).toBeVisible()
  await expect(page.getByRole('link', { name: /3 из 5/ })).toBeVisible()
  await expect(draft).toHaveValue('Следующая правка')
})
