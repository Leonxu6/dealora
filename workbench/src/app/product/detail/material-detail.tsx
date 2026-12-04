import { useMaterials } from '../api'
import { when } from '../format'
import { fill, useProductText } from '../messages'
import { useNow } from '../parts'

import { DetailError, DetailHeader, DetailLoading, Formatted } from './parts'

/** One of the materials she works from, exactly as stored. Read-only here. */
export function MaterialDetail({ canGoBack, name }: { canGoBack: boolean; name: string }) {
  const text = useProductText()
  const now = useNow()
  const { data: files, isError, refetch } = useMaterials()
  const file = files?.find(item => item.name === name)

  if (!file) {
    return (
      <>
        <DetailHeader canGoBack={canGoBack}>{text.settings.materials}</DetailHeader>
        {isError ? (
          <DetailError onRetry={() => void refetch()} />
        ) : files ? (
          <p className="px-4 py-3.5 text-sm text-(--ui-text-secondary)">{text.detail.notFound}</p>
        ) : (
          <DetailLoading />
        )}
      </>
    )
  }

  return (
    <>
      <DetailHeader canGoBack={canGoBack} meta={<span>{fill(text.settings.updated, { time: when(text, file.updated_at, now) })}</span>}>
        {file.title}
      </DetailHeader>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 py-3.5" data-product-material={file.name}>
        <Formatted text={file.text} />
      </div>
    </>
  )
}
