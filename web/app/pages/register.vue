<script setup lang="ts">
import type { User } from '~/types/api'

const route = useRoute()
const user = useUser()

const fullName = ref('')
const email = ref('')
const password = ref('')
const fieldErrors = reactive<{ full_name?: string, email?: string, password?: string }>({})
const generalError = ref('')
const pending = ref(false)

const next = computed(() => {
  const value = String(route.query.next ?? '/')
  return value.startsWith('/') && !value.startsWith('//') && !value.startsWith('/\\') ? value : '/'
})

function mapApiErrors(e: unknown) {
  fieldErrors.full_name = undefined
  fieldErrors.email = undefined
  fieldErrors.password = undefined
  generalError.value = ''

  const err = e as { status?: number, statusCode?: number, data?: { detail?: unknown } } | null
  const code = err?.statusCode ?? err?.status
  const detail = err?.data?.detail

  if (code === 409) {
    fieldErrors.email = 'Этот email уже зарегистрирован'
    return
  }

  if (code === 422 && Array.isArray(detail)) {
    for (const item of detail) {
      const loc = Array.isArray((item as { loc?: unknown[] }).loc)
        ? (item as { loc: unknown[] }).loc.map(String)
        : []
      const last = loc[loc.length - 1]
      if (last === 'password') {
        fieldErrors.password = 'Пароль — не короче 15 символов'
      }
      else if (last === 'email') {
        fieldErrors.email = 'Проверьте адрес почты'
      }
      else if (last === 'full_name') {
        fieldErrors.full_name = 'Укажите имя (от 2 до 200 символов)'
      }
      else {
        generalError.value = apiErrorMessage(e)
      }
    }
    return
  }

  generalError.value = apiErrorMessage(e)
}

async function submit() {
  pending.value = true
  try {
    const res = await $fetch<{ user: User | null, loginFailed?: boolean }>('/bff/register', {
      method: 'POST',
      body: {
        full_name: fullName.value,
        email: email.value,
        password: password.value,
      },
    })
    if (res.loginFailed || !res.user) {
      await navigateTo({
        path: '/login',
        query: next.value !== '/' ? { next: next.value } : undefined,
      })
      return
    }
    user.value = res.user
    await navigateTo(next.value)
  }
  catch (e) {
    mapApiErrors(e)
  }
  finally {
    pending.value = false
  }
}

useSeoMeta({ title: 'Регистрация', robots: 'noindex' })
</script>

<template>
  <form class="form" @submit.prevent="submit">
    <h1>Регистрация</h1>

    <label class="field">
      <span>Имя</span>
      <input v-model.trim="fullName" type="text" autocomplete="name" required minlength="2" maxlength="200">
      <small v-if="fieldErrors.full_name" class="form__error" role="alert">{{ fieldErrors.full_name }}</small>
    </label>

    <label class="field">
      <span>Email</span>
      <input v-model.trim="email" type="email" autocomplete="email" required>
      <small v-if="fieldErrors.email" class="form__error" role="alert">{{ fieldErrors.email }}</small>
    </label>

    <label class="field">
      <span>Пароль</span>
      <input v-model="password" type="password" autocomplete="new-password" required minlength="15" maxlength="128">
      <small v-if="fieldErrors.password" class="form__error" role="alert">{{ fieldErrors.password }}</small>
    </label>

    <p v-if="generalError" class="form__error" role="alert">{{ generalError }}</p>
    <button class="button" :disabled="pending">{{ pending ? 'Регистрируем…' : 'Зарегистрироваться' }}</button>
    <p class="form__hint">
      Уже есть аккаунт?
      <NuxtLink :to="route.query.next ? { path: '/login', query: { next: route.query.next } } : '/login'">
        Войти
      </NuxtLink>
    </p>
  </form>
</template>
