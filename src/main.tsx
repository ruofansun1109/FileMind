import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import {
  ArrowDownCircle,
  AlertCircle,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  CircleHelp,
  Cpu,
  FileText,
  Folder,
  FolderOpen,
  History,
  Image,
  Monitor,
  Plus,
  Settings as Gear,
  ShieldCheck,
  SlidersHorizontal,
  Sparkles,
  Undo2,
  WandSparkles,
  X,
} from 'lucide-react'
import {
  api,
  basename,
  message,
  type Page,
  type Prefs,
  type RecordBatch,
  type Result,
  type Scan,
  type Setup,
} from './engine'
import { Dialog } from './ui'
import { Preview } from './Preview'
import { Settings, Rules, HistoryPage, Help } from './Pages'
import folder from './folder.svg'
import mark from './mark.svg'
import './style.css'
import './details.css'

const nav = [
  ['home', '智能整理', WandSparkles],
  ['rules', '整理规则', SlidersHorizontal],
  ['history', '操作历史', History],
  ['settings', '设置', Gear],
] as const
const places = [
  ['Downloads', '下载', ArrowDownCircle],
  ['Desktop', '桌面', Monitor],
  ['Documents', '文档', FileText],
] as const

function Home({ start, drag }: { start: (where: string) => void; drag: boolean }) {
  return (
    <div className="welcome scroll">
      <div className={'dropzone ' + (drag ? 'drag' : '')}>
        <img className="folder" alt="" src={folder} draggable={false} />
        <h2>{drag ? '松开以扫描文件夹' : '将文件夹拖到这里'}</h2>
        <p>预览分类和命名建议，确认后再整理</p>
        <button className="primary choose" onClick={() => start('picker')} title="Ctrl + O">
          <FolderOpen />
          选择文件夹
        </button>
      </div>
      <button className="sample" onClick={() => start('sample')}>
        <span className="papers" aria-hidden="true">
          <i />
          <i />
          <i>
            <Image />
          </i>
        </span>
        <span className="grow">
          <b>试用示例文件</b>
          <span>用 8 个示例文件体验整理和撤销</span>
        </span>
        <span className="launch">
          打开示例
          <ChevronRight />
        </span>
      </button>
    </div>
  )
}

function Scanning() {
  const [stat, setStat] = useState({ done: 0, total: 0, file: '' })
  const [stop, setStop] = useState(false)
  useEffect(() => {
    let live = true
    const t = setInterval(
      () =>
        api<typeof stat>('progress')
          .then((r) => {
            if (live) setStat(r)
          })
          .catch(() => {}),
      350,
    )
    return () => {
      live = false
      clearInterval(t)
    }
  }, [])
  return (
    <Dialog title={stop ? '正在停止扫描' : '正在扫描文件夹'} locked onClose={() => {}}>
      <p className="ellipsis">
        {stop ? '当前文件处理结束后将停止。' : stat.file || '正在读取目录…'}
      </p>
      <progress max={stat.total || 1} value={stat.total ? stat.done : undefined} />
      <div className="actions">
        <span className="grow">{!!stat.total && stat.done + ' / ' + stat.total}</span>
        <button
          disabled={stop}
          onClick={() => {
            setStop(true)
            void api('cancel')
          }}
        >
          停止扫描
        </button>
      </div>
    </Dialog>
  )
}

type Report = { result: Result; kind: 'undo' | 'apply'; path?: string; scanId?: string }
function App() {
  const [page, setPage] = useState<Page>('home')
  const [setup, setSetup] = useState<Setup>()
  const [startup, setStartup] = useState('')
  const [help, setHelp] = useState(false)
  const [scan, setScan] = useState<Scan>()
  const [busy, setBusy] = useState(false)
  const [acquiring, setAcquiring] = useState(false)
  const [drag, setDrag] = useState(false)
  const [undo, setUndo] = useState<{ id: string; count: number; path: string }>()
  const [running, setRunning] = useState(false)
  const [report, setReport] = useState<Report>()
  const [revision, setRevision] = useState(0)
  const [toast, setToast] = useState('')
  const working = useRef(false)
  const warn = (s: string) => setToast(s)
  useEffect(() => {
    async function boot() {
      try {
        setSetup(await api<Setup>('bootstrap'))
        setStartup('')
      } catch (e) {
        setStartup(message(e))
      }
    }
    if (window.pywebview?.api) void boot()
    window.addEventListener('pywebviewready', boot)
    const limit = setTimeout(() => {
      if (!window.pywebview?.api) setStartup('无法连接本机服务。请从 FileMind 桌面程序重新打开。')
    }, 6000)
    return () => {
      window.removeEventListener('pywebviewready', boot)
      clearTimeout(limit)
    }
  }, [])
  useEffect(() => {
    document.documentElement.dataset.theme = setup?.prefs.theme || 'system'
  }, [setup?.prefs.theme])
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => setToast(''), 5200)
      return () => clearTimeout(t)
    }
  }, [toast])
  async function start(where: string) {
    if (working.current || document.querySelector('dialog[open]')) return
    working.current = true
    setAcquiring(true)
    setToast('')
    const t = setTimeout(() => setBusy(true), 340)
    try {
      const next = await api<Scan | null>('scan', { where })
      if (next) {
        next.rows = next.rows.map((r) => ({ ...r, checked: !r.review && !r.error }))
        setScan(next)
        setPage('home')
      }
    } catch (e) {
      warn(message(e))
    } finally {
      working.current = false
      clearTimeout(t)
      setBusy(false)
      setAcquiring(false)
    }
  }
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if (document.querySelector('dialog[open]') || !setup || working.current) return
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'o') {
        e.preventDefault()
        void start('picker')
      }
      if (e.key === 'F1') {
        e.preventDefault()
        setHelp(true)
      }
    }
    const over = (e: DragEvent) => {
      e.preventDefault()
      if (page === 'home' && !scan && !working.current && !document.querySelector('dialog[open]'))
        setDrag(true)
    }
    const leave = (e: DragEvent) => {
      if (!e.relatedTarget || e.type === 'drop') setDrag(false)
      if (e.type === 'drop') e.preventDefault()
    }
    const drop = (e: Event) => {
      setDrag(false)
      if (page !== 'home' || scan || !setup || document.querySelector('dialog[open]')) return
      const token = (e as CustomEvent).detail
      if (token) void start(token)
      else warn('请一次拖入一个文件夹，或使用“选择文件夹”。')
    }
    window.addEventListener('keydown', key)
    window.addEventListener('dragover', over)
    window.addEventListener('dragleave', leave)
    window.addEventListener('drop', leave)
    window.addEventListener('folderdrop', drop)
    return () => {
      window.removeEventListener('keydown', key)
      window.removeEventListener('dragover', over)
      window.removeEventListener('dragleave', leave)
      window.removeEventListener('drop', leave)
      window.removeEventListener('folderdrop', drop)
    }
  }, [page, scan, setup])
  if (!setup)
    return (
      <div className="boot" role="status">
        <img src={mark} alt="FileMind" />
        {startup || '正在启动 FileMind…'}
      </div>
    )
  const { prefs, locations, categories } = setup
  async function prefsAction(method: string, payload?: unknown) {
    try {
      const p = await api<Prefs>(method, payload)
      setSetup((v) => (v ? { ...v, prefs: p } : v))
    } catch (e) {
      if (!document.querySelector('dialog[open]')) warn(message(e))
      throw e
    }
  }
  const save = (p: Prefs) => prefsAction('save', p)
  const finish = (result: Result) => {
    setReport({ kind: 'apply', result, path: scan?.path, scanId: scan?.id })
    setScan(undefined)
    setRevision((r) => r + 1)
  }
  async function restore() {
    if (!undo) return
    setRunning(true)
    try {
      const result = await api<Result>('undo', { id: undo.id })
      setUndo(undefined)
      setScan(undefined)
      setReport({ result, kind: 'undo' })
      setRevision((r) => r + 1)
    } catch (e) {
      setUndo(undefined)
      warn(message(e))
    } finally {
      setRunning(false)
    }
  }
  const requestUndo = (b: RecordBatch) => setUndo({ id: b.id, count: b.remaining, path: b.root })
  const title = page === 'home' && scan ? '整理预览' : nav.find((v) => v[0] === page)![1]
  return (
    <div className="shell">
      <aside inert={acquiring}>
        <div className="brand">
          <img src={mark} alt="" />
          <strong>FileMind</strong>
        </div>
        <nav aria-label="主导航">
          {nav.slice(0, 3).map(([id, label, Icon]) => (
            <button
              key={id}
              aria-current={page === id ? 'page' : undefined}
              onClick={() => setPage(id)}
            >
              <Icon />
              {label}
            </button>
          ))}
        </nav>
        <div className="place-title">
          常用位置
          <button
            title="添加常用位置"
            aria-label="添加常用位置"
            className="icon bare"
            onClick={() => void prefsAction('pin').catch(() => {})}
          >
            <Plus />
          </button>
        </div>
        <nav className="locations scroll" aria-label="常用位置">
          {places.map(([id, label, Icon]) => (
            <button key={id} onClick={() => start(id)} title={locations[id]}>
              <Icon />
              {label}
            </button>
          ))}
          {prefs.pins.map((p) => (
            <div className="pin" key={p}>
              <button title={p} onClick={() => start(p)}>
                <Folder />
                <span>{basename(p)}</span>
              </button>
              <button
                aria-label={'取消收藏 ' + basename(p)}
                className="bare icon"
                onClick={() => void prefsAction('unpin', { path: p }).catch(() => {})}
              >
                <X />
              </button>
            </div>
          ))}
        </nav>
        <div className="aside-foot">
          <nav>
            <button
              aria-current={page === 'settings' ? 'page' : undefined}
              onClick={() => setPage('settings')}
            >
              <Gear />
              设置
            </button>
          </nav>
          <div className="privacy">
            <ShieldCheck />
            仅在本机处理
          </div>
        </div>
      </aside>
      <main inert={acquiring}>
        <header>
          <h1>{title}</h1>
          <div className="row">
            {page !== 'settings' && (
              <button
                className="mode bare"
                title="前往设置选择本机模型"
                onClick={() => setPage('settings')}
              >
                {(page === 'home' && scan ? scan.model : prefs.model) ? <Sparkles /> : <Cpu />}
                <span>{(page === 'home' && scan ? scan.model : prefs.model) || '本地规则'}</span>
                <ChevronDown />
              </button>
            )}
            <button
              aria-label="使用帮助"
              title="使用帮助 (F1)"
              className="icon bare help"
              onClick={() => setHelp(true)}
            >
              <CircleHelp />
            </button>
          </div>
        </header>
        {page === 'home' &&
          (scan ? (
            <Preview
              key={scan.id}
              scan={scan}
              setScan={setScan}
              home={() => setScan(undefined)}
              rescan={() => start('again')}
              finish={finish}
              warn={warn}
              categories={categories}
            />
          ) : (
            <Home start={start} drag={drag} />
          ))}
        {page === 'settings' && <Settings prefs={prefs} save={save} />}
        {page === 'rules' && <Rules prefs={prefs} save={save} />}
        {page === 'history' && <HistoryPage revision={revision} undo={requestUndo} warn={warn} />}
      </main>
      {busy && <Scanning />}
      {help && <Help close={() => setHelp(false)} />}
      {undo && (
        <Dialog
          title={'撤销 ' + undo.count + ' 个文件的整理？'}
          locked={running}
          onClose={() => setUndo(undefined)}
        >
          <p>文件将恢复原名并返回原目录。已修改、移动或出现同名冲突的文件将保持现状。</p>
          <p className="path">{undo.path}</p>
          <div className="actions">
            <button disabled={running} onClick={() => setUndo(undefined)}>
              取消
            </button>
            <button disabled={running} className="primary" onClick={restore}>
              {running ? '正在撤销…' : '确认撤销'}
            </button>
          </div>
        </Dialog>
      )}
      {report && (
        <Dialog
          title={report.kind === 'apply' ? '整理结果' : '撤销结果'}
          onClose={() => setReport(undefined)}
        >
          <div className="report">
            {report.result.failed.length ? <AlertCircle /> : <CircleCheck />}
            <h2>
              {report.kind === 'apply' ? '已整理' : '已恢复'} {report.result.done} 个文件
            </h2>
          </div>
          {report.path && <p className="path">{report.path}</p>}
          {report.result.failed.length > 0 && (
            <div className="failures scroll">
              <b>跳过 {report.result.failed.length} 个文件</b>
              {report.result.failed.map((row) => (
                <p key={row.source}>
                  {row.source} · {row.error}
                </p>
              ))}
            </div>
          )}
          <div className="actions">
            {report.kind === 'apply' && report.result.done > 0 && (
              <>
                <button
                  className="bare"
                  onClick={() => {
                    setUndo({ id: report.result.id, count: report.result.done, path: report.path! })
                    setReport(undefined)
                  }}
                >
                  <Undo2 />
                  撤销
                </button>
                <button
                  onClick={() =>
                    api('reveal', { id: report.scanId }).catch((e) => {
                      setReport(undefined)
                      warn(message(e))
                    })
                  }
                >
                  打开文件夹
                </button>
              </>
            )}
            <button className="primary" onClick={() => setReport(undefined)}>
              完成
            </button>
          </div>
        </Dialog>
      )}
      {toast && (
        <div className="toast" role="alert">
          <AlertCircle />
          {toast}
          <button aria-label="关闭提示" className="bare icon" onClick={() => setToast('')}>
            <X />
          </button>
        </div>
      )}
    </div>
  )
}
createRoot(document.getElementById('root')!).render(<App />)
