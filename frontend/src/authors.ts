import type { Author } from './api'

export function authorLabels(authors: readonly Author[]): Map<number, string> {
  const nameCounts = new Map<string, number>()
  for (const { full_name } of authors)
    nameCounts.set(full_name, (nameCounts.get(full_name) ?? 0) + 1)

  return new Map(authors.map(({ id, full_name, birth_year }) => [
    id,
    nameCounts.get(full_name) === 1 ? full_name : `${full_name} (${birth_year} г. р.)`,
  ]))
}
