<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ApiError, jsonBody, listAll, readableError, request } from '../api'
import type { Author, Book, Category } from '../api'
import { authorLabels } from '../authors'

type Tab = 'books' | 'authors' | 'categories'
type Entry = Book | Author | Category
type FieldValues = Record<string, string | number>

const fieldLabels: Record<string, string> = {
  title: 'Название', name: 'Название', full_name: 'Имя автора',
  author_id: 'Автор', category_id: 'Категория',
  publication_year: 'Год издания', birth_year: 'Год рождения', description: 'Описание',
}

const labels = {
  books: {
    list: 'Книги',
    add: 'Добавить книгу',
    edit: 'Редактировать книгу',
    empty: 'В каталоге пока нет книг.',
  },
  authors: {
    list: 'Авторы',
    add: 'Добавить автора',
    edit: 'Редактировать автора',
    empty: 'В каталоге пока нет авторов.',
  },
  categories: {
    list: 'Категории',
    add: 'Добавить категорию',
    edit: 'Редактировать категорию',
    empty: 'В каталоге пока нет категорий.',
  },
} as const
const tabs: Tab[] = ['books', 'authors', 'categories']
const route = useRoute()
const tab = computed<Tab>(() => {
  const value = route.query.tab
  return value === 'authors' || value === 'categories' ? value : 'books'
})
const books = ref<Book[]>([])
const authors = ref<Author[]>([])
const categories = ref<Category[]>([])
const loading = ref(true)
const loadError = ref('')
const notice = ref('')
const dialog = ref<HTMLDialogElement | null>(null)
const action = ref<'edit' | 'delete'>('edit')
const current = ref<Entry | null>(null)
const pending = ref(false)
const actionError = ref('')
const conflicts = ref<FieldValues>({})
const form = reactive({
  name: '',
  year: '',
  description: '',
  authorId: '',
  categoryId: '',
})

const entries = computed<Entry[]>(() => {
  if (tab.value === 'authors') return authors.value
  if (tab.value === 'categories') return categories.value
  return books.value
})
const authorNames = computed(() => authorLabels(authors.value))
const categoryNames = computed(
  () =>
    new Map(categories.value.map((category) => [category.id, category.name])),
)
const missingParents = computed(
  () =>
    tab.value === 'books' &&
    (!authors.value.length || !categories.value.length),
)

function nameOf(entry: Entry): string {
  if ('title' in entry) return entry.title
  if ('full_name' in entry) return authorNames.value.get(entry.id) ?? entry.full_name
  return entry.name
}

function contextOf(entry: Entry): string {
  if ('title' in entry)
    return [
      authorNames.value.get(entry.author_id),
      categoryNames.value.get(entry.category_id),
      entry.publication_year,
    ]
      .filter(Boolean)
      .join(' · ')
  if ('birth_year' in entry && nameOf(entry) === entry.full_name)
    return `Год рождения · ${entry.birth_year}`
  return ''
}

function loadChoices() {
  return Promise.all([listAll<Author>('/authors'), listAll<Category>('/categories')])
}

async function reload() {
  loading.value = true
  loadError.value = ''
  try {
    const [bookList, [authorList, categoryList]] = await Promise.all([
      listAll<Book>('/books'), loadChoices(),
    ])
    books.value = bookList
    authors.value = authorList
    categories.value = categoryList
  } catch (error) {
    loadError.value = readableError(error)
  } finally {
    loading.value = false
  }
}

function fieldValues(entry: Entry): FieldValues {
  if ('title' in entry) {
    const { title, description, author_id, category_id, publication_year } = entry
    return { title, description, author_id, category_id, publication_year }
  }
  if ('full_name' in entry) return { full_name: entry.full_name, birth_year: entry.birth_year }
  return { name: entry.name }
}

function loadForm(values: FieldValues) {
  form.name = String(values.title ?? values.full_name ?? values.name ?? '')
  form.year = String(values.birth_year ?? values.publication_year ?? '')
  form.description = String(values.description ?? '')
  form.authorId = String(values.author_id ?? '')
  form.categoryId = String(values.category_id ?? '')
}

function openEditor(entry: Entry | null = null) {
  action.value = 'edit'
  current.value = entry
  actionError.value = ''
  conflicts.value = {}
  notice.value = ''
  loadForm(entry ? fieldValues(entry) : {})
  dialog.value?.showModal()
}

function confirmRemoval(entry: Entry) {
  action.value = 'delete'
  conflicts.value = {}
  current.value = entry
  notice.value = ''
  actionError.value = ''
  dialog.value?.showModal()
}

function draft(): FieldValues {
  if (tab.value === 'authors')
    return { full_name: form.name, birth_year: Number(form.year) }
  if (tab.value === 'categories') return { name: form.name }
  return {
    title: form.name,
    publication_year: Number(form.year),
    description: form.description,
    author_id: Number(form.authorId),
    category_id: Number(form.categoryId),
  }
}

function currentValue(field: string, value: string | number): string {
  if (field === 'author_id') return authorNames.value.get(Number(value)) ?? String(value)
  if (field === 'category_id') return categoryNames.value.get(Number(value)) ?? String(value)
  return String(value)
}

async function showLatestEntry(latest: Entry) {
  if ('title' in latest) {
    // The other editor may have created an author or category while this form was open.
    const [writers, genres] = await loadChoices()
    authors.value = writers
    categories.value = genres
  }
  const rows: Entry[] = 'title' in latest ? books.value
    : 'full_name' in latest ? authors.value : categories.value
  const index = rows.findIndex(row => row.id === latest.id)
  if (index !== -1) rows[index] = latest
  current.value = latest
}

async function saveEdit(path: string, entry: Entry) {
  const original = fieldValues(entry)
  const changes = Object.fromEntries(
    Object.entries(draft()).filter(([key, value]) => value !== original[key]),
  )
  const keys = Object.keys(changes)
  if (keys.length === 0) return true
  const expected = Object.fromEntries(keys.map((key) => [key, original[key]]))
  try {
    await request<Entry>(path, jsonBody('PATCH', { ...changes, expected }))
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error
    const latest = await request<Entry>(path)
    const saved = fieldValues(latest)
    const disputed = keys.filter((key) => saved[key] !== expected[key])
    // A uniqueness conflict has its own message and does not change the draft.
    if (!disputed.length) throw error
    await showLatestEntry(latest)
    loadForm({ ...saved, ...changes })
    conflicts.value = Object.fromEntries(disputed.map((key) => [key, saved[key]]))
    actionError.value = 'Эти поля уже изменили. Сверьте черновик с актуальными значениями.'
    return false
  }
  return true
}

async function remove(path: string, entry: Entry) {
  const expected = fieldValues(entry)
  try {
    await request<void>(path + '?if_unchanged=true', jsonBody('DELETE', expected))
    return true
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 412) throw error
    const latest = await request<Entry>(path)
    await showLatestEntry(latest)
    const saved = fieldValues(latest)
    const changed = Object.entries(saved).filter(([key, value]) => value !== expected[key])
    // A second editor may have restored the old values since the rejected request.
    conflicts.value = changed.length ? Object.fromEntries(changed) : saved
    actionError.value = 'Запись изменилась. Сверьте актуальные значения и подтвердите удаление.'
    return false
  }
}

async function submit() {
  if (pending.value) return
  pending.value = true
  actionError.value = ''
  const entry = current.value
  const path = '/' + tab.value + (entry ? '/' + entry.id : '')
  const name =
    action.value === 'delete' && entry ? nameOf(entry) : form.name.trim()
  try {
    if (action.value === 'delete') {
      if (!entry || !(await remove(path, entry))) return
      notice.value = `Запись «${name}» удалена.`
    } else {
      if (entry) {
        if (!(await saveEdit(path, entry))) return
      } else {
        await request<Entry>(path, jsonBody('POST', draft()))
      }
      notice.value = `Запись «${name}» сохранена.`
    }
    dialog.value?.close()
    await reload()
  } catch (error) {
    actionError.value = readableError(error)
  } finally {
    pending.value = false
  }
}
watch(tab, () => {
  notice.value = ''
  dialog.value?.close()
})
onMounted(reload)
</script>

<template>
  <main class="page manage-page">
    <RouterLink class="backlink" to="/">← В каталог</RouterLink>
    <h1 class="page-title">Управление каталогом</h1>
    <nav class="manage-nav" aria-label="Разделы каталога">
      <RouterLink
        v-for="key in tabs"
        :key="key"
        :to="{ path: '/manage', query: { tab: key } }"
        :aria-current="key === tab ? 'page' : undefined"
        :class="{ selected: key === tab }"
      >
        {{ labels[key].list }}
      </RouterLink>
    </nav>

    <div role="status" aria-live="polite">
      <p v-if="notice" class="manage-notice">{{ notice }}</p>
      <p v-if="loading" class="muted">Загружаем каталог…</p>
    </div>
    <div v-if="loadError" class="panel stack">
      <p class="error" role="alert">{{ loadError }}</p>
      <button class="btn ghost" type="button" @click="reload">
        Попробовать ещё раз
      </button>
    </div>
    <section
      v-else-if="!loading"
      class="panel manage-list"
      :aria-label="labels[tab].list"
    >
      <div class="manage-toolbar">
        <h2>
          {{ labels[tab].list }}
          <span class="muted">({{ entries.length }})</span>
        </h2>
        <div class="manage-actions">
          <RouterLink v-if="tab === 'books'" to="/discover" class="btn ghost"
            >Импорт из Open Library</RouterLink
          >
          <button
            class="btn primary"
            type="button"
            :disabled="missingParents"
            @click="openEditor()"
          >
            {{ labels[tab].add }}
          </button>
        </div>
      </div>
      <p v-if="missingParents" class="parent-hint">
        Чтобы добавить книгу, сначала создайте
        <RouterLink v-if="!authors.length" to="/manage?tab=authors"
          >автора</RouterLink
        >
        <template v-if="!authors.length && !categories.length"> и </template>
        <RouterLink v-if="!categories.length" to="/manage?tab=categories"
          >категорию</RouterLink
        >.
      </p>
      <p v-if="!entries.length" class="muted manage-empty">
        {{ labels[tab].empty }}
      </p>
      <ul v-else class="manage-rows">
        <li v-for="entry in entries" :key="entry.id">
          <div class="manage-row-label">
            <RouterLink v-if="'title' in entry" :to="'/books/' + entry.id">{{
              nameOf(entry)
            }}</RouterLink>
            <strong v-else>{{ nameOf(entry) }}</strong>
            <div v-if="contextOf(entry)" class="muted">
              {{ contextOf(entry) }}
            </div>
          </div>
          <div class="manage-actions">
            <button
              type="button"
              class="btn ghost"
              :aria-label="'Изменить «' + nameOf(entry) + '»'"
              @click="openEditor(entry)"
            >
              Изменить
            </button>
            <button
              type="button"
              class="btn ghost danger-text"
              :aria-label="'Удалить «' + nameOf(entry) + '»'"
              @click="confirmRemoval(entry)"
            >
              Удалить
            </button>
          </div>
        </li>
      </ul>
    </section>

    <dialog
      ref="dialog"
      class="manage-dialog"
      aria-labelledby="manage-dialog-title"
      @cancel="pending && $event.preventDefault()"
    >
      <h2 id="manage-dialog-title">
        {{
          action === 'delete'
            ? 'Удалить запись?'
            : current
              ? labels[tab].edit
              : labels[tab].add
        }}
      </h2>
      <form class="stack" @submit.prevent="submit">
        <template v-if="action === 'delete' && current">
          <p>«{{ nameOf(current) }}» будет удалена из каталога.</p>
          <p v-if="tab === 'books'" class="muted">
            Отзывы и записи об этой книге в избранном также будут удалены.
          </p>
        </template>
        <fieldset v-else :disabled="pending" class="editor-fields">
          <label class="field">
            {{ tab === 'authors' ? 'Имя автора' : 'Название' }}
            <input
              v-model="form.name"
              required
              :maxlength="tab === 'books' ? 250 : tab === 'authors' ? 200 : 100"
            />
          </label>
          <template v-if="tab === 'books'">
            <label class="field">
              Автор
              <select v-model="form.authorId" aria-label="Автор" required>
                <option disabled value="">Выберите автора</option>
                <option
                  v-for="author in authors"
                  :key="author.id"
                  :value="String(author.id)"
                >
                  {{ authorNames.get(author.id) }}
                </option>
              </select>
            </label>
            <label class="field">
              Категория
              <select v-model="form.categoryId" aria-label="Категория" required>
                <option disabled value="">Выберите категорию</option>
                <option
                  v-for="category in categories"
                  :key="category.id"
                  :value="String(category.id)"
                >
                  {{ category.name }}
                </option>
              </select>
            </label>
          </template>
          <label v-if="tab !== 'categories'" class="field">
            {{ tab === 'books' ? 'Год издания' : 'Год рождения' }}
            <input
              v-model="form.year"
              type="number"
              min="1"
              max="9999"
              step="1"
              required
            />
          </label>
          <label v-if="tab === 'books'" class="field">
            Описание
            <textarea
              v-model="form.description"
              maxlength="10000"
              rows="4"
              required
            ></textarea>
          </label>
        </fieldset>
        <p v-if="actionError" class="error" role="alert">{{ actionError }}</p>
        <dl v-if="Object.keys(conflicts).length" class="edit-conflicts">
          <div v-for="(value, key) in conflicts" :key="key">
            <dt>{{ fieldLabels[key] }} в каталоге</dt>
            <dd>{{ currentValue(key, value) }}</dd>
          </div>
        </dl>
        <div class="manage-actions dialog-actions">
          <button
            type="button"
            class="btn ghost"
            :disabled="pending"
            @click="dialog?.close()"
          >
            Отмена
          </button>
          <button
            type="submit"
            class="btn primary"
            :class="{ 'danger-button': action === 'delete' }"
            :disabled="pending"
          >
            {{
              pending
                ? 'Подождите…'
                : action === 'delete'
                  ? Object.keys(conflicts).length ? 'Удалить после сверки' : 'Удалить'
                  : Object.keys(conflicts).length
                    ? 'Сохранить после сверки'
                    : 'Сохранить'
            }}
          </button>
        </div>
      </form>
    </dialog>
  </main>
</template>

<style scoped>
.manage-page h2 {
  margin: 0;
  font-size: 1.5rem;
}
.manage-nav {
  display: flex;
  flex-wrap: wrap;
  gap: 0.4rem 1.3rem;
  margin: 0.5rem 0 1.6rem;
  border-bottom: 1px solid #d6cdc0;
}
.manage-nav a {
  padding: 0.8rem 0;
  color: inherit;
  text-decoration: none;
  border-bottom: 2px solid transparent;
}
.manage-nav a.selected {
  border-color: currentColor;
  font-weight: 650;
}
.manage-toolbar,
.manage-rows li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 1rem;
}
.manage-toolbar {
  flex-wrap: wrap;
}
.manage-toolbar h2 span {
  font-size: 0.85em;
}
.manage-rows {
  list-style: none;
  margin: 1.2rem 0 0;
  padding: 0;
}
.manage-rows li {
  border-top: 1px solid #ded7ca;
  padding: 1.1rem 0;
}
.manage-row-label {
  overflow-wrap: anywhere;
  min-width: 0;
}
.manage-row-label a,
.parent-hint a {
  color: inherit;
  text-underline-offset: 0.2em;
}
.manage-row-label a,
.manage-row-label strong {
  font-weight: 600;
}
.manage-row-label .muted {
  font-size: 0.86rem;
  margin-top: 0.35rem;
}
.manage-empty {
  padding-top: 1rem;
}
.manage-actions {
  display: flex;
  gap: 0.5rem;
  flex-wrap: wrap;
}
.manage-notice {
  padding: 0.75rem 1rem;
  border-left: 3px solid #4f7356;
  background: #eaf1e7;
  color: #35503b;
}
.manage-dialog {
  box-sizing: border-box;
  width: min(94vw, 32rem);
  padding: clamp(1.25rem, 3vw, 2rem);
  max-height: 90dvh;
  border: 1px solid #d6cdc0;
  border-radius: 12px;
  color: #302f28;
  background: #fcfaf4;
}
.manage-dialog::backdrop {
  background: rgb(26 33 29 / 56%);
}
.manage-dialog h2 {
  margin-bottom: 1.2rem;
}
.manage-dialog p {
  margin: 0;
}
.editor-fields {
  display: grid;
  gap: 1rem;
  min-width: 0;
  margin: 0;
  border: 0;
  padding: 0;
}
.edit-conflicts {
  margin: 0;
  overflow-wrap: anywhere;
}
.edit-conflicts dt {
  font-weight: 600;
}
.edit-conflicts dd {
  margin: 0.25rem 0 0.5rem;
  white-space: pre-line;
}
.dialog-actions {
  justify-content: flex-end;
  margin-top: 0.75rem;
}
.danger-text {
  color: #8e3e32;
}
.btn.danger-button {
  background: #8e3e32;
  color: white;
}
@media (max-width: 560px) {
  .manage-rows li {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
