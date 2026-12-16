<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ApiError, jsonBody, login, readableError, request } from '../api'

const route = useRoute()
const router = useRouter()
const register = computed(() => route.path === '/register')
const firstName = ref('')
const lastName = ref('')
const username = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')
const next = computed(() => {
  const path = route.query.next
  return typeof path === 'string' &&
    path.startsWith('/') &&
    !path.startsWith('//') &&
    !path.includes('\\') &&
    !['/login', '/register'].includes(path.split('?')[0] ?? '')
    ? path
    : '/account'
})

watch(register, () => {
  error.value = ''
  password.value = ''
})

async function createAccount(submittedUsername: string, submittedPassword: string) {
  try {
    await request(
      '/auth/register',
      jsonBody('POST', {
        first_name: firstName.value.trim(),
        last_name: lastName.value.trim(),
        username: submittedUsername,
        password: submittedPassword,
      }),
    )
    return true
  } catch (reason) {
    if (reason instanceof ApiError && reason.status < 500) throw reason
    // The server might have committed the account before the response was lost.
    return false
  }
}

async function submit() {
  if (busy.value) return
  const destination = next.value
  const submittedUsername = username.value.trim()
  const submittedPassword = password.value
  busy.value = true
  error.value = ''
  try {
    if (register.value) {
      const confirmed = await createAccount(submittedUsername, submittedPassword)
      await router.replace({
        path: '/login',
        query: { next: destination, registered: confirmed ? '1' : 'unknown' },
      })
    }
    await login(submittedUsername, submittedPassword)
    await router.replace(destination)
  } catch (reason) {
    if (!register.value && route.query.registered === 'unknown' &&
        reason instanceof ApiError && reason.status === 401 && !reason.invalidToken) {
      await router.replace({ path: '/register', query: { next: destination } })
      password.value = submittedPassword
      error.value = 'Вход с этим логином и паролем отклонён. Проверьте данные и повторите регистрацию.'
    } else {
      error.value = readableError(reason)
    }
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <main class="page auth-page">
    <RouterLink class="backlink" to="/">← В каталог</RouterLink>
    <section class="panel auth-panel">
      <h1 class="page-title">
        {{ register ? 'Регистрация' : 'Вход в библиотеку' }}
      </h1>
      <p v-if="route.query.changed === '1' && !register" role="status">
        Пароль изменён. Войдите с новым паролем.
      </p>
      <p v-if="route.query.registered === '1' && !register" role="status">
        {{ busy ? 'Аккаунт создан. Выполняется вход…' : 'Аккаунт создан. Введите пароль, чтобы войти.' }}
      </p>
      <p v-if="route.query.registered === 'unknown' && !register" role="status">
        Результат регистрации неизвестен.
        {{ busy ? 'Проверяем вход…' : 'Введите пароль от указанного аккаунта и попробуйте войти снова.' }}
      </p>
      <form class="stack" @submit.prevent="submit">
        <fieldset :disabled="busy" class="auth-fields">
          <div v-if="register" class="form-grid">
            <label class="field"
              >Имя<input
                v-model="firstName"
                required
                maxlength="100"
                autocomplete="given-name"
            /></label>
            <label class="field"
              >Фамилия<input
                v-model="lastName"
                required
                maxlength="100"
                autocomplete="family-name"
            /></label>
          </div>
          <label class="field"
            >Логин<input
              v-model="username"
              required
              minlength="3"
              maxlength="64"
              autocomplete="username"
              autocapitalize="none"
              spellcheck="false"
          /></label>
          <label class="field"
            >Пароль<input
              v-model="password"
              type="password"
              required
              minlength="8"
              maxlength="128"
              :autocomplete="register ? 'new-password' : 'current-password'"
              :placeholder="register ? 'От 8 символов' : undefined"
          /></label>
        </fieldset>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="btn primary" type="submit" :disabled="busy">
          {{ busy ? 'Подождите…' : register ? 'Создать аккаунт' : 'Войти' }}
        </button>
      </form>
      <div class="auth-switch">
        <span>{{ register ? 'Уже есть аккаунт?' : 'Впервые здесь?' }}</span>
        <RouterLink
          :to="{ path: register ? '/login' : '/register', query: { next } }"
        >
          {{ register ? 'Войти' : 'Зарегистрироваться' }}
        </RouterLink>
      </div>
    </section>
  </main>
</template>

<style scoped>
.auth-page {
  max-width: 46rem;
  margin-inline: auto;
}
.auth-panel {
  max-width: 32rem;
  margin: 2rem auto;
}
.auth-panel .page-title {
  font-size: clamp(2.1rem, 5vw, 3rem);
  margin: 0 0 1.65rem;
}
.auth-fields {
  display: grid;
  gap: 1.1rem;
  border: 0;
  margin: 0;
  padding: 0;
  min-width: 0;
}
.auth-switch {
  display: flex;
  flex-wrap: wrap;
  gap: 0.45rem;
  margin-top: 1.6rem;
  padding-top: 1.2rem;
  border-top: 1px solid #dedbd1;
}
.auth-switch a {
  text-decoration: underline;
  text-underline-offset: 0.2em;
}
</style>
