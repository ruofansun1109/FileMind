import { useState, useEffect, useRef } from 'react'
import {
  AlertTriangle,
  ArrowRight,
  ArrowUpDown,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Folder,
  FolderOpen,
  Pencil,
  RefreshCw,
  Search,
  Sparkles,
  X,
} from 'lucide-react'
import {
  api,
  bytes,
  when,
  message,
  target,
  type Row,
  type Scan,
  type Warn,
  type Result,
} from './engine'
import { Blank, Dialog, FileIcon } from './ui'

function Review({
  scan,
  row,
  close,
  save,
  categories,
}: {
  scan: Scan
  row: Row
  close: () => void
  save: (row: Row) => void
  categories: string[]
}) {
  const [name, setName] = useState(row.name)
  const [folder, setFolder] = useState(row.folder)
  const [err, setErr] = useState('')
  const [info, setInfo] = useState<{ text: string; thumbnail: string; note: string }>()
  const [pending, setPending] = useState(false)
  useEffect(() => {
    let live = true
    api<typeof info>('inspect', { id: scan.id, source: row.source })
      .then((v) => {
        if (live) setInfo(v)
      })
      .catch((e) => {
        if (live) setErr(message(e))
      })
    return () => {
      live = false
    }
  }, [scan.id, row.source])
  return (
    <Dialog wide title="查看与编辑" onClose={close} locked={pending}>
      <div className="fileline">
        <FileIcon name={row.source} />
        <div>
          <b>{row.source}</b>
          <p>
            {bytes(row.size)}　{when(row.stamp)} 修改
          </p>
        </div>
      </div>
      <div className="evidence">
        {!info && <p>{err ? '无法读取预览' : '正在读取预览…'}</p>}
        {info?.thumbnail ? (
          <img src={info.thumbnail} alt="原图缩略图" />
        ) : (
          info && <pre>{info.text || info.note}</pre>
        )}
      </div>
      <p className="basis">
        {row.method === 'ai' ? <Sparkles /> : <CircleAlert />}
        {row.reason}
      </p>
      <form
        onSubmit={async (e) => {
          e.preventDefault()
          setPending(true)
          const next = {
            ...row,
            name: name.trim(),
            folder: folder.trim().replaceAll('\\', '/'),
            reason: '已手动核对',
            method: 'manual' as const,
            review: false,
            error: '',
            checked: true,
          }
          try {
            const { errors } = await api<{ errors: string[] }>('check', {
              id: scan.id,
              rows: [next],
            })
            if (errors.length) {
              setErr(errors[0])
              return
            }
            save(next)
          } catch (e) {
            setErr(message(e))
          } finally {
            setPending(false)
          }
        }}
      >
        <div className="editfields">
          <label>
            新文件名
            <input
              value={name}
              maxLength={255}
              required
              onChange={(e) => setName(e.target.value)}
            />
          </label>
          <label>
            目标文件夹
            <input
              list="categories"
              value={folder}
              placeholder="原目录"
              onChange={(e) => setFolder(e.target.value)}
            />
            <datalist id="categories">
              {categories.map((c) => (
                <option key={c}>{c}</option>
              ))}
            </datalist>
          </label>
        </div>
        <p className="tip">保留原扩展名。目录可用 / 分层，留空只改名。</p>
        {err && (
          <p className="error" role="alert">
            {err}
          </p>
        )}
        <div className="actions">
          <button type="button" onClick={close}>
            取消
          </button>
          <button className="primary" disabled={pending}>
            保存并勾选
          </button>
        </div>
      </form>
    </Dialog>
  )
}

function Checkbox({
  partial,
  ...props
}: { partial: boolean } & React.InputHTMLAttributes<HTMLInputElement>) {
  const ref = useRef<HTMLInputElement>(null)
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = partial
  }, [partial])
  return <input type="checkbox" ref={ref} {...props} />
}

const limit = 80
export function Preview({
  scan,
  setScan,
  home,
  rescan,
  finish,
  warn,
  categories,
}: {
  scan: Scan
  setScan: (v: Scan) => void
  home: () => void
  rescan: () => void
  finish: (v: Result) => void
  warn: Warn
  categories: string[]
}) {
  const [edit, setEdit] = useState<Row | null>(null)
  const [filter, setFilter] = useState(0)
  const [query, setQuery] = useState('')
  const [page, setPage] = useState(0)
  const [sort, setSort] = useState<keyof Pick<Row, 'source' | 'name' | 'folder'>>('source')
  const [desc, setDesc] = useState(false)
  const [busy, setBusy] = useState(false)
  const [frozen, setFrozen] = useState<Row[]>([])
  const [token, setToken] = useState('')
  const [invalid, setInvalid] = useState('')
  const list = useRef<HTMLDivElement>(null)
  const rows = scan.rows
  const flagged = (r: Row) => r.error || r.review
  const flaggedCount = rows.filter(flagged).length
  const checked = rows.filter((r) => r.checked)
  const shown = rows
    .filter(
      (r) =>
        (!filter || (filter === 1 ? flagged(r) : r.checked)) &&
        (r.source + ' ' + r.name + ' ' + r.folder)
          .toLowerCase()
          .includes(query.toLowerCase().trim()),
    )
    .sort((a, b) => a[sort].localeCompare(b[sort], 'zh-CN', { numeric: true }) * (desc ? -1 : 1))
  const count = shown.filter((r) => r.checked).length
  const maxPage = Math.max(0, Math.ceil(shown.length / limit) - 1)
  const current = Math.min(page, maxPage)
  const visible = shown.slice(current * limit, (current + 1) * limit)
  const reset = () => {
    setPage(0)
    list.current?.scrollTo(0, 0)
  }
  const change = (row: Row) =>
    setScan({ ...scan, rows: rows.map((r) => (r.source === row.source ? row : r)) })
  const ids = new Set(shown.map((r) => r.source))
  const toggle = (v: boolean) =>
    setScan({ ...scan, rows: rows.map((r) => (ids.has(r.source) ? { ...r, checked: v } : r)) })
  const reveal = () => api('reveal', { id: scan.id }).catch((e) => warn(message(e)))
  async function prepare() {
    setFrozen(checked)
    setBusy(true)
    try {
      const result = await api<{ token: string; errors: string[] }>('check', {
        id: scan.id,
        rows: checked.map(({ source, name, folder }) => ({ source, name, folder })),
      })
      if (!result.token) {
        const map = new Map(checked.map((r, i) => [r.source, result.errors[i]]))
        setScan({
          ...scan,
          rows: rows.map((r) =>
            map.has(r.source)
              ? { ...r, error: map.get(r.source)!, checked: !map.get(r.source) }
              : r,
          ),
        })
        setQuery('')
        setFilter(1)
        reset()
        warn('已取消勾选存在冲突的文件，请点击对应行检查名称和目录。')
      } else {
        setInvalid('')
        setToken(result.token)
      }
    } catch (e) {
      warn(message(e))
    } finally {
      setBusy(false)
    }
  }
  async function apply() {
    setBusy(true)
    try {
      finish(await api<Result>('apply', { token }))
      setToken('')
    } catch (e) {
      setInvalid(message(e))
    } finally {
      setBusy(false)
    }
  }
  const sortHead = (field: typeof sort, text: string) => (
    <th aria-sort={sort === field ? (desc ? 'descending' : 'ascending') : 'none'}>
      <button
        className="bare"
        onClick={() => {
          setSort(field)
          setDesc(field === sort ? !desc : false)
          reset()
        }}
      >
        {text}
        {sort === field ? <ChevronDown className={desc ? 'reverse' : ''} /> : <ArrowUpDown />}
      </button>
    </th>
  )
  return (
    <div className="preview">
      <div className="directory">
        <button
          className="icon bare"
          onClick={home}
          title="返回选择文件夹"
          aria-label="返回选择文件夹"
        >
          <ChevronLeft />
        </button>
        <span className="folder-mini">
          <FolderOpen />
        </span>
        <div className="grow">
          <h2>{scan.label}</h2>
          <button onClick={reveal} className="path bare" title={scan.path}>
            {scan.path}
          </button>
        </div>
        <button onClick={rescan} className="bare">
          <RefreshCw />
          重新扫描
        </button>
      </div>
      {scan.fallback && (
        <p className="notice">
          <AlertTriangle />
          本机模型不可用，已改用本地规则。
        </p>
      )}
      {!scan.fallback && scan.errors > 0 && (
        <p className="notice">
          <AlertTriangle />
          {scan.errors} 个文件无法生成 AI 建议，已标记待确认。
        </p>
      )}
      {rows.length === 0 ? (
        <Blank title="没有可整理的文件" symbol={<FolderOpen />}>
          <p>
            只扫描当前目录。
            {scan.skipped > 0 ? '已跳过 ' + scan.skipped + ' 个受保护或不可读的文件。' : ''}
          </p>
          <button className="primary" onClick={home}>
            选择其他文件夹
          </button>
        </Blank>
      ) : (
        <>
          <div className="tools">
            <div className="seg">
              {['全部 ' + rows.length, '待确认 ' + flaggedCount, '已勾选 ' + checked.length].map(
                (text, i) => (
                  <button
                    key={i}
                    aria-pressed={filter === i}
                    onClick={() => {
                      setFilter(i)
                      reset()
                    }}
                  >
                    {text}
                  </button>
                ),
              )}
            </div>
            <div className="search">
              <Search />
              <input
                aria-label="搜索文件"
                placeholder="搜索文件或目录"
                value={query}
                onChange={(e) => {
                  setQuery(e.target.value)
                  reset()
                }}
              />
              {query && (
                <button
                  className="bare icon"
                  aria-label="清除搜索"
                  onClick={() => {
                    setQuery('')
                    reset()
                  }}
                >
                  <X />
                </button>
              )}
            </div>
          </div>
          <div className="list scroll" ref={list}>
            <table>
              <colgroup>
                <col style={{ width: '43px' }} />
                <col style={{ width: '30%' }} />
                <col style={{ width: '29%' }} />
                <col />
                <col style={{ width: '54px' }} />
              </colgroup>
              <thead>
                <tr>
                  <th>
                    <Checkbox
                      aria-label="选择全部筛选结果"
                      partial={count > 0 && count < shown.length}
                      checked={!!shown.length && count === shown.length}
                      disabled={!shown.length}
                      onChange={(e) => toggle(e.target.checked)}
                    />
                  </th>
                  {sortHead('source', '原文件名')}
                  {sortHead('name', '建议文件名')}
                  {sortHead('folder', '目标文件夹')}
                  <th aria-label="编辑" />
                </tr>
              </thead>
              <tbody>
                {visible.map((r) => (
                  <tr
                    key={r.source}
                    className={flagged(r) ? 'flagged' : ''}
                    onClick={() => setEdit(r)}
                  >
                    <td onClick={(e) => e.stopPropagation()}>
                      <input
                        type="checkbox"
                        aria-label={'选择 ' + r.source}
                        checked={!!r.checked}
                        onChange={(e) => change({ ...r, checked: e.target.checked })}
                      />
                    </td>
                    <td title={r.source}>
                      <div className="filecell">
                        <FileIcon name={r.source} />
                        <span>{r.source}</span>
                      </div>
                    </td>
                    <td title={r.error || r.reason}>
                      <div className={'proposal ' + (r.name !== r.source ? 'changed' : '')}>
                        <span>{r.name}</span>
                        {r.method === 'ai' && <Sparkles />}
                      </div>
                      {flagged(r) && (
                        <small>
                          <CircleAlert />
                          {r.error || '待确认'}
                        </small>
                      )}
                    </td>
                    <td title={r.folder || '原目录'}>
                      <div className="filecell">
                        <Folder className="smallfolder" />
                        <span>{r.folder || '原目录'}</span>
                      </div>
                    </td>
                    <td>
                      <button className="icon bare" aria-label={'编辑 ' + r.source}>
                        <Pencil />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!visible.length && (
              <Blank title="没有匹配的文件" symbol={<Search />}>
                <button
                  onClick={() => {
                    setQuery('')
                    setFilter(0)
                    reset()
                  }}
                >
                  显示全部
                </button>
              </Blank>
            )}
          </div>
          {maxPage > 0 && (
            <div className="pager">
              <button
                className="bare icon"
                aria-label="上一页"
                disabled={!current}
                onClick={() => {
                  setPage(current - 1)
                  list.current?.scrollTo(0, 0)
                }}
              >
                <ChevronLeft />
              </button>
              {current + 1} / {maxPage + 1}
              <button
                className="bare icon"
                aria-label="下一页"
                disabled={current === maxPage}
                onClick={() => {
                  setPage(current + 1)
                  list.current?.scrollTo(0, 0)
                }}
              >
                <ChevronRight />
              </button>
            </div>
          )}
          <div className="bottom">
            <div>
              <b>已勾选 {checked.length} 个文件</b>
              <span>
                {checked.filter((r) => r.name !== r.source).length} 个将改名
                {scan.skipped ? ' · 跳过 ' + scan.skipped + ' 个' : ''}
              </span>
            </div>
            <button className="primary" disabled={!checked.length || busy} onClick={prepare}>
              <Check />
              确认整理
            </button>
          </div>
        </>
      )}
      {edit && (
        <Review
          row={edit}
          scan={scan}
          close={() => setEdit(null)}
          save={(r) => {
            change(r)
            setEdit(null)
          }}
          categories={categories}
        />
      )}
      {busy && !token && (
        <Dialog title="正在核对文件" locked onClose={() => {}}>
          <p>检查目标目录和文件名是否冲突…</p>
          <progress />
        </Dialog>
      )}
      {token && (
        <Dialog
          title={'整理这 ' + frozen.length + ' 个文件？'}
          onClose={() => setToken('')}
          locked={busy}
        >
          <p>
            {scan.sample ? '本次仅处理示例副本。' : ''}将移动{' '}
            {frozen.filter((r) => r.folder).length} 个文件，重命名{' '}
            {frozen.filter((r) => r.name !== r.source).length} 个文件。可在操作历史中撤销。
          </p>
          <div className="confirm-list scroll">
            {frozen.map((r) => (
              <div key={r.source}>
                <span>{r.source}</span>
                <ArrowRight />
                <span>{target(r)}</span>
              </div>
            ))}
          </div>
          {invalid && (
            <p className="error" role="alert">
              {invalid}
            </p>
          )}
          <div className="actions">
            <button disabled={busy} onClick={() => setToken('')}>
              返回预览
            </button>
            <button className="primary" disabled={busy || !!invalid} onClick={apply}>
              {busy ? '正在整理…' : '开始整理'}
            </button>
          </div>
        </Dialog>
      )}
    </div>
  )
}
