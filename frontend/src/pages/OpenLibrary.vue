<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, readableError, request, user, type Book } from '../api'
import Icon from '../components/Icon.vue'

interface Work {
  work_id: string
  local_book_id: number | null
  title: string
  authors: string[]
  first_publish_year: number | null
  cover_url: string | null
  importError?: string
}
interface SearchResults {
  page: number
  limit: number
  total: number
  items: Work[]
}

const route = useRoute()
const router = useRouter()
const pageSize = 10
const maxPage = 10000
const title = ref('')
const author = ref('')
const formError = ref('')
const searchError = ref('')
const loading = ref(false)
const results = ref<SearchResults | null>(null)
const pendingImports = reactive(new Map<string, Promise<void>>())
const failedCovers = reactive(new Set<string>())
let searchController: AbortController | undefined

function currentTerm(field: 'title' | 'author'): string {
  const value = route.query[field]
  return typeof value === 'string' ? value.trim() : ''
}
const currentPage = computed(() => {
  const page = Number(route.query.page)
  return Number.isInteger(page) && page >= 1 && page <= maxPage ? page : 1
})
const pageCount = computed(() => {
  if (!results.value) return 0
  return Math.min(maxPage, Math.ceil(results.value.total / results.value.limit))
})
const loginLink = computed(() => ({
  path: '/login',
  query: { next: route.fullPath },
}))

function errorText(error: unknown): string {
  if (
    error instanceof ApiError &&
    error.status === 429 &&
    error.retryAfter != null
  ) {
    return `Open Library временно ограничила запросы. Попробуйте через ${error.retryAfter} сек.`
  }
  return readableError(error)
}

async function loadResults() {
  searchController?.abort()
  const controller = new AbortController()
  searchController = controller
  formError.value = ''
  searchError.value = ''
  results.value = null
  const params = new URLSearchParams({
    page: String(currentPage.value),
    limit: String(pageSize),
  })
  const name = currentTerm('title')
  const writer = currentTerm('author')
  if (!name && !writer) {
    loading.value = false
    return
  }
  if (name) params.set('title', name)
  if (writer) params.set('author', writer)
  loading.value = true
  try {
    // Take the catalog snapshot after any imports submitted from this page.
    await Promise.all(pendingImports.values())
    if (controller.signal.aborted) return
    const data = await request<SearchResults>(
      '/open-library/search?' + params,
      { signal: controller.signal },
    )
    if (!controller.signal.aborted) results.value = data
  } catch (reason) {
    if (!controller.signal.aborted) searchError.value = errorText(reason)
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

watch(
  () => route.fullPath,
  () => {
    title.value = currentTerm('title')
    author.value = currentTerm('author')
    void loadResults()
  },
  { immediate: true },
)
onBeforeUnmount(() => searchController?.abort())

async function search() {
  const query: Record<string, string> = {}
  if (title.value.trim()) query.title = title.value.trim()
  if (author.value.trim()) query.author = author.value.trim()
  if (!query.title && !query.author) {
    formError.value = 'Введите название книги или имя автора.'
    return
  }
  const destination = { path: '/discover', query }
  if (router.resolve(destination).fullPath === route.fullPath) {
    await loadResults()
  } else {
    await router.push(destination)
  }
}

function changePage(page: number) {
  void router.push({
    path: '/discover',
    query: { ...route.query, page: String(page) },
  })
}

function importWork(work: Work) {
  const id = work.work_id
  if (loading.value || pendingImports.has(id) || work.local_book_id != null) return
  pendingImports.set(id, saveWork(work).finally(() => pendingImports.delete(id)))
}

async function saveWork(work: Work) {
  work.importError = undefined
  try {
    const saved = await request<Book>(
      `/open-library/import/${encodeURIComponent(work.work_id)}`,
      { method: 'POST' },
    )
    work.local_book_id = saved.id
  } catch (reason) {
    if (
      reason instanceof ApiError &&
      reason.status === 409 &&
      reason.localBookId != null
    ) {
      work.local_book_id = reason.localBookId
    } else {
      work.importError = errorText(reason)
    }
  }
}
</script>

<template>
  <main class="page discover">
    <RouterLink class="backlink" to="/">← В каталог</RouterLink>
    <header class="discover-heading">
      <h1 class="page-title">Open Library</h1>
      <p>
        Найдите книгу по названию или автору и добавьте её в каталог
        «Переплёта».
      </p>
    </header>
    <form
      class="panel lookup"
      role="search"
      aria-label="Поиск в Open Library"
      @submit.prevent="search"
    >
      <label class="field"
        >Название книги
        <input
          v-model="title"
          type="search"
          maxlength="250"
          placeholder="Например, Pride and Prejudice"
        />
      </label>
      <label class="field"
        >Автор
        <input
          v-model="author"
          type="search"
          maxlength="250"
          placeholder="Например, Jane Austen"
        />
      </label>
      <button class="btn primary" type="submit" :disabled="loading">
        <Icon name="search" /> Найти
      </button>
      <p v-if="formError" class="error form-error" role="alert">
        {{ formError }}
      </p>
    </form>
    <p v-if="loading" class="state muted" role="status">
      Ищем книги в Open Library…
    </p>
    <div v-else-if="searchError" class="state error" role="alert">
      <p>{{ searchError }}</p>
      <button class="btn ghost" @click="loadResults">Повторить поиск</button>
    </div>
    <section
      v-else-if="results"
      class="found"
      aria-labelledby="results-heading"
    >
      <div class="found-heading">
        <h2 id="results-heading">Результаты поиска</h2>
        <span class="muted" role="status"
          >Найдено: {{ results.total.toLocaleString('ru-RU') }}</span
        >
      </div>
      <p v-if="!results.items.length" class="panel muted">
        {{
          results.total
            ? 'На этой странице нет доступных книг.'
            : 'Книги не найдены. Попробуйте другое название или имя автора.'
        }}
      </p>
      <ul v-else class="works">
        <li v-for="work in results.items" :key="work.work_id" class="work">
          <div class="cover" aria-hidden="true">
            <img
              v-if="work.cover_url && !failedCovers.has(work.cover_url)"
              :src="work.cover_url"
              alt=""
              loading="lazy"
              @error="failedCovers.add(work.cover_url)"
            />
            <Icon v-else name="book" />
          </div>
          <div class="work-info">
            <h3>{{ work.title }}</h3>
            <p class="muted">
              {{ work.authors.join(', ') || 'Автор не указан'
              }}<span v-if="work.first_publish_year">
                · {{ work.first_publish_year }}</span
              >
            </p>
            <p v-if="work.importError" class="error" role="alert">
              {{ work.importError }}
            </p>
          </div>
          <div class="work-action">
            <RouterLink
              v-if="work.local_book_id != null"
              class="btn ghost"
              :to="'/books/' + work.local_book_id"
              >Открыть книгу <Icon name="arrow"
            /></RouterLink>
            <button
              v-else-if="user"
              class="btn ghost"
              :disabled="pendingImports.has(work.work_id)"
              @click="importWork(work)"
            >
              <Icon name="plus" />{{
                pendingImports.has(work.work_id) ? 'Импортируем…' : 'Импортировать'
              }}
            </button>
            <RouterLink v-else class="btn ghost" :to="loginLink"
              >Войти для импорта</RouterLink
            >
          </div>
        </li>
      </ul>
      <nav
        v-if="pageCount > 1 || currentPage > 1"
        class="pagination"
        aria-label="Страницы результатов"
      >
        <button
          class="btn ghost"
          :disabled="currentPage <= 1"
          @click="changePage(currentPage - 1)"
        >
          Назад
        </button>
        <span>Страница {{ currentPage }}</span>
        <button
          class="btn ghost"
          :disabled="currentPage >= pageCount"
          @click="changePage(currentPage + 1)"
        >
          Далее
        </button>
      </nav>
    </section>
  </main>
</template>

<style scoped>
.discover-heading {
  margin: 1.6rem 0 1.8rem;
}
.discover-heading h1 {
  margin: 0 0 0.45rem;
}
.discover-heading p {
  max-width: 46rem;
  margin: 0;
  color: var(--muted);
}
.lookup {
  display: grid;
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) auto;
  align-items: end;
  gap: 1rem;
  padding: clamp(1.1rem, 2.4vw, 2rem);
  background: #eef1e6;
}
.lookup .btn {
  min-height: 2.85rem;
}
.form-error {
  grid-column: 1 / -1;
  margin: 0;
}
.state,
.found {
  margin-top: 2rem;
}
.found-heading {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 0.5rem;
  border-bottom: 1px solid var(--line);
  padding-bottom: 0.85rem;
}
.found-heading h2 {
  margin: 0;
  font-size: clamp(1.6rem, 3vw, 2.3rem);
}
.found-heading span {
  font-size: 0.88rem;
}
.works {
  list-style: none;
  margin: 0;
  padding: 0;
}
.work {
  display: grid;
  grid-template-columns: 58px minmax(0, 1fr) auto;
  align-items: center;
  gap: 1.25rem;
  padding: 1rem 0.15rem;
  border-bottom: 1px solid var(--line);
}
.cover {
  display: grid;
  place-items: center;
  width: 58px;
  height: 82px;
  overflow: hidden;
  background: #e8ebdf;
  color: #64765d;
  border-radius: 3px;
}
.cover img {
  display: block;
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.cover svg {
  width: 27px;
  height: 27px;
}
.work-info {
  overflow-wrap: anywhere;
}
.work-info h3 {
  margin: 0 0 0.35rem;
  font-size: clamp(1.2rem, 2.3vw, 1.55rem);
}
.work-info p {
  margin: 0;
  font-size: 0.89rem;
}
.work-info .error {
  margin-top: 0.5rem;
}
.work-action svg {
  width: 16px;
  height: 16px;
}
@media (max-width: 650px) {
  .lookup {
    grid-template-columns: 1fr;
  }
  .lookup .btn {
    justify-self: start;
  }
  .work {
    grid-template-columns: 50px minmax(0, 1fr);
    gap: 0.65rem 0.85rem;
  }
  .cover {
    width: 50px;
    height: 72px;
  }
  .work-action {
    grid-column: 2;
  }
}
</style>
