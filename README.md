# FileMind

一款 Windows 本地文件整理助手。把下载目录或文件夹拖进来，逐项查看建议的新名称与去向，确认后再移动。可用本机规则独立运行，也可以接入 Ollama。

**[下载 Windows x64 版](https://github.com/ruofansun1109/FileMind/releases/latest/download/FileMind.exe)** · [发布说明与校验值](https://github.com/ruofansun1109/FileMind/releases/latest) · [从源码运行](#从源码运行) · [MIT 许可证](LICENSE)

![FileMind 整理预览，左侧为原文件名，右侧为建议名称与目标文件夹](docs/preview.png)

例如，示例中的 `1748234923.xlsx` 可以按工作表标题归档到 `财务/2025年3月采购清单.xlsx`。点击文件行能看到判断依据。默认规则不需要模型，也不需要 API 密钥。

<details>
<summary>查看首页与示例入口</summary>

![FileMind 首页，包含常用位置、文件夹投放区和示例入口](docs/home.png)

</details>

## 第一次使用

1. 双击 FileMind.exe。需要 Windows 10 或 11 x64 和 Microsoft Edge WebView2 运行时。程序未做数字签名。运行成品无需安装 Python、Node 或 Ollama。
2. 先点「打开示例」。每次打开都会在本机应用数据目录新建一套独立的 8 个示例副本。可用它们练习整理和撤销。
3. 选择「智能整理」，将一个文件夹拖入窗口，或单击「选择文件夹」。也可以选侧栏的下载、桌面和文档。常用位置旁的加号可以收藏其他目录。
4. 扫描仅生成建议。点任意行可核对原文节选或缩略图、修改名称和目标文件夹。目标相对于所选目录，允许用 / 分层，留空只改名。必须保留原扩展名。保存修改会勾选该行。
5. 检查「待确认」。未知类型和已经发现的冲突默认不勾选。表头复选框作用于全部筛选结果，包括其他页。切换筛选条件不会取消之前的勾选。
6. 在「确认整理」中检查完整清单，点「开始整理」才会实际移动文件。重名不会覆盖，发生冲突的项目会跳过。若预览阶段改过规则或模型，请先重新扫描。
7. 从结果窗口或「操作历史」选择撤销。历史保存在本机，关闭程序后仍可使用。已修改、已被替换、已移动、原路径被占用或原目录不可用的项目会跳过。变更检查使用设备号、文件标识、大小、修改时间，不计算文件内容哈希。撤销只还原位置和名称，不还原文件内容。重要资料请保留独立备份。

Ctrl + O 选择目录，F1 打开帮助，Esc 关闭普通对话框。设置中支持跟随系统、浅色和深色。拖放受 Windows 权限影响时，可用「选择文件夹」。

## 规则与模型

- 默认仅使用本地规则、标题和文件类型。常见通用名称可从文档首行或工作表名生成标题。关闭「建议新文件名」后，自动建议保留原名，仍可手动编辑。
- 「整理规则」支持按文件名关键词、扩展名或正文节选匹配。多项以逗号分隔，匹配任意一项即可。可开关、排序，第一条命中即停止。
- 例如选「正文包含」，输入「发票，报销」，目标填「财务/{年月}」，模板填「{日期}_{标题}」。可用 {原名}、{标题}、{日期}、{年月}，日期来自文件修改时间，模板不要加扩展名。无法提取标题时回退到原名。
- 可选 AI 模式需先在本机安装并启动 Ollama，下载本地模型，在设置里刷新并选中模型，再扫描。只请求 127.0.0.1 的 11434 端口，拒绝标为远程的模型。请只使用可信的本机服务。匹配自定义规则的项目优先使用规则，其余会把文件名、正文节选或图片缩略图交给本机模型。识图需要支持视觉的模型。服务不可用时回退到本地规则。停止扫描需等当前文件的请求结束。
- 历史与偏好保存在 %LOCALAPPDATA%\FileMind 下的 history.sqlite3 与 preferences.json。记录含路径和文件名。示例副本在其「示例文件」子目录，删除副本后对应示例记录将无法撤销。应用不把文档正文或图片写入历史数据库。

## 边界

仅处理指定文件夹第一层普通文件，不递归处理子目录。跳过快捷方式、临时文件、隐藏文件、重解析点和部分系统文件。程序拒绝磁盘根目录、用户主目录、部分系统和应用数据目录，以及含常见项目标记的目录。同步软件、其他程序或外部链接可能受改名和移动影响。

可预览常见图片、文本、DOCX、XLSX 和含可提取文字的 PDF。正文最多 4000 字，PDF 最多前 3 页，XLSX 最多前三个表的前 24 行，每行至多 20 个单元格。二进制文档与图片大于 24 MiB 或图片超过 3200 万像素会跳过内容分析。无 OCR，扫描件、加密文档和旧版 Office 文档可能只能按名称或类型归档。模型可能误判，请复核建议。

本版只验证了 Windows x64。未包含后台监控、全盘搜索、重复文件删除或在线服务。Ollama 协议和回退路径通过模拟响应测试，未实测真实权重的识别效果。

## 从源码运行

桌面界面由 React 与 TypeScript 构建，pywebview 在 Windows 上调用 WebView2。文件操作由 Python 执行，SQLite 保存还原记录。

使用 Python 3.11 x64 和 Node.js 22 或更新版本。在 PowerShell 中克隆项目，或下载源码并在解压后的目录里从创建虚拟环境这一步开始。

    git clone https://github.com/ruofansun1109/FileMind.git
    cd FileMind
    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    npm.cmd ci
    npm.cmd run build
    .\.venv\Scripts\python.exe desktop.py

dist/index.html 仅供桌面壳加载，直接在浏览器打开无法调用本机文件接口。

## 测试与打包

    npm.cmd run lint
    npm.cmd test
    .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
    .\.venv\Scripts\python.exe -B tests/native.py
    .\build.ps1 -Python (Resolve-Path .\.venv\Scripts\python.exe).Path
    $test = Start-Process .\release\FileMind.exe -ArgumentList '--self-test' -WindowStyle Hidden -Wait -PassThru
    $test.ExitCode

npm test 使用本机 Chrome 无头模式和模拟的桌面桥。可用 FILEMIND_CHROME 指定 Chrome 可执行路径。native.py 和 --self-test 使用真实 WebView2、独立临时数据库与示例副本，完成提取、勾选确认、整理、历史撤销，退出码 0 表示通过。产物在 release\FileMind.exe。

## 代码分层

- src 为 React 视图与桌面桥类型，全部静态资源打包为单一 HTML。
- desktop.py 负责原生窗口、系统目录选择、拖放以及打开目录，不监听网页服务端口。
- backend/service.py 管理设置、扫描快照、预检与一次性确认凭据。
- backend/rules.py 与 backend/analysis.py 负责规则、文本提取、图片与 Ollama 请求。
- backend/transactions.py 独立校验路径、持久化批次、执行和撤销。Windows 使用禁止覆盖的重命名，其他平台预留同卷硬链接移动分支。
- examples 是合成样例，tests 是测试集。
- Windows 依赖在 requirements.txt，跨平台迁移仍需各自的 WebView 后端、依赖调整及实机验收。

## 反馈与贡献

欢迎在 [Issues](https://github.com/ruofansun1109/FileMind/issues) 中反馈问题。请附 Windows 版本、复现步骤和经过脱敏的样例，避免公开个人目录、真实票据或历史数据库。修改文件操作逻辑时，请在临时目录中补充测试，覆盖同名冲突和撤销。

## 许可证

FileMind 原创代码和文档以 [MIT 许可证](LICENSE) 发布。第三方库、运行时和嵌入字体保留各自的许可条款，详见 [第三方声明](THIRD-PARTY-NOTICES.txt)。本项目不附带 Ollama 或模型权重。
