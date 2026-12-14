<script setup lang="ts">
const paths = {
  search: 'M21 21l-4.8-4.8M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0',
  catalog: 'M3 4h4v16H3z M9 4h4v16H9z M15 5l3-1 4 15-3 1z',
  bookmark: 'M6 4h12v17l-6-4-6 4z',
  sparkle:
    'M14 3l2.4 6.6L22 12l-5.6 2.4L14 21l-2.4-6.6L6 12l5.6-2.4z M4 2v5M1.5 4.5h5',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 0 1 8 0 M4 21v-2a8 8 0 0 1 16 0v2',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  plus: 'M12 5v14M5 12h14',
  filter: 'M3 7h6m4 0h8M3 17h10m4 0h4M9 4v6m6 4v6',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  list: 'M4 6h2m4 0h10M4 12h2m4 0h10M4 18h2m4 0h10',
  book: 'M2 5q5-2 10 2 5-4 10-2v14q-5-2-10 2-5-4-10-2z M12 7v14',
  star: 'm12 2 3 6.5 7 1-5 5 1.2 7-6.2-3.4-6.2 3.4 1.2-7-5-5 7-1z',
} as const
defineProps<{ name: keyof typeof paths }>()
</script>
<template>
  <svg
    aria-hidden="true"
    focusable="false"
    width="20"
    height="20"
    viewBox="0 0 24 24"
    fill="none"
    stroke="currentColor"
    stroke-width="1.6"
    stroke-linecap="round"
    stroke-linejoin="round"
  >
    <path :d="paths[name]" />
  </svg>
</template>
