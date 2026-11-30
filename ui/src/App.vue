<script setup lang="ts">
import { defineAsyncComponent } from 'vue'

import AppShell from '@/components/AppShell.vue'

// 04-02 vitrine: developer-only reference, reachable with `?gallery` in dev.
const ComponentGallery = defineAsyncComponent(() => import('@/dev/ComponentGallery.vue'))
const showGallery =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).has('gallery')
</script>

<template>
  <!-- 04-01 delivers the shell only: navigation, pages and search arrive later. -->
  <ComponentGallery v-if="showGallery" />
  <AppShell v-else />
</template>
