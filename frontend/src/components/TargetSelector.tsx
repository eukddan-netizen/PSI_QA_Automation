import { useEffect, useMemo, useRef, useState } from 'react'
import { Check, ChevronDown, ChevronRight, ListChecks, Minus, Search } from 'lucide-react'
import type { CatalogPreset, StartRunPayload } from '../types/run'

interface TargetSelectorProps {
  presets: CatalogPreset[]
  disabled?: boolean
  selectedIds: Set<string>
  useAllTarget: boolean
  onChangeSelection: (nextIds: Set<string>, nextUseAll: boolean) => void
}

function shortLabel(label: string): string {
  const idx = label.indexOf(' · ')
  return idx >= 0 ? label.slice(0, idx) : label
}

interface SecurityHierarchy {
  parents: CatalogPreset[]
  childrenByParent: Map<string, CatalogPreset[]>
  leafPresets: CatalogPreset[]
}

function buildSecurityHierarchy(presets: CatalogPreset[]): SecurityHierarchy {
  const secAll = presets.filter((p) => p.domain === 'security_checks')
  const parents = secAll.filter((p) => !p.parent_id)
  const childrenByParent = new Map<string, CatalogPreset[]>()

  for (const p of secAll) {
    if (p.parent_id) {
      const list = childrenByParent.get(p.parent_id) ?? []
      list.push(p)
      childrenByParent.set(p.parent_id, list)
    }
  }

  const leafPresets: CatalogPreset[] = []
  for (const parent of parents) {
    const children = childrenByParent.get(parent.id)
    if (children && children.length > 0) {
      leafPresets.push(...children)
    } else {
      leafPresets.push(parent)
    }
  }

  return { parents, childrenByParent, leafPresets }
}

export function buildRunPayload(
  presets: CatalogPreset[],
  selectedIds: Set<string>,
  useAllTarget: boolean,
): StartRunPayload | null {
  const allPreset = presets.find((p) => p.id === 'all')
  if (useAllTarget && allPreset) {
    return {
      target: allPreset.id,
      markers: allPreset.markers ?? null,
      paths: allPreset.paths ?? [],
      title: allPreset.label,
    }
  }

  const appChildren = presets.filter((p) => p.domain === 'app_checks' && p.id !== 'app_all')
  const { parents: secParents, childrenByParent } = buildSecurityHierarchy(presets)

  const selectedApp = appChildren.filter((p) => selectedIds.has(p.id))

  // Resolve selected security checks (collapse full parent groups to parent preset)
  const effectiveSec: CatalogPreset[] = []
  for (const parent of secParents) {
    const children = childrenByParent.get(parent.id)
    if (children && children.length > 0) {
      const chosen = children.filter((c) => selectedIds.has(c.id))
      if (chosen.length === children.length) {
        effectiveSec.push(parent)
      } else {
        effectiveSec.push(...chosen)
      }
    } else if (selectedIds.has(parent.id)) {
      effectiveSec.push(parent)
    }
  }

  const selectedAll = [...selectedApp, ...effectiveSec]
  if (selectedAll.length === 0) {
    return null
  }

  const allAppSelected = appChildren.length > 0 && selectedApp.length === appChildren.length

  // Optimize pure app_checks full selection to match existing app_all preset
  if (allAppSelected && effectiveSec.length === 0) {
    const appAllPreset = presets.find((p) => p.id === 'app_all')
    return {
      target: 'app_all',
      markers: appAllPreset?.markers ?? 'app_check',
      paths: appAllPreset?.paths ?? [],
      title: appAllPreset?.label ?? 'app_checks 전체',
    }
  }

  const markerParts: string[] = []
  if (allAppSelected) {
    markerParts.push('app_check')
  } else {
    for (const p of selectedApp) {
      if (p.markers) markerParts.push(p.markers)
    }
  }
  for (const p of effectiveSec) {
    if (p.markers) markerParts.push(p.markers)
  }

  const markers =
    markerParts.length === 0
      ? null
      : markerParts.length === 1
        ? markerParts[0]
        : markerParts.map((m) => (m.includes(' or ') ? `(${m})` : m)).join(' or ')

  let title: string
  if (selectedAll.length === 1) {
    title = selectedAll[0].label
  } else if (allAppSelected && effectiveSec.length > 0) {
    const secNames = effectiveSec.map((p) => shortLabel(p.label)).join(', ')
    title = `app_checks 전체 + ${secNames}`
  } else if (selectedAll.length <= 2) {
    title = selectedAll.map((p) => shortLabel(p.label)).join(' + ')
  } else {
    title = `${shortLabel(selectedAll[0].label)} 외 ${selectedAll.length - 1}건`
  }

  return {
    target: selectedAll.map((p) => p.id).join(','),
    markers,
    paths: [],
    title,
  }
}

export function TargetSelector({
  presets,
  disabled = false,
  selectedIds,
  useAllTarget,
  onChangeSelection,
}: TargetSelectorProps) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [expandedDomains, setExpandedDomains] = useState<Set<string>>(() => new Set())
  const [expandedParents, setExpandedParents] = useState<Set<string>>(() => new Set())
  const containerRef = useRef<HTMLDivElement | null>(null)

  const appChildren = useMemo(
    () => presets.filter((p) => p.domain === 'app_checks' && p.id !== 'app_all'),
    [presets],
  )
  const {
    parents: secParents,
    childrenByParent: secChildrenByParent,
    leafPresets: secLeafPresets,
  } = useMemo(() => buildSecurityHierarchy(presets), [presets])

  const allPreset = useMemo(() => presets.find((p) => p.id === 'all'), [presets])

  useEffect(() => {
    if (disabled) setOpen(false)
  }, [disabled])

  useEffect(() => {
    if (!open) return
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open])

  const appSelectedCount = appChildren.filter((p) => selectedIds.has(p.id)).length
  const appAllChecked = appChildren.length > 0 && appSelectedCount === appChildren.length
  const appIndeterminate = appSelectedCount > 0 && appSelectedCount < appChildren.length

  const secSelectedCount = secLeafPresets.filter((p) => selectedIds.has(p.id)).length
  const secAllChecked = secLeafPresets.length > 0 && secSelectedCount === secLeafPresets.length
  const secIndeterminate = secSelectedCount > 0 && secSelectedCount < secLeafPresets.length

  const totalSelectedCount = appSelectedCount + secSelectedCount

  const summaryText = useMemo(() => {
    if (useAllTarget && allPreset) return allPreset.label
    if (totalSelectedCount === 0) return '테스트 대상 선택 (0)'
    if (appAllChecked && secSelectedCount === 0) return `app_checks 전체 (${appChildren.length})`
    const payload = buildRunPayload(presets, selectedIds, useAllTarget)
    if (payload) return payload.title
    return `${totalSelectedCount}개 선택됨`
  }, [
    useAllTarget,
    allPreset,
    totalSelectedCount,
    appAllChecked,
    secSelectedCount,
    appChildren.length,
    presets,
    selectedIds,
  ])

  const toggleGroup = (leaves: CatalogPreset[], allChecked: boolean) => {
    const next = new Set(selectedIds)
    if (allChecked) {
      leaves.forEach((c) => next.delete(c.id))
    } else {
      leaves.forEach((c) => next.add(c.id))
    }
    onChangeSelection(next, false)
  }

  const toggleItem = (id: string) => {
    const next = new Set(selectedIds)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    onChangeSelection(next, false)
  }

  const toggleDomainExpand = (domain: string) => {
    setExpandedDomains((prev) => {
      const next = new Set(prev)
      if (next.has(domain)) next.delete(domain)
      else next.add(domain)
      return next
    })
  }

  const toggleParentExpand = (parentId: string) => {
    setExpandedParents((prev) => {
      const next = new Set(prev)
      if (next.has(parentId)) next.delete(parentId)
      else next.add(parentId)
      return next
    })
  }

  const toggleAllTarget = () => {
    if (useAllTarget) {
      onChangeSelection(new Set(), false)
    } else {
      const next = new Set<string>()
      appChildren.forEach((c) => next.add(c.id))
      secLeafPresets.forEach((c) => next.add(c.id))
      onChangeSelection(next, true)
    }
  }

  const selectAppOnly = () => {
    const next = new Set<string>()
    appChildren.forEach((c) => next.add(c.id))
    onChangeSelection(next, false)
  }

  const clearAll = () => {
    onChangeSelection(new Set(), false)
  }

  const q = search.trim().toLowerCase()

  const filteredAppChildren = useMemo(() => {
    if (!q) return appChildren
    return appChildren.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        item.description.toLowerCase().includes(q) ||
        item.id.toLowerCase().includes(q),
    )
  }, [appChildren, q])

  const filteredSecParents = useMemo(() => {
    if (!q) {
      return secParents.map((parent) => ({
        parent,
        children: secChildrenByParent.get(parent.id) ?? [],
      }))
    }
    return secParents
      .map((parent) => {
        const allKids = secChildrenByParent.get(parent.id) ?? []
        const parentMatch =
          parent.label.toLowerCase().includes(q) ||
          parent.description.toLowerCase().includes(q) ||
          parent.id.toLowerCase().includes(q)
        if (parentMatch) {
          return { parent, children: allKids }
        }
        const matchedKids = allKids.filter(
          (kid) =>
            kid.label.toLowerCase().includes(q) ||
            kid.description.toLowerCase().includes(q) ||
            kid.id.toLowerCase().includes(q),
        )
        if (matchedKids.length > 0) {
          return { parent, children: matchedKids }
        }
        return null
      })
      .filter((entry): entry is { parent: CatalogPreset; children: CatalogPreset[] } => entry !== null)
  }, [secParents, secChildrenByParent, q])

  return (
    <div ref={containerRef} className="relative">
      <button
        type="button"
        disabled={disabled || presets.length === 0}
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="true"
        aria-expanded={open}
        aria-label="테스트 실행 대상 선택"
        className="inline-flex h-8 min-w-[215px] max-w-[270px] items-center justify-between gap-2 rounded border px-2.5 text-[12px] outline-none transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
        style={{
          backgroundColor: 'var(--bg-header-control)',
          borderColor: open ? 'var(--accent-primary)' : 'var(--border-header)',
          color: 'var(--text-header)',
        }}
      >
        <span className="flex items-center gap-1.5 truncate">
          <ListChecks className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--text-header-muted)' }} />
          <span className="truncate">{summaryText}</span>
        </span>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
          style={{ color: 'var(--text-header-muted)' }}
        />
      </button>

      {open && (
        <div
          className="absolute right-0 top-full z-50 mt-1.5 w-[380px] rounded-md border shadow-xl select-none"
          style={{
            backgroundColor: 'var(--bg-surface)',
            borderColor: 'var(--border-strong)',
            color: 'var(--text-primary)',
          }}
        >
          {/* Popover Header */}
          <div
            className="flex items-center justify-between border-b px-3 py-2 text-[11.5px]"
            style={{
              backgroundColor: 'var(--bg-category-header)',
              borderColor: 'var(--border-subtle)',
            }}
          >
            <span className="font-semibold" style={{ color: 'var(--text-primary)' }}>
              실행 대상 선택{' '}
              <span className="font-mono-code font-normal" style={{ color: 'var(--text-muted)' }}>
                ({useAllTarget ? '전체' : `${totalSelectedCount}개`})
              </span>
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                onClick={selectAppOnly}
                className="rounded border px-1.5 py-0.5 text-[11px] hover:opacity-80 cursor-pointer"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--text-secondary)',
                }}
              >
                app 전체
              </button>
              <button
                type="button"
                onClick={clearAll}
                className="rounded border px-1.5 py-0.5 text-[11px] hover:opacity-80 cursor-pointer"
                style={{
                  backgroundColor: 'var(--bg-surface)',
                  borderColor: 'var(--border-subtle)',
                  color: 'var(--text-muted)',
                }}
              >
                선택 해제
              </button>
            </div>
          </div>

          {/* Search box inside selector */}
          <div
            className="border-b px-2.5 py-2"
            style={{
              backgroundColor: 'var(--bg-surface)',
              borderColor: 'var(--border-subtle)',
            }}
          >
            <div
              className="flex h-7 items-center gap-1.5 rounded border px-2"
              style={{
                backgroundColor: 'var(--bg-subtle)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <Search className="h-3 w-3 shrink-0" style={{ color: 'var(--text-muted)' }} />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="번호 또는 항목명 검색 (예: 1, 백신, 알약, 42)..."
                className="w-full bg-transparent text-[11.5px] outline-none placeholder:opacity-60"
                style={{ color: 'var(--text-primary)' }}
              />
            </div>
          </div>

          {/* Hierarchical Checkbox Tree */}
          <div className="max-h-[420px] overflow-y-auto p-2 space-y-2.5 text-[12px]">
            {/* Parent Group 1: app_checks */}
            {filteredAppChildren.length > 0 && (() => {
              const isAppExpanded = q.length > 0 || expandedDomains.has('app_checks')
              return (
                <div>
                  <div className="flex w-full items-center gap-1 rounded px-1 py-1.5 transition-colors hover:bg-[var(--bg-hover)]">
                    <button
                      type="button"
                      onClick={() => toggleDomainExpand('app_checks')}
                      aria-label="app_checks 하위 항목 펼치기"
                      className="flex h-4 w-4 shrink-0 items-center justify-center rounded cursor-pointer opacity-75 hover:opacity-100"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      {isAppExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleGroup(appChildren, appAllChecked)}
                      className="flex min-w-0 flex-1 items-center justify-between text-left font-semibold cursor-pointer"
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <CheckboxBox checked={appAllChecked} indeterminate={appIndeterminate} />
                        <span className="truncate">app_checks (프로그램 기능 점검)</span>
                      </span>
                      <span className="font-mono-code ml-2 shrink-0 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        {appSelectedCount}/{appChildren.length}
                      </span>
                    </button>
                  </div>

                  {/* Indented Children */}
                  {isAppExpanded && (
                    <div
                      className="ml-3.5 mt-0.5 space-y-0.5 border-l pl-3"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      {filteredAppChildren.map((item) => {
                        const checked = selectedIds.has(item.id)
                        return (
                          <button
                            key={item.id}
                            type="button"
                            title={item.description}
                            onClick={() => toggleItem(item.id)}
                            className="flex w-full items-center gap-2 rounded px-2 py-1 text-left transition-colors hover:bg-[var(--bg-hover)] cursor-pointer"
                            style={{ color: checked ? 'var(--text-primary)' : 'var(--text-secondary)' }}
                          >
                            <CheckboxBox checked={checked} />
                            <span className="truncate text-[11.5px]">{item.label}</span>
                          </button>
                        )
                      })}
                    </div>
                  )}
                </div>
              )
            })()}

            {/* Parent Group 2: security_checks (1~53 numeric order + expandable sub-groups) */}
            {filteredSecParents.length > 0 && (() => {
              const isSecExpanded = q.length > 0 || expandedDomains.has('security_checks')
              return (
                <div>
                  <div className="flex w-full items-center gap-1 rounded px-1 py-1.5 transition-colors hover:bg-[var(--bg-hover)]">
                    <button
                      type="button"
                      onClick={() => toggleDomainExpand('security_checks')}
                      aria-label="security_checks 하위 항목 펼치기"
                      className="flex h-4 w-4 shrink-0 items-center justify-center rounded cursor-pointer opacity-75 hover:opacity-100"
                      style={{ color: 'var(--text-muted)' }}
                    >
                      {isSecExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5" />
                      )}
                    </button>
                    <button
                      type="button"
                      onClick={() => toggleGroup(secLeafPresets, secAllChecked)}
                      className="flex min-w-0 flex-1 items-center justify-between text-left font-semibold cursor-pointer"
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <CheckboxBox checked={secAllChecked} indeterminate={secIndeterminate} />
                        <span className="truncate">security_checks (보안점검 항목 1~53)</span>
                      </span>
                      <span className="font-mono-code ml-2 shrink-0 text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        {secSelectedCount}/{secLeafPresets.length}
                      </span>
                    </button>
                  </div>

                  {/* Indented Children: 1~53 */}
                  {isSecExpanded && (
                    <div
                      className="ml-3.5 mt-0.5 space-y-0.5 border-l pl-2.5"
                      style={{ borderColor: 'var(--border-subtle)' }}
                    >
                      {filteredSecParents.map(({ parent, children }) => {
                        const allKids = secChildrenByParent.get(parent.id) ?? []
                        const hasKids = allKids.length > 0

                        if (!hasKids) {
                          const checked = selectedIds.has(parent.id)
                          return (
                            <button
                              key={parent.id}
                              type="button"
                              title={parent.description}
                              onClick={() => toggleItem(parent.id)}
                              className="flex w-full items-center gap-2 rounded px-2 py-1 text-left transition-colors hover:bg-[var(--bg-hover)] cursor-pointer"
                              style={{ color: checked ? 'var(--text-primary)' : 'var(--text-secondary)' }}
                            >
                              <CheckboxBox checked={checked} />
                              <span className="truncate text-[11.5px]">{parent.label}</span>
                            </button>
                          )
                        }

                        const selectedKidsCount = allKids.filter((k) => selectedIds.has(k.id)).length
                        const parentAllChecked = selectedKidsCount === allKids.length
                        const parentIndeterminate =
                          selectedKidsCount > 0 && selectedKidsCount < allKids.length
                        const isExpanded = q.length > 0 || expandedParents.has(parent.id)

                        return (
                          <div key={parent.id}>
                            <div className="flex w-full items-center gap-1 rounded px-1 py-1 transition-colors hover:bg-[var(--bg-hover)]">
                              <button
                                type="button"
                                onClick={() => toggleParentExpand(parent.id)}
                                aria-label={`${parent.label} 하위 항목 펼치기`}
                                className="flex h-4 w-4 shrink-0 items-center justify-center rounded cursor-pointer opacity-75 hover:opacity-100"
                                style={{ color: 'var(--text-muted)' }}
                              >
                                {isExpanded ? (
                                  <ChevronDown className="h-3 w-3" />
                                ) : (
                                  <ChevronRight className="h-3 w-3" />
                                )}
                              </button>

                              <button
                                type="button"
                                title={parent.description}
                                onClick={() => toggleGroup(allKids, parentAllChecked)}
                                className="flex min-w-0 flex-1 items-center justify-between gap-2 text-left cursor-pointer"
                                style={{
                                  color:
                                    parentAllChecked || parentIndeterminate
                                      ? 'var(--text-primary)'
                                      : 'var(--text-secondary)',
                                }}
                              >
                                <span className="flex items-center gap-2 min-w-0">
                                  <CheckboxBox
                                    checked={parentAllChecked}
                                    indeterminate={parentIndeterminate}
                                  />
                                  <span className="truncate text-[11.5px] font-medium">
                                    {parent.label}
                                  </span>
                                </span>
                                <span
                                  className="font-mono-code shrink-0 text-[10.5px]"
                                  style={{ color: 'var(--text-muted)' }}
                                >
                                  {selectedKidsCount}/{allKids.length}
                                </span>
                              </button>
                            </div>

                            {isExpanded && (
                              <div
                                className="ml-5 mt-0.5 space-y-0.5 border-l pl-2.5"
                                style={{ borderColor: 'var(--border-subtle)' }}
                              >
                                {children.map((kid) => {
                                  const kidChecked = selectedIds.has(kid.id)
                                  return (
                                    <button
                                      key={kid.id}
                                      type="button"
                                      title={kid.description}
                                      onClick={() => toggleItem(kid.id)}
                                      className="flex w-full items-center gap-2 rounded px-2 py-1 text-left transition-colors hover:bg-[var(--bg-hover)] cursor-pointer"
                                      style={{
                                        color: kidChecked
                                          ? 'var(--text-primary)'
                                          : 'var(--text-secondary)',
                                      }}
                                    >
                                      <CheckboxBox checked={kidChecked} />
                                      <span className="truncate text-[11px]">{kid.label}</span>
                                    </button>
                                  )
                                })}
                              </div>
                            )}
                          </div>
                        )
                      })}
                    </div>
                  )}
                </div>
              )
            })()}

            {filteredAppChildren.length === 0 && filteredSecParents.length === 0 && (
              <div className="py-6 text-center text-[11.5px]" style={{ color: 'var(--text-muted)' }}>
                검색 결과가 없습니다.
              </div>
            )}

            {/* Full Suite Option */}
            {!q && allPreset && (
              <div className="border-t pt-2" style={{ borderColor: 'var(--border-subtle)' }}>
                <button
                  type="button"
                  title={allPreset.description}
                  onClick={toggleAllTarget}
                  className="flex w-full items-center gap-2 rounded px-2 py-1.5 text-left transition-colors hover:bg-[var(--bg-hover)] cursor-pointer"
                >
                  <CheckboxBox checked={useAllTarget} />
                  <div className="min-w-0">
                    <div className="truncate font-semibold text-[12px]">{allPreset.label}</div>
                    <div className="truncate text-[10.5px]" style={{ color: 'var(--text-muted)' }}>
                      {allPreset.description}
                    </div>
                  </div>
                </button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

function CheckboxBox({
  checked,
  indeterminate = false,
}: {
  checked: boolean
  indeterminate?: boolean
}) {
  return (
    <span
      className="flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-[3px] border transition-colors"
      style={{
        backgroundColor: checked
          ? 'var(--accent-primary)'
          : indeterminate
            ? 'var(--accent-bg)'
            : 'transparent',
        borderColor: checked || indeterminate ? 'var(--accent-primary)' : 'var(--border-strong)',
        color: checked ? '#ffffff' : 'var(--accent-primary)',
      }}
    >
      {checked ? (
        <Check className="h-2.5 w-2.5 stroke-[3]" />
      ) : indeterminate ? (
        <Minus className="h-2.5 w-2.5 stroke-[3]" />
      ) : null}
    </span>
  )
}
