<script setup lang="ts">
import { ref } from 'vue'
import type { Book } from '../api'

defineProps<{ book: Book; author?: string }>()
const failedCover = ref('')
const palette = [
  '#48694e',
  '#914d36',
  '#35596b',
  '#a16e39',
  '#644657',
  '#4e6058',
]
</script>
<template>
  <img
    v-if="book.cover_url && book.cover_url !== failedCover"
    class="binding library-cover"
    :src="book.cover_url"
    alt=""
    loading="lazy"
    @error="failedCover = book.cover_url"
  />
  <div
    v-else
    class="binding"
    :style="{ backgroundColor: palette[(book.id - 1) % palette.length] }"
    aria-hidden="true"
  >
    <div class="cover-border">
      <span class="cover-author">{{ author }}</span
      ><span class="cover-title">{{ book.title }}</span
      ><span class="cover-symbol">❦</span>
    </div>
  </div>
</template>
<style scoped>
.binding {
  height: 100%;
  min-height: 10rem;
  padding: 8% 7% 8% 10%;
  box-shadow:
    inset 4px 0 0 #ffffff17,
    inset 8px 0 4px #0003,
    5px 5px 0 -2px #d7cebb;
  color: #f8eed4;
  background-image: repeating-linear-gradient(
    5deg,
    transparent 0 2px,
    #ffffff08 2px 3px
  );
  text-align: center;
  font-family: var(--serif);
}
.binding.library-cover {
  padding: 0;
  object-fit: contain;
  width: 100%;
  max-height: 100%;
  background: transparent;
  box-shadow: none;
}
.cover-border {
  height: 100%;
  min-height: 9rem;
  display: flex;
  flex-direction: column;
  justify-content: space-around;
  align-items: center;
  gap: 0.6rem;
  padding: 0.7rem;
  border: 3px double #e6d7ac88;
}
.cover-title {
  font-size: clamp(1.05rem, 2vw, 1.7rem);
  line-height: 1.13;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.cover-author {
  font-size: 0.72rem;
  letter-spacing: 0.03em;
}
.cover-symbol {
  color: #ecd8ab;
  font-size: 1.4rem;
}
</style>
