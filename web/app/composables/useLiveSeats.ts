import type { MaybeRefOrGetter } from 'vue'
import type { EventItem } from '~/types/api'

export const useLiveSeats = () => useState<Record<number, number>>('live-seats', () => ({}))
export const useLiveStatuses = () => useState<Record<number, string>>('live-statuses', () => ({}))
export const useLiveConnected = () => useState<boolean>('live-connected', () => false)

export function useFreeSeats(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'free_seats' | 'status'>>) {
  const live = useLiveSeats()
  const statuses = useLiveStatuses()
  return computed(() => {
    const { id, free_seats, status } = toValue(event)
    const currentStatus = statuses.value[id] ?? status
    if (currentStatus && currentStatus !== 'published') return 0
    return live.value[id] ?? free_seats
  })
}

export function useEventStatus(event: MaybeRefOrGetter<Pick<EventItem, 'id' | 'status'>>) {
  const statuses = useLiveStatuses()
  return computed(() => {
    const { id, status } = toValue(event)
    return statuses.value[id] ?? status
  })
}
