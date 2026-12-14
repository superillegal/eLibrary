<script setup lang="ts">
import { useRoute } from 'vue-router'
import { user } from './api'
import Icon from './components/Icon.vue'
const route = useRoute()
</script>
<template>
  <a class="skip" href="#content">К содержанию</a>
  <header class="masthead">
    <div class="masthead-inner">
      <RouterLink class="wordmark" to="/" aria-label="Переплёт, главная"
        ><img
          src="/mark.svg"
          alt=""
          width="39"
          height="39"
        />Переплёт</RouterLink
      >
      <nav class="main-nav" aria-label="Основная навигация">
        <RouterLink
          to="/"
          :class="{
            current: route.path === '/' || route.path.startsWith('/books/'),
          }"
          ><Icon name="catalog" />Каталог</RouterLink
        >
        <RouterLink
          to="/discover"
          :class="{ current: route.path === '/discover' }"
        >
          <Icon name="search" />Open Library
        </RouterLink>
        <RouterLink
          to="/account"
          :class="{ current: route.path === '/account' && !route.query.tab }"
          ><Icon name="bookmark" />Моя полка</RouterLink
        >
        <RouterLink
          to="/account?tab=recommendations"
          :class="{
            current:
              route.path === '/account' &&
              route.query.tab === 'recommendations',
          }"
          ><Icon name="sparkle" />Рекомендации</RouterLink
        >
      </nav>
      <RouterLink
        class="btn login-btn"
        :to="
          user
            ? '/account?tab=profile'
            : {
                path: '/login',
                query:
                  route.path === '/discover' ? { next: route.fullPath } : {},
              }
        "
        ><Icon name="user" />{{ user ? user.first_name : 'Войти' }}</RouterLink
      >
    </div>
  </header>
  <div id="content" tabindex="-1"><RouterView /></div>
  <footer class="footer">
    <div>
      <RouterLink to="/" class="footer-brand"
        ><Icon name="book" />Переплёт</RouterLink
      ><RouterLink to="/manage"
        >Редактор каталога <Icon name="arrow"
      /></RouterLink>
    </div>
  </footer>
</template>
