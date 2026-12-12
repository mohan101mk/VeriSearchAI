/**
 * Shareable links to recorded runs.
 *
 *   ?replay=glp1-long-term                 plays the run from the start
 *   ?replay=glp1-long-term&view=report     opens it finished
 *   ...&source=S14                         with that source open in the drawer
 */

export interface DeepLink {
  readonly slug: string
  readonly atEnd: boolean
  readonly sourceId: string | null
}

const SOURCE_ID = /^S\d{1,4}$/

export function readDeepLink(search: string, knownSlugs: ReadonlySet<string>): DeepLink | null {
  const params = new URLSearchParams(search)
  const slug = params.get('replay')
  if (slug === null || !knownSlugs.has(slug)) return null
  const source = params.get('source')
  return {
    slug,
    atEnd: params.get('view') === 'report',
    sourceId: source !== null && SOURCE_ID.test(source) ? source : null,
  }
}

export function replaySearch(slug: string | null): string {
  return slug === null ? '' : `?${new URLSearchParams({ replay: slug }).toString()}`
}

/** Point the address bar at the run on screen without adding a history entry. */
export function syncAddressBar(slug: string | null): void {
  const search = replaySearch(slug)
  if (window.location.search === search) return
  window.history.replaceState(window.history.state, '', `${window.location.pathname}${search}${window.location.hash}`)
}
