import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'

/** How close to the bottom (px) still counts as "at the newest line". */
const AT_TAIL_PX = 40
/** A scroll this soon after a wheel, touch, key or scrollbar press is the reader's own. */
const INTENT_WINDOW_MS = 400
const SCROLL_KEYS = new Set(['ArrowUp', 'ArrowDown', 'PageUp', 'PageDown', 'Home', 'End', ' '])
const NOT_PAUSED = Symbol('not paused')

export interface FollowTail {
  readonly ref: RefObject<HTMLElement | null>
  /** False once the reader has scrolled away from the newest line. */
  readonly following: boolean
  readonly resume: () => void
}

/**
 * Keeps a scroll container pinned to its newest content while `active`, the way
 * `tail -f` follows a log. Scrolling up hands control to the reader; scrolling
 * back to the bottom, or `resume()`, follows again. `runKey` starts each run
 * following.
 */
export function useFollowTail(active: boolean, runKey: unknown): FollowTail {
  const ref = useRef<HTMLElement>(null)
  // The run the reader scrolled away from; a new run is followed again without a reset.
  const [pausedRun, setPausedRun] = useState<unknown>(NOT_PAUSED)
  const following = pausedRun !== runKey
  const followingRef = useRef(following)
  const runKeyRef = useRef(runKey)
  const intentAt = useRef(Number.NEGATIVE_INFINITY)

  useEffect(() => {
    followingRef.current = following
    runKeyRef.current = runKey
  }, [following, runKey])

  const setFollowing = useCallback((next: boolean) => {
    followingRef.current = next
    setPausedRun(next ? NOT_PAUSED : runKeyRef.current)
  }, [])

  const toTail = useCallback(() => {
    const el = ref.current
    if (!el) return
    const smooth = !window.matchMedia('(prefers-reduced-motion: reduce)').matches
    el.scrollTo({ top: el.scrollHeight, behavior: smooth ? 'smooth' : 'auto' })
  }, [])

  useEffect(() => {
    const el = ref.current
    if (!el || !active) return

    const markIntent = (): void => {
      intentAt.current = performance.now()
    }
    // Only a press on the container itself (its scrollbar) is a scroll; a click on a row is not.
    const onPointer = (event: PointerEvent): void => {
      if (event.target === el) markIntent()
    }
    const onKey = (event: KeyboardEvent): void => {
      if (SCROLL_KEYS.has(event.key)) markIntent()
    }
    const onScroll = (): void => {
      const gap = el.scrollHeight - el.scrollTop - el.clientHeight
      if (gap <= AT_TAIL_PX) {
        if (!followingRef.current) setFollowing(true)
      } else if (followingRef.current && performance.now() - intentAt.current < INTENT_WINDOW_MS) {
        setFollowing(false)
      }
    }
    const grew = new ResizeObserver(() => {
      if (followingRef.current) toTail()
    })
    const content = el.firstElementChild
    if (content) grew.observe(content)

    el.addEventListener('wheel', markIntent, { passive: true })
    el.addEventListener('touchmove', markIntent, { passive: true })
    el.addEventListener('pointerdown', onPointer)
    el.addEventListener('keydown', onKey)
    el.addEventListener('scroll', onScroll, { passive: true })
    if (followingRef.current) toTail()
    return () => {
      grew.disconnect()
      el.removeEventListener('wheel', markIntent)
      el.removeEventListener('touchmove', markIntent)
      el.removeEventListener('pointerdown', onPointer)
      el.removeEventListener('keydown', onKey)
      el.removeEventListener('scroll', onScroll)
    }
  }, [active, setFollowing, toTail])

  const resume = useCallback(() => {
    setFollowing(true)
    toTail()
  }, [setFollowing, toTail])

  return { ref, following, resume }
}
