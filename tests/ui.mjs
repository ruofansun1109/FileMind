// Run after npm run build. Only the desktop bridge is replaced. No real folder is opened.
import assert from 'node:assert/strict'
import { access } from 'node:fs/promises'
import { after, before, test } from 'node:test'
import { chromium } from 'playwright-core'

const app = new URL('../dist/index.html', import.meta.url)
let browser
before(async () => {
  await access(app)
  browser = await chromium.launch({
    headless: true,
    executablePath:
      process.env.FILEMIND_CHROME || 'C:/Program Files/Google/Chrome/Application/chrome.exe',
  })
})
after(async () => browser?.close())

function mockDesktop() {
  const locations = {
    Downloads: 'C:\\Downloads',
    Desktop: 'C:\\Desktop',
    Documents: 'C:\\Documents',
  }
  const path = 'C:\\临时样本'
  const row = (source, name, folder, review = false) => ({
    source,
    name,
    folder,
    review,
    method: 'local',
    size: 12345,
    stamp: 1741708800,
    reason: '来自示例文件标题',
    error: '',
    note: '文本节选',
  })
  const fixture = [
    row('A.txt', '春季预算.txt', '财务'),
    row('B.png', '春日.png', '照片'),
    row('C.txt', 'C.txt', '其他', true),
  ]
  let prefs = { rename: true, theme: 'system', model: '', rules: [], pins: [] }
  let history = [],
    checked,
    release
  window.commands = []
  const ok = (value) => ({ ok: true, value: structuredClone(value) })
  const fail = (error) => ({ ok: false, error })
  window.pywebview = {
    api: {
      async call(action, data) {
        window.commands.push({ action, data: structuredClone(data) })
        switch (action) {
          case 'bootstrap':
            return ok({ prefs, locations, categories: ['财务', '照片', '其他'] })
          case 'models':
            return ok(['local:test'])
          case 'save':
            prefs = data
            return ok(prefs)
          case 'scan': {
            const { where } = data
            if (where === 'Documents') return fail('示例目录无权读取')
            if (window.holdScan)
              return new Promise((resolve) => {
                release = resolve
              })
            const rows =
              where === 'Desktop'
                ? []
                : where === 'Downloads'
                  ? Array.from({ length: 81 }, (_, i) =>
                      row('文件' + (i + 1) + '.txt', '笔记' + (i + 1) + '.txt', '文档'),
                    )
                  : fixture
            return ok({
              id: 'scan-1',
              label: '临时样本',
              path,
              rows,
              skipped: 2,
              sample: where === 'sample',
              model: '',
              fallback: where === 'again',
              errors: 0,
            })
          }
          case 'progress':
            return ok({ file: 'B.png', done: 1, total: 3 })
          case 'cancel':
            release(ok(null))
            return ok(true)
          case 'inspect':
            return ok({ text: '会议记录节选', thumbnail: '', note: '文本节选' })
          case 'check': {
            const errors = data.rows.map((r) =>
              r.name === '重名.txt' || r.source === window.conflict ? '已有同名文件' : '',
            )
            if (errors.some(Boolean)) return ok({ token: '', errors })
            checked = {
              token: 'checked-' + window.commands.length,
              rows: structuredClone(data.rows),
            }
            if (window.holdCheck)
              await new Promise((resolve) => {
                window.releaseCheck = resolve
              })
            return ok({ token: checked.token, errors: [] })
          }
          case 'apply': {
            if (window.expired || !checked || data.token !== checked.token)
              return fail('请重新确认整理方案')
            const items = checked.rows.map((r) => ({
              source: r.source,
              target: r.folder + '/' + r.name,
              undone: false,
            }))
            checked = undefined
            history = [
              {
                id: 'batch-1',
                root: path,
                created: 1741708800,
                count: items.length,
                remaining: items.length,
                items,
              },
            ]
            return ok({ id: 'batch-1', done: items.length, failed: [] })
          }
          case 'history':
            return ok(history)
          case 'undo': {
            if (data.id !== history[0]?.id) return fail('未知记录')
            history[0].remaining = 0
            history[0].items.forEach((i) => {
              i.undone = true
            })
            return ok({ id: data.id, done: history[0].count, failed: [] })
          }
          default:
            throw Error('Unexpected desktop call: ' + action)
        }
      },
    },
  }
}

function scenario(name, run) {
  test(name, { timeout: 30_000 }, async () => {
    const page = await browser.newPage({ viewport: { width: 1120, height: 760 }, locale: 'zh-CN' })
    const errors = []
    page.on('pageerror', (e) => errors.push(e.message))
    page.setDefaultTimeout(4500)
    const role = (kind, name) => page.getByRole(kind, { name, exact: true })
    const button = (name) => role('button', name)
    const click = (name) => button(name).click()
    const text = (name) => page.getByText(name, { exact: true }).waitFor()
    const calls = (action) =>
      page.evaluate(
        (key) => window.commands.filter((c) => c.action === key).map((c) => c.data),
        action,
      )
    try {
      await page.addInitScript(mockDesktop)
      await page.goto(app.href)
      await button('选择文件夹').waitFor()
      await run({ page, role, button, click, text, calls })
      assert.deepEqual(errors, [])
    } finally {
      await page.close()
    }
  })
}

scenario(
  '键盘快捷键、筛选、勾选和空搜索结果',
  async ({ page, role, button, click, text, calls }) => {
    await page.keyboard.press('F1')
    await role('dialog', '使用 FileMind').waitFor()
    await page.keyboard.press('Escape')
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    await page.keyboard.press('Control+o')
    await text('整理预览')
    assert.deepEqual(await calls('scan'), [{ where: 'picker' }])
    const all = role('checkbox', '选择全部筛选结果')
    const c = role('checkbox', '选择 C.txt')
    assert.equal(await c.isChecked(), false)
    assert.equal(await all.evaluate((el) => el.indeterminate), true)
    await click('待确认 1')
    assert.equal(await page.locator('tbody tr').count(), 1)
    await c.press('Space')
    await text('已勾选 3 个文件')
    await all.uncheck()
    await click('已勾选 2')
    assert.equal(await page.locator('tbody tr').count(), 2)
    const query = role('textbox', '搜索文件')
    await query.fill('财务')
    assert.equal(await page.locator('tbody tr').count(), 1)
    await all.uncheck()
    await text('没有匹配的文件')
    await click('显示全部')
    assert.equal(await query.inputValue(), '')
    await text('已勾选 1 个文件')
    await role('checkbox', '选择 B.png').uncheck()
    assert.equal(await button('确认整理').isDisabled(), true)
    assert.deepEqual(await calls('apply'), [])
  },
)

scenario('查看内容、手动纠错、确认执行和从历史撤销', async ({ page, role, click, text, calls }) => {
  await click('选择文件夹')
  await click('编辑 C.txt')
  const edit = role('dialog', '查看与编辑')
  await text('会议记录节选')
  await edit.getByLabel('新文件名').fill('重名.txt')
  await click('保存并勾选')
  await role('alert').waitFor()
  await text('已有同名文件')
  await edit.getByLabel('新文件名').fill('会议记录.txt')
  await edit.getByLabel('目标文件夹').fill('项目\\会议')
  await click('保存并勾选')
  await text('已勾选 3 个文件')
  await click('确认整理')
  await role('dialog', '整理这 3 个文件？').waitFor()
  await text('项目/会议/会议记录.txt')
  await click('返回预览')
  assert.deepEqual(await calls('apply'), [])
  await click('确认整理')
  await click('开始整理')
  await text('已整理 3 个文件')
  assert.equal((await calls('apply')).length, 1)
  assert.deepEqual((await calls('check')).at(-1).rows[2], {
    source: 'C.txt',
    name: '会议记录.txt',
    folder: '项目/会议',
  })
  await click('完成')
  await click('操作历史')
  await click('撤销')
  await role('dialog', '撤销 3 个文件的整理？').waitFor()
  assert.deepEqual(await calls('undo'), [])
  await click('确认撤销')
  await text('已恢复 3 个文件')
  await click('完成')
  await text('已撤销')
  assert.deepEqual(await calls('undo'), [{ id: 'batch-1' }])
})

scenario(
  '预检冲突取消勾选，失效的确认不能重复执行',
  async ({ page, role, button, click, text, calls }) => {
    await click('选择文件夹')
    await page.evaluate(() => {
      window.conflict = 'A.txt'
    })
    await click('确认整理')
    await text('已有同名文件')
    assert.equal(await role('checkbox', '选择 A.txt').isChecked(), false)
    assert.equal(await button('待确认 2').getAttribute('aria-pressed'), 'true')
    await click('关闭提示')
    await click('确认整理')
    await role('dialog', '整理这 1 个文件？').waitFor()
    assert.deepEqual(
      (await calls('check')).at(-1).rows.map((r) => r.source),
      ['B.png'],
    )
    await page.evaluate(() => {
      window.expired = true
    })
    await click('开始整理')
    await text('请重新确认整理方案')
    assert.equal(await button('开始整理').isDisabled(), true)
    await click('返回预览')
    await text('已勾选 1 个文件')
  },
)

scenario(
  '慢速预检期间锁定选择，确认清单与送检快照一致',
  async ({ page, role, click, text, calls }) => {
    await click('选择文件夹')
    await text('已勾选 2 个文件')
    const box = await role('checkbox', '选择 B.png').boundingBox()
    assert.ok(box)
    await page.evaluate(() => {
      window.holdCheck = true
    })
    await click('确认整理')
    const lock = page.getByRole('dialog')
    await lock.waitFor()
    await page.keyboard.press('Escape')
    // A real pointer click on B's original location must be intercepted by the modal.
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
    assert.equal(await lock.isVisible(), true)
    assert.equal(await page.locator('input[aria-label="选择 B.png"]').isChecked(), true)
    const [request] = await calls('check')
    assert.deepEqual(
      request.rows.map((r) => r.source),
      ['A.txt', 'B.png'],
    )
    await page.evaluate(() => window.releaseCheck())
    const confirmation = role('dialog', '整理这 2 个文件？')
    await confirmation.waitFor()
    for (const row of request.rows) {
      await confirmation.getByText(row.source, { exact: true }).waitFor()
      await confirmation.getByText(row.folder + '/' + row.name, { exact: true }).waitFor()
    }
    assert.deepEqual(await calls('apply'), [])
    await click('开始整理')
    await text('已整理 2 个文件')
    assert.equal((await calls('apply')).length, 1)
  },
)

scenario('空目录、错误反馈、重新扫描和取消长扫描', async ({ page, role, click, text, calls }) => {
  await click('操作历史')
  await text('暂无操作历史')
  await click('桌面')
  await text('没有可整理的文件')
  await click('选择其他文件夹')
  await click('文档')
  await role('alert').waitFor()
  assert.match(await role('alert').innerText(), /示例目录无权读取/)
  await click('关闭提示')
  await page.evaluate(() => {
    window.holdScan = true
  })
  await click('选择文件夹')
  await role('dialog', '正在扫描文件夹').waitFor()
  await text('B.png')
  await click('停止扫描')
  await page.getByRole('dialog').waitFor({ state: 'hidden' })
  assert.equal((await calls('cancel')).length, 1)
  await page.evaluate(() => {
    window.holdScan = false
    window.dispatchEvent(new CustomEvent('folderdrop', { detail: 'drop-ticket' }))
  })
  await click('重新扫描')
  await text('本机模型不可用，已改用本地规则。')
  assert.deepEqual((await calls('scan')).slice(-2), [{ where: 'drop-ticket' }, { where: 'again' }])
})

scenario('跨页全选、翻页、按文件名排序', async ({ page, role, click, text }) => {
  await click('下载')
  await text('已勾选 81 个文件')
  assert.equal(await page.locator('tbody tr').count(), 80)
  await click('下一页')
  assert.equal(await page.locator('tbody tr').count(), 1)
  await role('checkbox', '选择 文件81.txt').waitFor()
  await role('checkbox', '选择全部筛选结果').uncheck()
  await text('已勾选 0 个文件')
  await click('上一页')
  await click('原文件名')
  assert.match(await page.locator('tbody tr').first().innerText(), /文件81\.txt/)
})

scenario('规则创建、停用、删除和外观设置', async ({ page, role, click, text, calls }) => {
  await click('整理规则')
  await text('还没有自定义规则')
  await click('新建规则')
  await page.getByLabel('匹配方式').selectOption('extension')
  await page.getByLabel('扩展名', { exact: true }).fill('jpg，png')
  await page.getByLabel('目标文件夹').fill('照片/{年月}')
  await page.getByLabel('命名模板（可选）').fill('{日期}_{原名}')
  await click('保存规则')
  await text('扩展名为「jpg，png」')
  await role('switch', '启用规则 1').click()
  await page.getByRole('switch', { checked: false }).waitFor()
  assert.equal((await calls('save')).at(-1).rules[0].enabled, false)
  await click('删除规则 1')
  await click('删除规则')
  await text('还没有自定义规则')
  await click('设置')
  await click('深色')
  await page.locator('html[data-theme="dark"]').waitFor()
  await role('switch', '建议新文件名').click()
  await page.getByRole('switch', { checked: false }).waitFor()
  await role('combobox', 'Ollama 模型').selectOption('local:test')
  await click('智能整理')
  await text('local:test')
  const prefs = (await calls('save')).at(-1)
  assert.deepEqual(prefs, {
    rename: false,
    theme: 'dark',
    model: 'local:test',
    rules: [],
    pins: [],
  })
})
