import type { ReadingStatus } from './api'

export const readingStatuses: Record<ReadingStatus, string> = {
  not_started: 'Хочу прочитать',
  reading: 'Читаю',
  completed: 'Прочитано',
}
