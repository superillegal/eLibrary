import { expect, test } from '@playwright/test'
import { register } from './reader'

for (const tab of ['books', 'authors', 'categories'] as const) {
  test(`stale ${tab} deletion requires confirmation of the new values`, async ({ page }) => {
    const credentials = await register(page, '/manage')
    const login = await page.request.post('/api/auth/login', { data: credentials })
    await expect(login).toBeOK()
    const headers = { Authorization: `Bearer ${(await login.json()).access_token}` }
    async function create(resource: string, data: object): Promise<number> {
      const saved = await page.request.post('/api/' + resource, { headers, data })
      await expect(saved).toBeOK()
      return (await saved.json()).id
    }

    const name = credentials.username
    let id: number
    let change: Record<string, string>
    const newValue = 'Актуальное значение ' + name
    if (tab === 'books') {
      const author_id = await create('authors', { full_name: name, birth_year: 1975 })
      const category_id = await create('categories', { name })
      id = await create('books', {
        title: name, description: 'Я'.repeat(10000), publication_year: 2020, author_id, category_id,
      })
      change = { description: newValue }
    } else if (tab === 'authors') {
      id = await create(tab, { full_name: name, birth_year: 1975 })
      change = { full_name: newValue }
    } else {
      id = await create(tab, { name })
      change = { name: newValue }
    }

    const path = `/api/${tab}/${id}`
    await page.goto('/manage?tab=' + tab)
    await page.getByRole('button', { name: `Удалить «${name}»`, exact: true }).click()
    await expect(await page.request.patch(path, { headers, data: change })).toBeOK()

    const dialog = page.getByRole('dialog')
    await dialog.getByRole('button', { name: 'Удалить', exact: true }).click()
    await expect(dialog.getByRole('alert')).toContainText('Сверьте актуальные значения')
    await expect(dialog.getByText(newValue, { exact: true })).toBeVisible()
    expect(await (await page.request.get(path)).json()).toMatchObject(change)

    await dialog.getByRole('button', { name: 'Удалить после сверки' }).click()
    await expect(dialog).toBeHidden()
    expect((await page.request.get(path)).status()).toBe(404)
  })
}
