<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ApiError, jsonBody, readableError, request, user } from '../api'
import type {
  Author,
  BookDetail,
  Category,
  Favorite,
  ReadingStatus,
  Review,
} from '../api'
import { readingStatuses } from '../reading'
import BookCover from '../components/BookCover.vue'

const route = useRoute()
const book = ref<BookDetail | null>(null)
const author = ref('')
const category = ref('')
const favorite = ref<Favorite | null>(null)
const rating = ref<number | null>(null)
const reviewText = ref('')
const loadError = ref('')
const favoriteError = ref('')
const reviewError = ref('')
const reviewMessage = ref('')
const reviewListError = ref('')
const reviewBase = ref<Review>()
const conflict = ref<'none' | 'needsRefresh' | 'ready'>('none')
const loading = ref(true)
const shelfReady = ref(false)
const favoriteBusy = ref(false)
const reviewBusy = ref(false)
const ownReview = computed(() =>
  book.value?.reviews.find((entry) => entry.user_id === user.value?.id),
)
const draftChanged = computed(() =>
  rating.value !== (reviewBase.value?.rating ?? null) ||
  reviewText.value.trim() !== (reviewBase.value?.text ?? ''),
)
const saveLabel = computed(() => {
  if (conflict.value === 'needsRefresh') return 'Загрузить отзыв для сверки'
  if (reviewBusy.value) return 'Сохраняем…'
  if (conflict.value === 'ready') return 'Сохранить после сверки'
  return 'Сохранить отзыв'
})
const loginLink = computed(() => ({
  path: '/login',
  query: { next: route.fullPath },
}))
let revision = 0
let reviewRequest = 0

function fillReview(review: Review | undefined) {
  reviewBase.value = review
  rating.value = review?.rating ?? null
  reviewText.value = review?.text ?? ''
}

async function load() {
  const turn = ++revision
  const bookId = String(route.params.id)
  book.value = null
  favorite.value = null
  loadError.value = ''
  favoriteError.value = ''
  reviewError.value = ''
  reviewMessage.value = ''
  reviewListError.value = ''
  conflict.value = 'none'
  loading.value = true
  favoriteBusy.value = false
  reviewBusy.value = false
  shelfReady.value = false
  fillReview(undefined)
  try {
    const data = await request<BookDetail>(
      `/books/${encodeURIComponent(bookId)}`,
    )
    const [writer, genre] = await Promise.all([
      request<Author>(`/authors/${data.author_id}`),
      request<Category>(`/categories/${data.category_id}`),
    ])
    if (revision !== turn) return
    book.value = data
    author.value = writer.full_name
    category.value = genre.name
    fillReview(ownReview.value)
  } catch (reason) {
    if (revision === turn) loadError.value = readableError(reason)
    return
  } finally {
    if (revision === turn) loading.value = false
  }
  await loadFavorite()
}

async function loadFavorite() {
  if (!book.value || !user.value || favoriteBusy.value) return
  const turn = revision
  favoriteBusy.value = true
  favoriteError.value = ''
  try {
    const items = await request<Favorite[]>(`/favorites?book_id=${book.value.id}&limit=1`)
    if (revision !== turn) return
    favorite.value = items[0] ?? null
    shelfReady.value = true
  } catch (reason) {
    if (revision === turn) favoriteError.value = readableError(reason)
  } finally {
    if (revision === turn) favoriteBusy.value = false
  }
}

watch([() => route.params.id, () => user.value?.id], load, { immediate: true })

async function changeFavorite(status?: ReadingStatus) {
  if (favoriteBusy.value || !book.value || !shelfReady.value) return
  const turn = revision
  favoriteBusy.value = true
  favoriteError.value = ''
  try {
    let saved: Favorite | null
    if (!favorite.value) {
      saved = await request<Favorite>(
        '/favorites',
        jsonBody('POST', { book_id: book.value.id }),
      )
    } else if (status) {
      saved = await request<Favorite>(
        `/favorites/${favorite.value.id}`,
        jsonBody('PATCH', { reading_status: status }),
      )
    } else {
      await request(`/favorites/${favorite.value.id}`, { method: 'DELETE' })
      saved = null
    }
    if (revision === turn) favorite.value = saved
  } catch (reason) {
    if (revision === turn) favoriteError.value = readableError(reason)
  } finally {
    if (revision === turn) favoriteBusy.value = false
  }
}

async function refreshConflictingReview(bookId: number, turn: number) {
  conflict.value = 'needsRefresh'
  const previous = reviewBase.value
  try {
    const latest = await request<BookDetail>(`/books/${bookId}`)
    if (revision !== turn) return
    book.value = latest
    reviewBase.value = ownReview.value
    // Keep each edited field and bring untouched fields up to date.
    if (previous && rating.value === previous.rating) {
      rating.value = ownReview.value?.rating ?? null
    }
    if (previous && reviewText.value.trim() === previous.text) {
      reviewText.value = ownReview.value?.text ?? ''
    }
    conflict.value = 'ready'
    reviewError.value = 'Отзыв изменился в другой вкладке. Сверьте черновик с опубликованным отзывом.'
  } catch (reason) {
    if (revision !== turn) return
    reviewError.value = 'Не удалось загрузить отзыв для сверки. Черновик сохранён в форме. ' + readableError(reason)
  }
}

async function refreshPublishedReviews() {
  if (!book.value) return
  const turn = revision
  const attempt = ++reviewRequest
  reviewListError.value = ''
  try {
    const updated = await request<BookDetail>(`/books/${book.value.id}`)
    if (revision !== turn || reviewRequest !== attempt) return
    book.value = updated
    if (!draftChanged.value) fillReview(ownReview.value)
  } catch (reason) {
    if (revision === turn && reviewRequest === attempt) {
      reviewListError.value = 'Не удалось обновить список отзывов. ' + readableError(reason)
    }
  }
}

async function saveReview() {
  if (!book.value || reviewBusy.value || !rating.value) return
  const turn = revision
  const bookId = book.value.id
  ++reviewRequest
  reviewListError.value = ''
  reviewBusy.value = true
  reviewError.value = ''
  reviewMessage.value = ''
  try {
    if (conflict.value === 'needsRefresh') {
      await refreshConflictingReview(bookId, turn)
      return
    }
    const original = reviewBase.value
    const text = reviewText.value.trim()
    if (original && !draftChanged.value) {
      conflict.value = 'none'
      reviewMessage.value = 'Опубликованный отзыв совпадает с черновиком.'
      return
    }
    const body = original
      ? jsonBody('PATCH', {
          expected: { rating: original.rating, text: original.text },
          ...(rating.value !== original.rating && { rating: rating.value }),
          ...(text !== original.text && { text }),
        })
      : jsonBody('POST', { rating: rating.value, text })
    const saved = await request<Review>(
      `/books/${bookId}/review`, body,
    )
    if (revision !== turn) return
    const reviews = original
      ? book.value.reviews.map((row) => row.id === saved.id ? saved : row)
      : [...book.value.reviews, saved]
    book.value = {
      ...book.value, reviews,
      average_rating: reviews.reduce((sum, row) => sum + row.rating, 0) / reviews.length,
    }
    fillReview(saved)
    conflict.value = 'none'
    reviewMessage.value = 'Отзыв сохранён.'
    void refreshPublishedReviews()
  } catch (reason) {
    if (revision !== turn) return
    if (reason instanceof ApiError && reason.status === 409) {
      await refreshConflictingReview(bookId, turn)
    } else {
      reviewError.value = readableError(reason)
    }
  } finally {
    if (revision === turn) reviewBusy.value = false
  }
}

async function updateStatus(event: Event) {
  const selector = event.target as HTMLSelectElement
  await changeFavorite(selector.value as ReadingStatus)
  if (favorite.value) selector.value = favorite.value.reading_status
}
</script>

<template>
  <main class="page book-page">
    <RouterLink class="backlink" to="/">← В каталог</RouterLink>
    <p v-if="loading" class="muted" role="status">Загружаем книгу…</p>
    <div v-else-if="loadError" class="panel stack">
      <p class="error" role="alert">{{ loadError }}</p>
      <button class="btn ghost" @click="load">Попробовать снова</button>
    </div>
    <template v-else-if="book">
      <section class="book-lead">
        <div class="detail-cover">
          <BookCover :book="book" :author="author" />
        </div>
        <div class="book-info">
          <p class="book-category">
            {{ category }} <span>·</span> {{ book.publication_year }}
          </p>
          <h1 class="page-title">{{ book.title }}</h1>
          <p class="book-author">{{ author }}</p>
          <a class="detail-rating" href="#reviews">
            <span class="stars" aria-hidden="true">★</span>
            {{
              book.average_rating == null
                ? 'Пока без оценок'
                : book.average_rating.toLocaleString('ru', {
                    maximumFractionDigits: 1,
                  }) + ' из 5'
            }}
          </a>
          <p class="book-description">{{ book.description }}</p>
          <div class="shelf-actions">
            <RouterLink v-if="!user" class="btn primary" :to="loginLink"
              >Войти и добавить в избранное</RouterLink
            >
            <template v-else-if="favorite">
              <label class="field"
                >Статус чтения
                <select
                  :value="favorite.reading_status"
                  :disabled="favoriteBusy"
                  @change="updateStatus"
                >
                  <option
                    v-for="(label, value) in readingStatuses"
                    :key="value"
                    :value="value"
                  >
                    {{ label }}
                  </option>
                </select>
              </label>
              <button
                class="btn ghost"
                :disabled="favoriteBusy"
                @click="changeFavorite()"
              >
                Убрать из избранного
              </button>
            </template>
            <button
              v-else
              class="btn primary"
              :disabled="favoriteBusy || !shelfReady"
              @click="changeFavorite()"
            >
              Добавить в избранное
            </button>
          </div>
          <p v-if="favoriteError" class="error" role="alert">
            {{ favoriteError }}
            <button class="btn ghost" :disabled="favoriteBusy" @click="loadFavorite">Обновить</button>
          </p>
        </div>
      </section>
      <section id="reviews" class="reviews-section">
        <h2>
          Отзывы <small>{{ book.reviews.length }}</small>
        </h2>
        <div class="review-columns">
          <div class="review-list">
            <p v-if="reviewListError" class="error" role="alert">
              {{ reviewListError }}
              <button class="btn ghost" @click="refreshPublishedReviews">Обновить отзывы</button>
            </p>
            <p v-if="!book.reviews.length" class="muted">
              У этой книги ещё нет отзывов.
            </p>
            <article
              v-for="review in book.reviews"
              :key="review.id"
              class="review-item"
            >
              <div class="review-head">
                <strong>{{
                  user?.id === review.user_id
                    ? 'Ваш отзыв'
                    : 'Читатель №' + review.user_id
                }}</strong>
                <span
                  class="stars"
                  :aria-label="`Оценка ${review.rating} из 5`"
                  >{{ '★'.repeat(review.rating) }}</span
                >
              </div>
              <p>{{ review.text }}</p>
            </article>
          </div>
          <form
            v-if="user"
            class="panel stack review-form"
            @submit.prevent="saveReview"
            @input="reviewMessage = ''"
          >
            <h3>{{ ownReview ? 'Изменить свой отзыв' : 'Оставить отзыв' }}</h3>
            <label class="field"
              >Оценка
              <select v-model="rating" aria-label="Оценка" required :disabled="reviewBusy">
                <option :value="null" disabled>Выберите оценку</option>
                <option v-for="n in 5" :key="n" :value="n">{{ n }} из 5</option>
              </select>
            </label>
            <label class="field"
              >Текст отзыва<textarea
                v-model="reviewText"
                rows="4"
                required
                :disabled="reviewBusy"
                maxlength="5000"
              ></textarea>
            </label>
            <p v-if="reviewError" class="error" role="alert">
              {{ reviewError }}
            </p>
            <div v-if="conflict === 'ready' && ownReview" class="published-review">
              <strong>Опубликовано · {{ ownReview.rating }} из 5</strong>
              <p>{{ ownReview.text }}</p>
            </div>
            <p v-if="reviewMessage" role="status">{{ reviewMessage }}</p>
            <button
              class="btn primary"
              :disabled="reviewBusy || (!draftChanged && conflict === 'none')"
              :formnovalidate="conflict === 'needsRefresh'"
              type="submit"
            >
              {{ saveLabel }}
            </button>
          </form>
          <RouterLink v-else class="btn ghost guest-review" :to="loginLink"
            >Войти, чтобы оставить отзыв</RouterLink
          >
        </div>
      </section>
    </template>
  </main>
</template>

<style scoped>
.book-lead {
  display: grid;
  grid-template-columns: minmax(13rem, 19rem) minmax(0, 1fr);
  align-items: start;
  gap: clamp(2rem, 5vw, 5rem);
  margin-block: 2rem 3.5rem;
}
.detail-cover {
  aspect-ratio: 2 / 3;
  min-width: 0;
  width: 100%;
}
.book-category {
  margin: 0 0 0.75rem;
  font-size: 0.9rem;
  color: #66695e;
}
.book-category span {
  margin-inline: 0.4rem;
}
.book-info .page-title {
  margin: 0 0 0.45rem;
  line-height: 1.05;
  overflow-wrap: anywhere;
}
.book-author {
  font-size: 1.2rem;
  margin: 0 0 1.1rem;
}
.detail-rating {
  font-size: 0.9rem;
  text-decoration: none;
}
.stars {
  color: #94703a;
  letter-spacing: 0.03em;
}
.book-description,
.published-review p,
.review-item p {
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  line-height: 1.65;
}
.book-description {
  margin-block: 1.4rem;
}
.shelf-actions,
.review-head {
  display: flex;
  flex-wrap: wrap;
  align-items: end;
  gap: 0.75rem;
}
.reviews-section {
  border-top: 1px solid #d5d3c7;
  padding-top: 1.65rem;
}
.reviews-section h2,
.review-form h3 {
  margin: 0 0 1rem;
  font-family: var(--serif);
  font-weight: 400;
}
.reviews-section h2 {
  font-size: 2.1rem;
}
.reviews-section h2 small {
  font: 0.9rem sans-serif;
  vertical-align: middle;
  color: #6d6f65;
}
.review-columns {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 2rem;
  align-items: start;
}
.review-item {
  padding: 1rem 0;
  border-top: 1px solid #e1e0d5;
}
.review-head {
  align-items: center;
  justify-content: space-between;
}
.review-form h3 {
  font-size: 1.5rem;
  margin: 0;
}
.guest-review {
  justify-self: start;
}
@media (max-width: 700px) {
  .book-lead,
  .review-columns {
    grid-template-columns: 1fr;
  }
  .detail-cover {
    width: min(58vw, 11rem);
  }
  .book-lead {
    gap: 1.8rem;
  }
}
</style>
