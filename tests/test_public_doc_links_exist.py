"""公开物料链接守卫（T-1327）：README / 推广文案里引用的项目内文件必须真实存在。

为什么需要：公开物料是用户第一屏，图片或文档链接一旦随重构改名/删除就变成挂图与死链，
而「文档数字一致性」那批守卫只校验数字，不校验路径——两者都失效时页面看着正常，
只是图裂了。实测审计（2026-12-14）：9 份公开物料 32 条项目内链接，当前全有效。

解析口径（与渲染器保持一致，别凭感觉）：
  · Markdown 图片/链接、HTML src/href → **按文件所在目录**解析（GitHub 渲染语义）；
  · 反引号里的项目路径（如 ``docs/xxx.md``）→ **按仓库根**解析（项目内约定写法）。
外链（http/https/mailto）、页内锚点（#）、内嵌数据（data:）和带通配符的示例路径一律跳过。
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent

PUBLIC_DOCS = (
    "README.md",
    "docs/promo-final.md",
    "docs/promo-template.md",
    "docs/publish-kit/01-掘金-juejin.md",
    "docs/publish-kit/02-知乎-zhihu.md",
    "docs/publish-kit/03-V2EX.md",
    "docs/publish-kit/04-朋友圈.md",
    "docs/index.html",
    "webapps/thesis-showcase/index.html",
)

_MD_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
_HTML_ATTR = re.compile(r"""(?:src|href)=["']([^"']+)["']""")
_CODE_PATH = re.compile(
    r"`((?:docs|pages|modules|backend|frontend-v2|scripts|tests|data|reports)/[^`\s]+)`"
)
_SKIP_PREFIX = ("http://", "https://", "mailto:", "#", "data:", "javascript:")
_SKIP_CHARS = ("{", "}", "<", ">", "*", " ")


def _resolve(doc_rel: str, token: str, *, code_path: bool) -> pathlib.Path | None:
    """把物料里的路径解析成绝对路径；不该校验的返回 None。"""
    t = token.strip()
    if not t or t.startswith(_SKIP_PREFIX):
        return None
    if any(ch in t for ch in _SKIP_CHARS):
        return None  # 通配/占位/带空格的示例路径，不当作真实链接
    base = ROOT if code_path else (ROOT / doc_rel).parent
    target = (base / t).resolve()
    try:
        target.relative_to(ROOT.resolve())
    except ValueError:
        return None  # 指向仓库外的路径不归本守卫管
    return target


def missing_links(doc_rel: str, text: str) -> list[str]:
    """返回该物料里「指向不存在文件」的项目内链接。"""
    out = []
    for pat in (_MD_LINK, _HTML_ATTR):
        for m in pat.finditer(text):
            target = _resolve(doc_rel, m.group(1), code_path=False)
            if target is not None and not target.exists():
                out.append(m.group(1).strip())
    for m in _CODE_PATH.finditer(text):
        target = _resolve(doc_rel, m.group(1), code_path=True)
        if target is not None and not target.exists():
            out.append(m.group(1).strip())
    return out


def test_all_public_doc_links_resolve():
    """9 份公开物料里的项目内链接必须全部存在；扫描面本身也要有下限。"""
    assert len(PUBLIC_DOCS) >= 8, "公开物料清单被删减，守卫覆盖面缩水"
    missing: list[str] = []
    checked = 0
    for rel in PUBLIC_DOCS:
        p = ROOT / rel
        assert p.exists(), f"公开物料缺失：{rel}（守卫不得静默跳过）"
        text = p.read_text(encoding="utf-8", errors="replace")
        bad = missing_links(rel, text)
        # 统计真实参与校验的链接数（跳过外链后），用于扫描面下限
        for pat in (_MD_LINK, _HTML_ATTR):
            for m in pat.finditer(text):
                if _resolve(rel, m.group(1), code_path=False) is not None:
                    checked += 1
        for m in _CODE_PATH.finditer(text):
            if _resolve(rel, m.group(1), code_path=True) is not None:
                checked += 1
        missing.extend(f"{rel} -> {b}" for b in bad)

    assert checked >= 25, f"只校验到 {checked} 条项目内链接，扫描面失效会让守卫空集恒真"
    assert not missing, (
        "公开物料引用了不存在的文件（渲染后是挂图/死链）：\n" + "\n".join(f" - {m}" for m in missing)
    )


def test_scanner_catches_broken_relative_link():
    """反例自测：写一个不存在的相对链接必须被抓到（防扫描器只会说「全绿」）。"""
    bad = "![图](docs/icons/definitely_not_here.svg)\n"
    assert missing_links("README.md", bad) == ["docs/icons/definitely_not_here.svg"]

    bad_html = '<img src="docs/icons/nope.svg">'
    assert missing_links("README.md", bad_html) == ["docs/icons/nope.svg"]


def test_scanner_uses_doc_directory_as_base():
    """基准口径：链接按「文件所在目录」解析，反引号路径按仓库根解析。

    docs/ 下的物料写 `docs/xxx.md` 会指向 docs/docs/xxx.md（404）——这条断言把基准钉死，
    避免有人把解析改回「一律按仓库根」，让真实死链漏网。
    """
    assert missing_links("docs/promo-final.md", "见 `docs/westock-integration.md`") == []
    # Markdown 链接按文件目录解析：docs/ + docs/promo-x.md 不存在 → 必报
    assert missing_links("docs/promo-final.md", "[x](docs/not-exist.md)") == ["docs/not-exist.md"]


def test_scanner_skips_external_anchor_and_data_uris():
    """外链 / 锚点 / data URI / 带占位符的示例路径都不参与存在性校验。"""
    text = (
        "[官网](https://example.com/a.md) "
        "[锚点](#section) "
        '<img src="data:image/png;base64,AAAA"> '
        "[邮件](mailto:a@b.com) "
        "`docs/{name}.md`"
    )
    assert missing_links("README.md", text) == []
