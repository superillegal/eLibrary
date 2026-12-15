import { expect, test } from '@playwright/test'
import { register } from './reader'

test('recommendations load one page per action and retry a failed page', async ({ page }) => {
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
