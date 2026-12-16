<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { jsonBody, listAll, logout, readableError, request, user } from '../api'
import type { Author, Favorite, ReadingStatus, Recommendation } from '../api'
import { readingStatuses } from '../reading'

const route = useRoute()
const router = useRouter()
const tabs = [
  { id: 'shelf', label: 'Избранное' },
  { id: 'recommendations', label: 'Рекомендации' },
  { id: 'profile', label: 'Профиль' },
] as const
const tab = computed(
  () => tabs.find((entry) => entry.id === route.query.tab)?.id ?? 'shelf',
)
const filter = ref<ReadingStatus | ''>('')
const favorites = ref<Favorite[]>([])
const recommendations = ref<Recommendation[]>([])
const recommendationPageSize = 20
const recommendationPage = computed(() => {
  const raw = route.query.page
  if (typeof raw !== 'string' || !/^[1-9]\d*$/.test(raw)) return 1
  const page = Number(raw)
  return Number.isSafeInteger((page - 1) * recommendationPageSize) ? page : 1
})
const hasNextPage = ref(false)
const authors = ref<Record<number, string>>({})
const visible = computed(() =>
  favorites.value.filter(
    (entry) => !filter.value || entry.reading_status === filter.value,
  ),
)
const error = ref('')
const loading = ref(false)
const busyId = ref<number | null>(null)
const busyPassword = ref(false)
const passwordError = ref('')
const oldPassword = ref('')
const newPassword = ref('')
let loadId = 0

async function loadTab() {
  const turn = ++loadId
  favorites.value = []
  recommendations.value = []
  hasNextPage.value = false
  busyId.value = null
  error.value = ''
  loading.value = false
  if (!user.value || tab.value === 'profile') return
  loading.value = true
  try {
    if (tab.value === 'recommendations') {
      // One extra row tells the UI whether to offer the next page.
      const offset = (recommendationPage.value - 1) * recommendationPageSize
      const page = await request<Recommendation[]>(
        `/recommendations?offset=${offset}&limit=${recommendationPageSize + 1}`,
      )
      if (turn === loadId) {
        recommendations.value = page.slice(0, recommendationPageSize)
        hasNextPage.value = page.length > recommendationPageSize
      }
      return
    }
    const [writers, items] = await Promise.all([
      listAll<Author>('/authors'),
      listAll<Favorite>('/favorites'),
    ])
    if (loadId !== turn) return
    authors.value = Object.fromEntries(
      writers.map((author) => [author.id, author.full_name]),
    )
    favorites.value = items
  } catch (reason) {
    if (loadId === turn) error.value = readableError(reason)
  } finally {
    if (loadId === turn) loading.value = false
  }
}

function changeRecommendationPage(step: number) {
  const page = recommendationPage.value + step
  void router.push({ query: { ...route.query, page: page > 1 ? String(page) : undefined } })
}

watch([tab, recommendationPage, () => user.value?.id], loadTab, { immediate: true })
watch(tab, () => {
  oldPassword.value = ''
  newPassword.value = ''
  passwordError.value = ''
})

async function updateEntry(entry: Favorite, event?: Event) {
  if (busyId.value !== null) return
  const selector = event?.target as HTMLSelectElement | undefined
  if (
    !selector &&
    !window.confirm(`Убрать «${entry.book.title}» из избранного?`)
  )
    return
  const turn = loadId
  busyId.value = entry.id
  error.value = ''
  try {
    if (selector) {
      const updated = await request<Favorite>(
        `/favorites/${entry.id}`,
        jsonBody('PATCH', { reading_status: selector.value }),
      )
      if (turn === loadId)
        favorites.value = favorites.value.map((item) =>
          item.id === entry.id ? updated : item,
        )
    } else {
      await request(`/favorites/${entry.id}`, { method: 'DELETE' })
      if (turn === loadId)
        favorites.value = favorites.value.filter((item) => item.id !== entry.id)
    }
  } catch (reason) {
    if (turn === loadId) {
      error.value = readableError(reason)
      if (selector) selector.value = entry.reading_status
    }
  } finally {
    if (turn === loadId) busyId.value = null
  }
}

async function changePassword() {
  if (busyPassword.value) return
  busyPassword.value = true
  passwordError.value = ''
  try {
    await request(
      '/auth/password',
      jsonBody('PATCH', {
        old_password: oldPassword.value,
        new_password: newPassword.value,
      }),
    )
    logout()
    await router.replace({ path: '/login', query: { changed: '1' } })
  } catch (reason) {
    passwordError.value = readableError(reason)
  } finally {
    busyPassword.value = false
  }
}

async function exit() {
  logout()
  await router.replace('/')
}
</script>

<template>
  <main class="page account-page">
    <RouterLink class="backlink" to="/">← В каталог</RouterLink>
    <template v-if="user">
      <h1 class="page-title">Моя библиотека</h1>
      <nav class="account-tabs" aria-label="Личный кабинет">
        <RouterLink
          v-for="item in tabs"
          :key="item.id"
          :class="{ selected: item.id === tab }"
          :aria-current="item.id === tab ? 'page' : undefined"
          :to="{
            path: '/account',
            query: item.id === 'shelf' ? {} : { tab: item.id },
          }"
          >{{ item.label }}</RouterLink
        >
      </nav>
      <div v-if="error && tab !== 'recommendations'" class="error" role="alert">
        {{ error }} <button class="btn ghost" @click="loadTab">Обновить</button>
      </div>
      <p v-if="loading && tab !== 'recommendations'" class="muted" role="status">Загружаем книги…</p>
      <section
        v-else-if="tab === 'shelf' && (favorites.length || !error)"
        class="shelf-section"
      >
        <div class="section-head">
          <h2>
            Избранное <small>{{ favorites.length }}</small>
          </h2>
          <label class="field status-filter"
            >Статус чтения
            <select v-model="filter">
              <option value="">Все статусы</option>
              <option
                v-for="(label, value) in readingStatuses"
                :key="value"
                :value="value"
              >
                {{ label }}
              </option>
            </select>
          </label>
        </div>
        <div v-if="!visible.length" class="panel empty-shelf">
          <p>
            {{
              favorites.length
                ? 'Книг с таким статусом пока нет.'
                : 'В избранном пока нет книг.'
            }}
          </p>
          <button
            v-if="favorites.length"
            class="btn ghost"
            @click="filter = ''"
          >
            Показать все статусы
          </button>
          <RouterLink v-else class="btn primary" to="/"
            >Перейти в каталог</RouterLink
          >
        </div>
        <ul v-else class="shelf-list">
          <li v-for="entry in visible" :key="entry.id">
            <div class="entry-text">
              <RouterLink class="entry-title" :to="`/books/${entry.book_id}`">{{
                entry.book.title
              }}</RouterLink>
              <p class="muted">
                {{ authors[entry.book.author_id] }} ·
                {{ entry.book.publication_year }}
              </p>
            </div>
            <select
              class="entry-status"
              :aria-label="`Статус чтения книги «${entry.book.title}»`"
              :value="entry.reading_status"
              :disabled="busyId !== null"
              @change="updateEntry(entry, $event)"
            >
              <option
                v-for="(label, value) in readingStatuses"
                :key="value"
                :value="value"
              >
                {{ label }}
              </option>
            </select>
            <button
              class="btn ghost remove-book"
              :aria-label="`Убрать «${entry.book.title}» из избранного`"
              :disabled="busyId !== null"
              @click="updateEntry(entry)"
            >
              Убрать
            </button>
          </li>
        </ul>
      </section>
      <section v-else-if="tab === 'recommendations'" class="shelf-section">
        <h2>Рекомендации</h2>
        <p v-if="loading" class="muted" role="status">Загружаем книги…</p>
        <div v-else-if="error" class="error" role="alert">
          {{ error }} <button class="btn ghost" @click="loadTab">Обновить</button>
        </div>
        <p v-else-if="!recommendations.length && recommendationPage > 1" class="muted">
          На этой странице больше нет книг.
        </p>
        <div v-else-if="!recommendations.length" class="panel empty-shelf">
          <p>
            Пока нет подходящих книг. Отметьте книгу как прочитанную или оцените
            понравившуюся книгу на 4 или 5 звёзд.
          </p>
          <RouterLink class="btn ghost" to="/"
            >Перейти в каталог</RouterLink
          >
        </div>
        <ul v-else class="shelf-list">
          <li v-for="book in recommendations" :key="book.id">
            <div class="entry-text">
              <RouterLink class="entry-title" :to="`/books/${book.id}`">{{
                book.title
              }}</RouterLink>
              <p class="muted">
                {{ book.author_name }} · {{ book.publication_year }}
              </p>
              <p v-for="reason in book.reasons" :key="reason" class="recommendation-reason">{{ reason }}</p>
            </div>
            <RouterLink class="btn ghost" :to="`/books/${book.id}`"
              >Открыть книгу</RouterLink
            >
          </li>
        </ul>
        <nav
          v-if="recommendationPage > 1 || hasNextPage"
          aria-label="Страницы рекомендаций"
        >
          <button v-if="recommendationPage > 1" class="btn ghost" :disabled="loading"
            @click="changeRecommendationPage(-1)">Назад</button>
          <button v-if="hasNextPage" class="btn ghost" :disabled="loading"
            @click="changeRecommendationPage(1)">Дальше</button>
        </nav>
      </section>
      <section v-else-if="tab === 'profile'" class="profile-section">
        <div class="panel profile-details">
          <h2>Профиль</h2>
          <dl>
            <dt>Имя</dt>
            <dd>{{ user.first_name }} {{ user.last_name }}</dd>
            <dt>Логин</dt>
            <dd>{{ user.username }}</dd>
          </dl>
          <button class="btn ghost" @click="exit">Выйти из аккаунта</button>
        </div>
        <form class="panel stack" @submit.prevent="changePassword">
          <h2>Смена пароля</h2>
          <label class="field"
            >Текущий пароль<input
              v-model="oldPassword"
              type="password"
              required
              minlength="8"
              maxlength="128"
              autocomplete="current-password"
          /></label>
          <label class="field"
            >Новый пароль<input
              v-model="newPassword"
              type="password"
              required
              minlength="8"
              maxlength="128"
              autocomplete="new-password"
          /></label>
          <p v-if="passwordError" class="error" role="alert">
            {{ passwordError }}
          </p>
          <button class="btn primary" :disabled="busyPassword">
            {{ busyPassword ? 'Сохраняем…' : 'Изменить пароль' }}
          </button>
        </form>
      </section>
    </template>
    <div v-else class="panel stack">
      <h1 class="page-title">Моя библиотека</h1>
      <RouterLink
        class="btn primary"
        :to="{ path: '/login', query: { next: route.fullPath } }"
        >Войти в аккаунт</RouterLink
      >
    </div>
  </main>
</template>

<style scoped>
.account-page > .page-title {
  margin: 1.5rem 0 1.2rem;
}
.account-tabs {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem 1.5rem;
  border-bottom: 1px solid #d5d3c7;
  margin-bottom: 2rem;
}
.account-tabs a {
  padding: 0.8rem 0;
  color: #65675e;
  text-decoration: none;
  border-bottom: 2px solid transparent;
}
.account-tabs a.selected {
  color: #244b3e;
  border-color: currentColor;
  font-weight: 600;
}
.account-page h2 {
  font:
    400 clamp(1.7rem, 3vw, 2.2rem) / 1.15 var(--serif);
  margin: 0 0 1rem;
}
.account-page small {
  vertical-align: middle;
  font: 0.9rem sans-serif;
  color: #686a62;
  margin-inline-start: 0.3rem;
}
.section-head {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  justify-content: space-between;
  gap: 0.7rem;
  margin-bottom: 1rem;
}
.section-head h2 {
  margin: 0;
}
.recommendation-reason {
  color: var(--green);
}
.status-filter {
  max-width: 13rem;
}
.shelf-list {
  list-style: none;
  padding: 0;
  margin: 0;
}
.shelf-list li {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 1rem;
  padding: 1.25rem 0;
  border-top: 1px solid #d5d3c7;
}
.entry-text {
  flex: 1 1 17rem;
  min-width: 0;
  overflow-wrap: anywhere;
}
.entry-title {
  text-decoration: none;
  font:
    400 1.55rem/1.2 var(--serif);
}
.entry-title:hover {
  text-decoration: underline;
}
.entry-text p {
  margin: 0.4rem 0 0;
  font-size: 0.9rem;
}
.entry-status {
  width: auto;
  max-width: 100%;
}
.empty-shelf p {
  margin: 0 0 1.2rem;
  max-width: 50rem;
}
.profile-section {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 1.5rem;
  align-items: start;
}
.profile-details dt {
  font-size: 0.85rem;
  color: #65675e;
}
.profile-details dd {
  margin: 0.3rem 0 1.1rem;
  overflow-wrap: anywhere;
}
@media (max-width: 700px) {
  .profile-section {
    grid-template-columns: 1fr;
  }
  .shelf-list li {
    gap: 0.6rem;
  }
  .entry-text {
    flex-basis: 100%;
  }
}
</style>
