import { useEffect, useRef, useId, type ReactNode } from 'react'
import {
  X,
  FileText,
  FileSpreadsheet,
  Image,
  File,
  FileArchive,
  FileVideo,
  Music,
  FileChartColumn,
} from 'lucide-react'

export function Dialog({
  title,
  onClose,
  children,
  wide = false,
  locked = false,
}: {
  title: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
  locked?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null),
    id = useId()
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault()
        if (!locked) onClose()
      }}
    >
      <div className="dialog-head">
        <h2 id={id}>{title}</h2>
        <button className="bare icon" aria-label="关闭" disabled={locked} onClick={onClose}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}

export function FileIcon({ name }: { name: string }) {
  const ext = name.split('.').pop()!.toLowerCase()
  let icon = File,
    color = 'slate'
  if (/^(pdf)$/.test(ext)) {
    icon = FileText
    color = 'red'
  }
  if (/^(docx?|txt|md|rtf)$/.test(ext)) {
    icon = FileText
    color = 'blue'
  }
  if (/^(xlsx?|csv)$/.test(ext)) {
    icon = FileSpreadsheet
    color = 'green'
  }
  if (/^(png|jpe?g|heic|gif|bmp|webp)$/.test(ext)) {
    icon = Image
    color = 'purple'
  }
  if (/^(zip|7z|rar)$/.test(ext)) {
    icon = FileArchive
    color = 'orange'
  }
  if (/^(pptx?)$/.test(ext)) {
    icon = FileChartColumn
    color = 'orange'
  }
  if (/^(mp4|mov|avi|webm)$/.test(ext)) {
    icon = FileVideo
    color = 'purple'
  }
  if (/^(mp3|wav|flac|m4a)$/.test(ext)) {
    icon = Music
    color = 'red'
  }
  const Item = icon
  return (
    <span className={'filetype ' + color}>
      <Item size={18} />
    </span>
  )
}

export function Switch({ on, change, label }: { on: boolean; change: () => void; label: string }) {
  return (
    <button
      type="button"
      role="switch"
      aria-label={label}
      aria-checked={on}
      onClick={change}
      className="switch"
    >
      <span />
    </button>
  )
}
export function Blank({
  symbol,
  title,
  children,
}: {
  symbol: ReactNode
  title: string
  children: ReactNode
}) {
  return (
    <div className="blank">
      <span>{symbol}</span>
      <h2>{title}</h2>
      {children}
    </div>
  )
}
