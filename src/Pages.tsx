import { useEffect, useState } from 'react'
import {
  ArrowDown,
  ArrowUp,
  ArchiveRestore,
  ArrowRight,
  Check,
  ChevronRight,
  CircleCheck,
  Clock3,
  CloudOff,
  FileCog,
  Folder,
  FolderOpen,
  History,
  Monitor,
  Moon,
  Pencil,
  Plus,
  RefreshCw,
  SlidersHorizontal,
  Sun,
  Trash2,
  Undo2,
} from 'lucide-react'
import {
  api,
  basename,
  when,
  message,
  type Prefs,
  type Save,
  type Rule,
  type RecordBatch,
  type Warn,
} from './engine'
import { Blank, Dialog, Switch } from './ui'

const labels = { extension: '扩展名', content: '正文包含', keyword: '文件名包含' }
const initial: Rule = { kind: 'keyword', match: '', folder: '', template: '', enabled: true }
export function Rules({ prefs, save }: { prefs: Prefs; save: Save }) {
  const [edit, setEdit] = useState<number | null>(null)
  const [draft, setDraft] = useState(initial)
  const [error, setError] = useState('')
  const [del, setDel] = useState<number | null>(null)
  const rules = prefs.rules
  const update = (r: Rule[]) => save({ ...prefs, rules: r })
  function move(i: number, by: number) {
    const r = rules.slice()
    r.splice(i + by, 0, ...r.splice(i, 1))
    void update(r).catch(() => {})
  }
  function start(i: number) {
    setDraft(rules[i] || initial)
    setError('')
    setEdit(i)
  }
  return (
    <div className="content scroll">
      <div className="intro">
        <p>从上到下匹配，命中第一条后停止。其余文件按内容和类型分类。</p>
        <button className="primary" onClick={() => start(rules.length)}>
          <Plus />
          新建规则
        </button>
      </div>
      {rules.length === 0 ? (
        <Blank title="还没有自定义规则" symbol={<SlidersHorizontal />}>
          <p>新建规则，指定哪些文件放入同一个文件夹。</p>
        </Blank>
      ) : (
        <div className="group">
          {rules.map((r, i) => (
            <div className="ruleline" key={i}>
              <div className="order">
                <button
                  className="bare icon"
                  aria-label={'上移规则 ' + (i + 1)}
                  disabled={i === 0}
                  onClick={() => move(i, -1)}
                >
                  <ArrowUp />
                </button>
                <button
                  className="bare icon"
                  aria-label={'下移规则 ' + (i + 1)}
                  disabled={i === rules.length - 1}
                  onClick={() => move(i, 1)}
                >
                  <ArrowDown />
                </button>
              </div>
              <button
                className={'rulecopy ' + (!r.enabled ? 'muted' : '')}
                onClick={() => start(i)}
              >
                <b>
                  {labels[r.kind]}
                  {r.kind === 'extension' ? '为' : ''}「{r.match}」
                </b>
                <span>
                  <Folder size={15} />
                  {r.folder}
                  {r.template ? ' · ' + r.template : ''}
                </span>
              </button>
              <button
                className="bare icon"
                aria-label={'编辑规则 ' + (i + 1)}
                onClick={() => start(i)}
              >
                <Pencil />
              </button>
              <button
                className="bare icon"
                aria-label={'删除规则 ' + (i + 1)}
                onClick={() => setDel(i)}
              >
                <Trash2 />
              </button>
              <Switch
                on={r.enabled}
                label={'启用规则 ' + (i + 1)}
                change={() =>
                  void update(
                    rules.map((x, j) => (i === j ? { ...x, enabled: !x.enabled } : x)),
                  ).catch(() => {})
                }
              />
            </div>
          ))}
        </div>
      )}
      <p className="footnote">
        规则只影响下次扫描。编辑规则时可以在目标目录或新文件名中插入日期和原名。
      </p>
      {edit !== null && (
        <Dialog
          title={edit === rules.length ? '新建规则' : '编辑规则'}
          onClose={() => setEdit(null)}
        >
          <form
            onSubmit={async (e) => {
              e.preventDefault()
              const next = rules.slice()
              next[edit] = draft
              try {
                await update(next)
                setEdit(null)
              } catch (e) {
                setError(message(e))
              }
            }}
          >
            <label>
              匹配方式
              <select
                value={draft.kind}
                onChange={(e) => setDraft({ ...draft, kind: e.target.value as Rule['kind'] })}
              >
                {Object.entries(labels).map(([v, k]) => (
                  <option key={v} value={v}>
                    {k}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {draft.kind === 'extension' ? '扩展名' : '关键词'}
              <input
                required
                maxLength={240}
                placeholder={draft.kind === 'extension' ? 'jpg，png，webp' : '合同，协议'}
                value={draft.match}
                onChange={(e) => setDraft({ ...draft, match: e.target.value })}
              />
            </label>
            <p className="tip">多个条件用逗号分隔，匹配任一项即可。</p>
            <label>
              目标文件夹
              <input
                required
                maxLength={240}
                placeholder="工作/合同/{年月}"
                value={draft.folder}
                onChange={(e) => setDraft({ ...draft, folder: e.target.value })}
              />
            </label>
            <label>
              命名模板（可选）
              <input
                maxLength={240}
                placeholder="{日期}_{原名}"
                value={draft.template}
                onChange={(e) => setDraft({ ...draft, template: e.target.value })}
              />
            </label>
            <p className="tip">
              可用 {'{原名}、{标题}、{年月}、{日期}'}
              。日期取自修改时间，扩展名自动保留。留空沿用默认命名。
              {!prefs.rename ? '请在设置中启用重命名，模板才会生效。' : ''}
            </p>
            {error && (
              <p role="alert" className="error">
                {error}
              </p>
            )}
            <div className="actions">
              <button type="button" onClick={() => setEdit(null)}>
                取消
              </button>
              <button className="primary">保存规则</button>
            </div>
          </form>
        </Dialog>
      )}
      {del !== null && (
        <Dialog title="删除这条规则？" onClose={() => setDel(null)}>
          <p>已整理的文件不会改变。</p>
          <div className="actions">
            <button onClick={() => setDel(null)}>取消</button>
            <button
              className="danger"
              onClick={() =>
                void update(rules.filter((_, i) => i !== del))
                  .then(() => setDel(null))
                  .catch(() => {})
              }
            >
              删除规则
            </button>
          </div>
        </Dialog>
      )}
    </div>
  )
}

export function Settings({ prefs, save }: { prefs: Prefs; save: Save }) {
  const [models, setModels] = useState<string[] | null>(null)
  function refresh() {
    setModels(null)
    api<string[]>('models')
      .then(setModels)
      .catch(() => setModels([]))
  }
  useEffect(refresh, [])
  const change = (p: Partial<Prefs>) => void save({ ...prefs, ...p }).catch(() => {})
  return (
    <div className="content scroll settings">
      <h3>外观</h3>
      <div className="group">
        <div className="setting">
          <b>界面主题</b>
          <div className="seg">
            {(['system', 'light', 'dark'] as const).map((v, i) => {
              const Icon = [Monitor, Sun, Moon][i]
              return (
                <button
                  key={v}
                  aria-pressed={prefs.theme === v}
                  onClick={() => change({ theme: v })}
                >
                  <Icon />
                  {['跟随系统', '浅色', '深色'][i]}
                </button>
              )
            })}
          </div>
        </div>
      </div>
      <h3>整理偏好</h3>
      <div className="group">
        <div className="setting">
          <div>
            <b>建议新文件名</b>
            <p>根据文档标题、命名模板或 AI 建议生成新名称。</p>
          </div>
          <Switch
            on={prefs.rename}
            change={() => change({ rename: !prefs.rename })}
            label="建议新文件名"
          />
        </div>
        <div className="setting">
          <div>
            <b>扫描范围</b>
            <p>跳过子文件夹、链接、隐藏文件与临时文件。</p>
          </div>
          <span>仅当前目录</span>
        </div>
      </div>
      <h3>本地 AI</h3>
      <div className="group">
        <div className="setting">
          <div>
            <b>Ollama 模型</b>
            <p>
              {!models
                ? '正在查找本机模型…'
                : models.length
                  ? '已检测到 ' + models.length + ' 个本机模型'
                  : '未检测到本机模型，请启动 Ollama 并安装模型。'}
            </p>
          </div>
          <div className="row">
            <select
              aria-label="Ollama 模型"
              value={prefs.model}
              onChange={(e) => change({ model: e.target.value })}
            >
              <option value="">仅本地规则</option>
              {prefs.model && !models?.includes(prefs.model) && (
                <option value={prefs.model}>{prefs.model}（未连接）</option>
              )}
              {models?.map((m) => (
                <option key={m}>{m}</option>
              ))}
            </select>
            <button
              className="icon bare"
              disabled={!models}
              aria-label="重新检测模型"
              onClick={refresh}
            >
              <RefreshCw className={!models ? 'spin' : ''} />
            </button>
          </div>
        </div>
        <div className="setting">
          <div>
            <b>本机服务</b>
            <p>
              启用后，仅将未命中自定义规则的文件名、正文节选或图片缩略图交给本机模型。识别图片需视觉模型。服务不可用时回退到规则。
            </p>
          </div>
          <span>127.0.0.1:11434</span>
        </div>
      </div>
      <p className="footnote">
        FileMind 0.1.0　偏好设置和操作记录保存在此电脑。更改后重新扫描即可生效。
      </p>
    </div>
  )
}

export function HistoryPage({
  undo,
  warn,
  revision,
}: {
  undo: (b: RecordBatch) => void
  warn: Warn
  revision: number
}) {
  const [records, setRecords] = useState<RecordBatch[]>()
  const [failed, setFailed] = useState(false)
  const [tick, setTick] = useState(0)
  useEffect(() => {
    let live = true
    setFailed(false)
    api<RecordBatch[]>('history')
      .then((data) => {
        if (live) setRecords(data)
      })
      .catch((e) => {
        if (live) {
          setFailed(true)
          warn(message(e))
        }
      })
    return () => {
      live = false
    }
  }, [revision, tick])
  if (failed)
    return (
      <Blank symbol={<ArchiveRestore />} title="未能读取操作记录">
        <button onClick={() => setTick(tick + 1)}>重新加载</button>
      </Blank>
    )
  if (!records) return <div className="skeleton" aria-label="正在读取记录" />
  if (!records.length)
    return (
      <Blank symbol={<History />} title="暂无操作历史">
        <p>完成一次整理后，就可以在这里查看变更或撤销。</p>
      </Blank>
    )
  return (
    <div className="content scroll">
      <p className="intro">撤销时会跳过已修改的文件和已被占用的原路径。</p>
      <div className="group history">
        {records.map((b) => (
          <details key={b.id}>
            <summary>
              <ChevronRight />
              <span className="folder-mini">
                <FolderOpen />
              </span>
              <div className="grow">
                <b title={b.root}>{basename(b.root)}</b>
                <p title={b.root}>
                  {when(b.created)}　{b.count} 个文件
                </p>
              </div>
              {b.remaining ? (
                <button
                  onClick={(e) => {
                    e.preventDefault()
                    undo(b)
                  }}
                >
                  <Undo2 />
                  撤销{b.remaining !== b.count ? '剩余 ' + b.remaining + ' 项' : ''}
                </button>
              ) : (
                <span className="success">
                  <CircleCheck />
                  已撤销
                </span>
              )}
            </summary>
            <div className="details">
              <p className="path">{b.root}</p>
              {b.items.map((i) => (
                <div className="history-item" key={i.source}>
                  <span>{i.source}</span>
                  <ArrowRight />
                  <span>{i.target}</span>
                  {i.undone && <Check />}
                </div>
              ))}
            </div>
          </details>
        ))}
      </div>
    </div>
  )
}

export function Help({ close }: { close: () => void }) {
  return (
    <Dialog title="使用 FileMind" onClose={close}>
      <div className="guide">
        <h3>
          <FolderOpen />
          选择文件夹
        </h3>
        <p>
          拖入文件夹、选择常用位置或按 Ctrl +
          O。扫描仅检查当前层，跳过隐藏文件、快捷方式和常见项目目录。
        </p>
        <h3>
          <FileCog />
          检查每一项建议
        </h3>
        <p>
          单击文件行可查看内容、修改名称和去向。选择「待确认」检查不确定的建议。筛选不会清除其他已勾选项。
        </p>
        <h3>
          <Clock3 />
          确认后执行，随时可查
        </h3>
        <p>确认后才移动文件。到「操作历史」撤销某一批次，已变化的文件和同名冲突会保留现状。</p>
        <h3>
          <CloudOff />
          仅在本机处理
        </h3>
        <p>
          默认使用本地规则。要使用 AI，请在设置中选择本机 Ollama
          模型。文档只分析节选，扫描件暂不识别文字。
        </p>
      </div>
      <div className="actions">
        <button className="primary" onClick={close}>
          知道了
        </button>
      </div>
    </Dialog>
  )
}
