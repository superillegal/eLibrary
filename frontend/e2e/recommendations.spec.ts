import { expect, test } from '@playwright/test'
import { register } from './reader'

const books = Array.from({ length: 25 }, (_, index) => ({
  id: index + 1,
  title: `Подборка ${index + 1}`,
  author_id: 7,
  author_name: 'Писатель',
  category_id: 1,
  publication_year: 2001,
  description: 'Рассказы',
  score: 1,
  relevance: 1 / (index + 1),
  reasons: ['Та же категория'],
}))

test('recommendations load one page per action and retry a failed page', async ({ page }) => {
  const requests: number[] = []
  let failSecondPage = true
  await page.route('**/api/recommendations?*', async route => {
    const params = new URL(route.request().url()).searchParams
    const offset = Number(params.get('offset'))
    const limit = Number(params.get('limit'))
    requests.push(offset)
    if (offset === 20 && failSecondPage) {
      failSecondPage = false
      await route.fulfill({ status: 503, json: { detail: 'Временно недоступно.' } })
    } else {
      await route.fulfill({ json: books.slice(offset, offset + limit) })
    }
  })
  await register(page, '/account?tab=recommendations')
  const rows = page.getByRole('main').getByRole('listitem')
  await expect(rows).toHaveCount(20)
  await expect(rows.first()).toContainText('Писатель')
  expect(requests).toEqual([0])

  await page.getByRole('button', { name: 'Дальше' }).click()
  await expect(page.getByRole('alert')).toContainText('Временно недоступно.')
  expect(requests).toEqual([0, 20])
  await page.getByRole('button', { name: 'Обновить' }).click()
  await expect(rows).toHaveCount(5)
  await expect(rows.first()).toContainText('Подборка 21')
  await expect(page.getByRole('button', { name: 'Дальше' })).toHaveCount(0)
  expect(requests).toEqual([0, 20, 20])

  await page.getByRole('button', { name: 'Назад' }).click()
  await expect(rows).toHaveCount(20)
  await expect(rows.first()).toContainText('Подборка 1')
  expect(requests).toEqual([0, 20, 20, 0])
})

test('recommendation pages survive browsing a book, reload and tab history', async ({ page }) => {
  const firstPage = '/account?tab=recommendations'
  const secondPage = firstPage + '&page=2'
  await page.route('**/api/recommendations?*', route => {
    const params = new URL(route.request().url()).searchParams
    const offset = Number(params.get('offset'))
    return route.fulfill({ json: books.slice(offset, offset + Number(params.get('limit'))) })
  })
  await page.route('**/api/books/21', route => route.fulfill({ json: { ...books[20], reviews: [] } }))
  await page.route('**/api/authors/7', route => route.fulfill({ json: { full_name: 'Писатель' } }))
  await page.route('**/api/categories/1', route => route.fulfill({ json: { name: 'Рассказы' } }))
  await register(page, firstPage)

  const rows = page.getByRole('main').getByRole('listitem')
  await page.getByRole('button', { name: 'Дальше' }).click()
  await expect(page).toHaveURL(secondPage)
  await rows.first().getByRole('link', { name: 'Открыть книгу' }).click()
  await expect(page.getByRole('heading', { name: 'Подборка 21' })).toBeVisible()
  await page.goBack()
  await expect(page).toHaveURL(secondPage)
  await expect(rows.first()).toContainText('Подборка 21')
  await page.reload()
  await expect(rows).toHaveCount(5)
  await expect(rows.first()).toContainText('Подборка 21')

  const tabs = page.getByRole('navigation', { name: 'Личный кабинет' })
  await tabs.getByRole('link', { name: 'Профиль' }).click()
  await expect(page).toHaveURL('/account?tab=profile')
  await page.goBack()
  await expect(page).toHaveURL(secondPage)
  await expect(rows.first()).toContainText('Подборка 21')
  await page.goForward()
  await tabs.getByRole('link', { name: 'Рекомендации' }).click()
  await expect(page).toHaveURL(firstPage)
  await expect(rows).toHaveCount(20)
})
