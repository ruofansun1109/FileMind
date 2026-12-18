"""Small deterministic rules shared by preview and tests. No shell expansion."""

import re
from pathlib import Path
from datetime import datetime, timedelta

TYPES = {
    "照片": "jpg jpeg png heic bmp tif tiff webp gif avif dng cr2 nef arw",
    "文档": "doc docx pdf txt xls xlsx ppt pptx rtf md csv pages numbers key odt odp ods epub",
    "视频": "mp4 mov wmv avi flv mkv m4v webm mts",
    "音频": "wav mp3 m4a aac flac ogg wma m4b",
    "压缩包": "zip rar gz 7z tar bz2 tgz xz",
    "安装包": "exe dmg pkg msi msix apk deb rpm",
    "设计": "psd ai fig svg xd sketch indd eps",
}
WORDS = {
    "财务": "发票 报销 采购清单 账单 收据 预算 结算单 银行流水 对账 财务 invoice receipt",
    "工作": "项目 需求文档 需求说明 会议 合同 方案 汇报 设计稿 周报 月报 采购 产品规划 客户 报价 简历",
    "学习": "课程 课堂 教材 讲义 复习 作业 论文 读书",
    "旅行": "旅行计划 旅游攻略 行程单 旅行攻略 旅行清单 行程规划",
}
CATEGORIES = list(dict.fromkeys([*WORDS, *TYPES, "其他"]))
INITIAL = [
    dict(kind="keyword", match="发票，报销，收据", folder="财务", template="", enabled=True),
    dict(
        kind="keyword",
        match="会议纪要，需求文档，项目计划",
        folder="工作",
        template="",
        enabled=True,
    ),
    dict(kind="extension", match="zip，rar，7z", folder="压缩包", template="", enabled=True),
]
INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]')
RESERVED = re.compile(r"(?i)^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)")
PLACEHOLDER = re.compile(r"\{(原名|日期|年月|标题)\}")


def validate_rule(r):
    if not isinstance(r, dict) or r.get("kind") not in ("extension", "keyword", "content"):
        raise ValueError("请选择有效的匹配方式。")
    for k in ("match", "folder", "template"):
        if not isinstance(r.get(k), str) or len(r[k]) > 240:
            raise ValueError("请将每项控制在 240 个字符以内。")
    if not tokens(r["match"]):
        raise ValueError("请填写匹配条件。")
    parts = r["folder"].replace("\\", "/").split("/")
    if r["template"]:
        parts.append(r["template"])
    for piece in parts:
        if (
            not piece.strip(" .")
            or piece.strip() != piece
            or piece.endswith(".")
            or INVALID.search(piece)
            or RESERVED.match(piece)
            or re.search(r"[{}]", PLACEHOLDER.sub("", piece))
        ):
            raise ValueError("目标目录或命名模板无效。请用 / 分隔目录，检查变量和特殊字符。")
    return dict(
        kind=r["kind"],
        match=r["match"].strip(),
        folder=r["folder"].replace("\\", "/"),
        template=r["template"].strip(),
        enabled=bool(r.get("enabled")),
    )


def tokens(value):
    return [
        s.strip().lower().lstrip(".") for s in re.split(r"[,，、;；\n]", value) if s.strip(" .")
    ]


def title(text):
    for line in text.splitlines()[:5]:
        value = re.sub(r"^[#\s*]+|[。！#\s*]+$", "", line)
        value = re.sub(r"^(?:标题|主题|工作表|文档名称)[：:]\s*", "", value)
        if not value:
            continue
        if (
            any(x in value for x in ("\t", "|", ",", "，", "。", "？", "http", "@"))
            or len(value) > 44
        ):
            return ""
        value = INVALID.sub(" ", value).strip(" .")
        if len(value) > 2 and not RESERVED.match(value) and not value.isnumeric():
            return value
    return ""


def propose(path: Path, text: str, stamp: float, rules: list, rename: bool):
    ext = path.suffix.lower().lstrip(".")
    heading = title(text)
    vague = re.fullmatch(
        r"(?i)(?:(?:新建|未命名|无标题|文档|扫描件|附件|下载|untitled|document|scan|file|doc|微信图片|img|screenshot)[\w() （）.-]*|[\d_ .()-]{5,})",
        path.stem,
    )
    name = heading + path.suffix if heading and vague and rename else path.name
    try:
        dt = datetime.fromtimestamp(stamp)
    except (ValueError, OSError, OverflowError):
        try:
            dt = datetime(1970, 1, 1) + timedelta(seconds=stamp)
        except (ValueError, OverflowError):
            return dict(
                folder="其他",
                name=path.name,
                reason="修改日期超出可用范围，请手动核对",
                method="local",
                review=True,
            )
    values = {
        "标题": heading or path.stem,
        "原名": path.stem,
        "日期": dt.strftime("%Y-%m-%d"),
        "年月": dt.strftime("%Y-%m"),
    }

    def expand(s):
        return PLACEHOLDER.sub(lambda m: values[m[1]], s)

    for rule in rules:
        if not rule["enabled"]:
            continue
        kind = rule["kind"]
        for token in tokens(rule["match"]):
            if (
                ext == token
                if kind == "extension"
                else token in (text if kind == "content" else path.name).lower()
            ):
                if rule["template"] and rename:
                    name = expand(rule["template"]) + path.suffix
                reason = {"keyword": "文件名包含", "content": "正文包含", "extension": "扩展名为"}[
                    kind
                ]
                return dict(
                    folder=expand(rule["folder"]),
                    name=name,
                    reason="规则匹配 · " + reason + "“" + token + "”",
                    method="rule",
                    review=False,
                )
    for folder, words in WORDS.items():
        for word in words.split():
            if word in (path.stem + " " + text[:500]).lower():
                return dict(
                    folder=folder,
                    name=name,
                    reason="名称或正文含有“" + word + "”",
                    method="local",
                    review=False,
                )
    for folder, exts in TYPES.items():
        if ext in exts.split():
            return dict(
                folder=folder,
                name=name,
                reason="按 " + ext.upper() + " 文件类型归类",
                method="local",
                review=False,
            )
    return dict(
        folder="其他", name=name, reason="没有匹配的类别，请确认去向", method="local", review=True
    )
