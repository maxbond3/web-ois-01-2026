import type { SeatsUpdate } from '~/types/api'

const HIDDEN_CLOSE_DELAY_MS = 60_000

export default defineNuxtPlugin(() => {
  const live = useLiveSeats()
  const statuses = useLiveStatuses()
  const connected = useLiveConnected()

  onNuxtReady(() => {
    let source: EventSource | null = null
    let hideTimer: ReturnType<typeof setTimeout> | undefined

    function connect() {
      if (source && source.readyState !== EventSource.CLOSED) return
      const es = new EventSource('/api/live/seats')
      source = es

      es.addEventListener('open', () => {
        connected.value = es.readyState === EventSource.OPEN
      })

      es.addEventListener('error', () => {
        connected.value = es.readyState === EventSource.OPEN
      })

      es.addEventListener('snapshot', (message) => {
        const items: SeatsUpdate[] = JSON.parse(message.data)
        live.value = Object.fromEntries(items.map(item => [item.event_id, item.free_seats]))
      })

      es.addEventListener('seats', (message) => {
        const { event_id, free_seats, status }: SeatsUpdate = JSON.parse(message.data)
        live.value[event_id] = free_seats
        if (status !== undefined) {
          statuses.value[event_id] = status
        }
      })
    }

    function disconnect() {
      if (!source) return
      source.close()
      source = null
      connected.value = false
    }

    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') {
        clearTimeout(hideTimer)
        hideTimer = setTimeout(() => {
          disconnect()
        }, HIDDEN_CLOSE_DELAY_MS)
      }
      else {
        clearTimeout(hideTimer)
        connect()
      }
    })

    connect()
  })
})
