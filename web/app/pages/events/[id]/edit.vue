<script setup lang="ts">
import type { Club, EventItem, Room } from '~/types/api'

definePageMeta({ middleware: 'organizer' })
useSeoMeta({ title: 'Редактирование мероприятия', robots: 'noindex' })

const route = useRoute()
const user = useUser()

const [{ data: event, error: eventError }, { data: options }] = await Promise.all([
  useFetch<EventItem>(() => `/api/events/${route.params.id}`),
  useFetch<{ clubs: Club[], rooms: Room[] }>('/bff/event-form'),
])

if (eventError.value) {
  const code = eventError.value.statusCode ?? eventError.value.status
  const notFound = code === 404 || code === 422
  throw createError({
    statusCode: notFound ? 404 : 502,
    statusMessage: notFound ? 'Not Found' : 'Bad Gateway',
    message: notFound ? 'Такого мероприятия нет' : 'Не удалось загрузить мероприятие',
    fatal: true,
  })
}

const canManage = computed(() => {
  if (!user.value || !event.value) return false
  if (user.value.role === 'admin') return true
  return user.value.role === 'organizer' && user.value.clubs.some(c => c.id === event.value!.club_id)
})

if (event.value && !canManage.value) {
  throw createError({
    statusCode: 403,
    statusMessage: 'Forbidden',
    message: 'Вы не можете редактировать мероприятия этого клуба',
    fatal: true,
  })
}

const error = ref('')
const pending = ref(false)

async function submit(payload: {
  title: string
  description: string
  room_id: number
  starts_at: string
  ends_at: string
  capacity: number
}) {
  error.value = ''
  pending.value = true
  try {
    await $fetch<EventItem>(`/bff/events/${route.params.id}`, {
      method: 'PATCH',
      body: {
        title: payload.title,
        description: payload.description,
        room_id: payload.room_id,
        starts_at: payload.starts_at,
        ends_at: payload.ends_at,
        capacity: payload.capacity,
      },
    })
    await navigateTo(`/events/${route.params.id}`)
  }
  catch (e) {
    error.value = apiErrorMessage(e)
  }
  finally {
    pending.value = false
  }
}
</script>

<template>
  <div v-if="event && options">
    <NuxtLink :to="`/events/${event.id}`" class="back">← Назад к мероприятию</NuxtLink>
    <EventForm
      :clubs="options.clubs"
      :rooms="options.rooms"
      :initial="event"
      submit-label="Сохранить"
      pending-label="Сохраняем…"
      hint="Время — по Томску."
      :error="error"
      :pending="pending"
      @submit="submit"
    >
      <template #heading>
        <h1>Изменить мероприятие</h1>
      </template>
    </EventForm>
  </div>
</template>
