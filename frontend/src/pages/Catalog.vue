<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { isNavigationFailure, NavigationFailureType, useRoute, useRouter } from 'vue-router'
import {
  listAll,
  readableError,
  request,
  type Author,
  type Book,
  type Category,
} from '../api'
import { authorLabels } from '../authors'
import BookCover from '../components/BookCover.vue'
import Icon from '../components/Icon.vue'

const route = useRoute(),
  router = useRouter()
const search = ref(''),
  year = ref('')
const mode = ref<'grid' | 'list'>('grid')
const books = ref<Book[]>([]),
  authors = ref<Author[]>([]),
  categories = ref<Category[]>([])
const loading = ref(true),
  error = ref(''),
  referenceError = ref('')
const hasNext = ref(false)
const pageSize = 12
const section = ref<HTMLElement>()
const query = (name: string) =>
  typeof route.query[name] === 'string' ? (route.query[name] as string) : ''
const page = computed(() =>
  Math.min(1_000_000, Math.max(1, Number.parseInt(query('page'), 10) || 1)),
)
const filtered = computed(() =>
  ['search', 'author', 'category', 'year'].some((k) => query(k)),
)
const authorNames = computed(() => authorLabels(authors.value))
const categoryNames = computed(
  () => new Map(categories.value.map((c) => [c.id, c.name])),
)
let requestId = 0
let referenceRequestId = 0

async function loadBooks() {
  const id = ++requestId
  loading.value = true
  error.value = ''
  const params = new URLSearchParams({
    offset: String((page.value - 1) * pageSize),
    limit: String(pageSize + 1),
  })
  for (const [param, key] of [
    ['search', 'search'],
    ['author_id', 'author'],
    ['category_id', 'category'],
    ['publication_year', 'year'],
  ]) {
    if (query(key)) params.set(param, query(key))
  }
  try {
    const rows = await request<Book[]>('/books?' + params)
    if (requestId === id) {
      books.value = rows.slice(0, pageSize)
      hasNext.value = rows.length > pageSize
    }
  } catch (reason) {
    if (id === requestId) error.value = readableError(reason)
  } finally {
    if (id === requestId) loading.value = false
  }
}

async function references() {
  const id = ++referenceRequestId
  referenceError.value = ''
  try {
    const [writers, genres] = await Promise.all([
      listAll<Author>('/authors'),
      listAll<Category>('/categories'),
    ])
    if (id === referenceRequestId) {
      authors.value = writers
      categories.value = genres
    }
  } catch (reason) {
    if (id === referenceRequestId) referenceError.value = readableError(reason)
  }
}

watch(
  () => route.fullPath,
  () => {
    search.value = query('search')
    year.value = query('year')
    void loadBooks()
  },
  { immediate: true },
)
onMounted(references)

async function setQuery(name: string, value: string) {
  const updated = { ...route.query }
  if (name !== 'page') delete updated.page
  if (value) updated[name] = value
  else delete updated[name]
  const result = await router.push({ path: '/', query: updated })
  if (isNavigationFailure(result, NavigationFailureType.duplicated)) await loadBooks()
}
function chosen(event: Event) {
  return (event.target as HTMLSelectElement).value
}
async function find() {
  await Promise.all([references(), setQuery('search', search.value.trim())])
  section.value?.scrollIntoView({ block: 'start' })
}
</script>

<template>
  <main class="page catalog-page">
    <section class="hero">
      <img
        class="hero-photo"
        src="/library-still-life.jpg"
        alt=""
        fetchpriority="high"
      />
      <div class="hero-content">
        <h1>Электронная<br /><em>библиотека</em></h1>
        <p>Найдите книгу для чтения и соберите свою полку избранного.</p>
        <form class="search-form" role="search" @submit.prevent="find">
          <Icon name="search" /><input
            type="search"
            aria-label="Поиск по названию"
            placeholder="Поиск по названию книги"
            v-model="search"
            maxlength="250"
          />
          <button type="submit" aria-label="Искать">
            <Icon name="arrow" />
          </button>
        </form>
      </div>
    </section>
    <section
      ref="section"
      class="catalog-section"
      aria-labelledby="catalog-heading"
    >
      <div class="catalog-head">
        <h2 id="catalog-heading">Каталог книг</h2>
        <RouterLink class="btn ghost add-link" to="/manage?tab=books"
          ><Icon name="plus" /> Добавить книгу</RouterLink
        >
      </div>
      <div class="catalog-tools">
        <span class="filters-label"><Icon name="filter" /> Фильтры</span>
        <select
          aria-label="Фильтр по автору"
          :value="query('author')"
          @change="setQuery('author', chosen($event))"
        >
          <option value="">Все авторы</option>
          <option v-for="a in authors" :value="a.id" :key="a.id">
            {{ authorNames.get(a.id) }}
          </option>
        </select>
        <select
          aria-label="Фильтр по категории"
          :value="query('category')"
          @change="setQuery('category', chosen($event))"
        >
          <option value="">Все категории</option>
          <option v-for="c in categories" :value="c.id" :key="c.id">
            {{ c.name }}
          </option>
        </select>
        <input
          aria-label="Фильтр по году издания"
          placeholder="Год издания"
          type="number"
          min="1"
          max="9999"
          step="1"
          v-model="year"
          @change="
            ($event.target as HTMLInputElement).reportValidity() &&
            setQuery('year', String(year))
          "
        />
        <div class="view-toggle" aria-label="Вид каталога">
          <button
            title="Плитка"
            aria-label="Плитка"
            :aria-pressed="mode === 'grid'"
            @click="mode = 'grid'"
          >
            <Icon name="grid" /></button
          ><button
            title="Список"
            aria-label="Список"
            :aria-pressed="mode === 'list'"
            @click="mode = 'list'"
          >
            <Icon name="list" />
          </button>
        </div>
      </div>
      <div v-if="filtered" class="active-filters">
        <span v-if="query('search')">Поиск «{{ query('search') }}»</span
        ><RouterLink to="/">Сбросить фильтры</RouterLink>
      </div>
      <div v-if="referenceError" class="error" role="alert">
        {{ referenceError }}
        <button @click="references">Обновить фильтры</button>
      </div>
      <div v-if="error" class="panel error" role="alert">
        {{ error }}
        <button class="btn ghost" @click="loadBooks">Повторить</button>
      </div>
      <p v-else-if="loading" class="muted" role="status">Загружаем каталог…</p>
      <div v-else-if="!books.length" class="empty-catalog">
        <div class="empty-mark"><Icon name="catalog" /></div>
        <div>
          <h3>
            {{
              filtered || page > 1 ? 'Книги не найдены' : 'Каталог пока пуст'
            }}
          </h3>
          <p>
            {{
              filtered || page > 1
                ? 'Попробуйте изменить запрос или параметры поиска.'
                : 'Добавьте первую книгу, чтобы начать собирать библиотеку.'
            }}
          </p>
        </div>
        <RouterLink v-if="filtered || page > 1" class="text-action" to="/"
          >Весь каталог <Icon name="arrow"
        /></RouterLink>
        <RouterLink v-else class="text-action" to="/manage?tab=books"
          >Открыть редактор <Icon name="arrow"
        /></RouterLink>
      </div>
      <div v-else class="book-results" :class="mode">
        <RouterLink
          v-for="book in books"
          :key="book.id"
          class="book-card"
          :to="'/books/' + book.id"
        >
          <div class="cover-stage">
            <BookCover :book="book" :author="authorNames.get(book.author_id)" />
          </div>
          <div class="card-info">
            <span class="card-category"
              >{{ categoryNames.get(book.category_id) }} ·
              {{ book.publication_year }}</span
            >
            <h3>{{ book.title }}</h3>
            <p>{{ authorNames.get(book.author_id) }}</p>
            <span v-if="book.average_rating != null" class="rating"
              ><Icon name="star" /> {{ book.average_rating.toFixed(1) }}</span
            >
          </div>
        </RouterLink>
      </div>
      <nav
        v-if="!loading && !error && (page > 1 || hasNext)"
        class="pagination"
        aria-label="Страницы каталога"
      >
        <button
          class="btn ghost"
          :disabled="page === 1"
          @click="setQuery('page', String(page - 1))"
        >
          Назад
        </button>
        <span>Страница {{ page }}</span
        ><button
          class="btn ghost"
          :disabled="!hasNext"
          @click="setQuery('page', String(page + 1))"
        >
          Далее
        </button>
      </nav>
    </section>
  </main>
</template>
