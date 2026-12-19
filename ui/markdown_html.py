"""Turn a reply's Markdown into the HTML subset that Qt can draw.

Everything the model writes is escaped first, so tags in a reply are shown as text
and cannot load anything.
"""
from __future__ import annotations

import re
from html import escape

from ui import theme

_KEYWORDS = {
    "python": "def class import from return if elif else for while try except finally with as pass "
              "break continue lambda yield async await True False None and or not in is raise",
    "javascript": "function const let var return if else for while try catch finally class import "
                  "export from async await new this typeof instanceof true false null undefined",
    "typescript": "function const let var return if else for while try catch finally class import "
                  "export from async await new this typeof interface type enum true false null undefined",
    "bash": "if then else fi for do done while case esac function return echo export source cd ls mkdir rm cp mv",
}
_KEYWORDS = {lang: frozenset(words.split()) for lang, words in _KEYWORDS.items()}
_ALIASES = {"py": "python", "js": "javascript", "jsx": "javascript", "ts": "typescript", "tsx": "typescript",
            "sh": "bash", "shell": "bash"}

_STRINGS = r"""|(?P<string>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')|(?P<number>\b\d+(?:\.\d+)?\b)|(?P<word>\b[A-Za-z_]\w*\b)"""
_HASH_CODE = re.compile(r"(?P<comment>#[^\n]*)" + _STRINGS)
_SLASH_CODE = re.compile(r"(?P<comment>//[^\n]*|/\*.*?\*/)" + _STRINGS, re.S)

_FENCE = re.compile(r"^\s*```+\s*([\w+#.-]*)")
_HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_RULE = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$")
_TABLE_LINE = re.compile(r"^\s*\|.*\|\s*$")
_TABLE_RULE = re.compile(r"^\s*\|[\s:|-]+\|\s*$")
_QUOTE = re.compile(r"^\s*>\s?")

_CODE_SPAN = re.compile(r"(`+)(.+?)\1")
_LINK = re.compile(r"\[([^\]\n]+)\]\((https?://[^\s)]+)\)")
_BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|(?<!\w)__(?=\S)(.+?)(?<=\S)__(?!\w)")
_ITALIC = re.compile(r"(?<![\w*])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![\w*])|(?<!\w)_(?=[^\s_])(.+?)(?<=[^\s_])_(?!\w)")


def code_blocks(text: str) -> list[str]:
    """The code in each fenced block, in order. The "Copy" links count in this order."""
    blocks, current = [], None
    for line in text.split("\n"):
        if _FENCE.match(line):
            if current is None:
                current = []
                blocks.append(current)
            else:
                current = None
        elif current is not None:
            current.append(line)
    return ["\n".join(b) for b in blocks]


def to_html(text: str) -> str:
    c = theme.current()
    lines = text.split("\n")
    out: list[str] = []
    paragraph: list[str] = []
    code_count = 0

    def flush():
        if paragraph:
            out.append(f'<p style="margin:0 0 10px;line-height:145%">{"<br>".join(paragraph)}</p>')
            paragraph.clear()

    i = 0
    while i < len(lines):
        line = lines[i]
        if fence := _FENCE.match(line):
            flush()
            end = next((j for j in range(i + 1, len(lines)) if _FENCE.match(lines[j])), len(lines))
            out.append(_code_html("\n".join(lines[i + 1:end]), fence[1], code_count, c))
            code_count += 1
            i = end + 1
            continue
        if not line.strip():
            flush()
        elif heading := _HEADING.match(line):
            flush()
            size = {1: 20, 2: 17}.get(len(heading[1]), 15)
            out.append(f'<p style="margin:12px 0 6px;font-family:\'{theme.HEADING_FONT}\';font-size:{size}px;'
                       f'font-weight:600">{_inline(heading[2], c)}</p>')
        elif _RULE.match(line):
            flush()
            out.append("<hr>")
        elif _ITEM.match(line):
            flush()
            i, html = _list_html(lines, i, c)
            out.append(html)
            continue
        elif _TABLE_LINE.match(line) and i + 1 < len(lines) and _TABLE_RULE.match(lines[i + 1]):
            flush()
            end = next((j for j in range(i, len(lines)) if not _TABLE_LINE.match(lines[j])), len(lines))
            out.append(_table_html(lines[i:end], c))
            i = end
            continue
        elif _QUOTE.match(line):
            flush()
            end = next((j for j in range(i, len(lines)) if not _QUOTE.match(lines[j])), len(lines))
            quote = "<br>".join(_inline(_QUOTE.sub("", q), c) for q in lines[i:end])
            out.append(f'<p style="margin:0 0 10px 16px;color:{c["text_secondary"]}">{quote}</p>')
            i = end
            continue
        else:
            paragraph.append(_inline(line, c))
        i += 1
    flush()
    return "".join(out)


def _inline(text: str, c: dict) -> str:
    spans: list[str] = []

    def keep(html: str) -> str:
        spans.append(html)
        return f"\x00{len(spans) - 1}\x00"

    def code(m):
        return keep(f'<code style="font-family:\'{theme.CODE_FONT}\';font-size:13px;background-color:{c["bg_code"]};'
                    f'color:{c["text_code"]}">&nbsp;{escape(m[2].strip())}&nbsp;</code>')

    def link(m):
        return keep(f'<a style="color:{c["link"]}" href="{escape(m[2])}">{escape(m[1])}</a>')

    text = text.replace("\x00", "")
    text = _LINK.sub(link, _CODE_SPAN.sub(code, text))
    text = escape(text, quote=False)
    text = _BOLD.sub(lambda m: f"<b>{m[1] or m[2]}</b>", text)
    text = _ITALIC.sub(lambda m: f"<i>{m[1] or m[2]}</i>", text)
    # A link's text can hold a code span, so the innermost comes back last.
    for n in range(len(spans) - 1, -1, -1):
        text = text.replace(f"\x00{n}\x00", spans[n])
    return text


def _list_html(lines: list[str], i: int, c: dict) -> tuple[int, str]:
    """Read one list, with any lists indented under its items."""
    indent = len(_ITEM.match(lines[i])[1])
    number = lines[i].strip()[0].isdigit()
    start = int(re.match(r"\d+", lines[i].strip())[0]) if number else 1
    items: list[str] = []
    while i < len(lines):
        line = lines[i]
        item = _ITEM.match(line)
        depth = len(line) - len(line.lstrip())
        if item and depth > indent + 1 and items:
            i, inner = _list_html(lines, i, c)
            items[-1] += inner
            continue
        if item and depth >= indent and item[2][0].isdigit() == number:
            items.append(_inline(item[3], c))
        elif not line.strip():
            # A blank line ends the list unless another item follows it.
            after = _ITEM.match(lines[i + 1]) if i + 1 < len(lines) else None
            if not after or len(after[1]) < indent or after[2][0].isdigit() != number:
                break
        elif item or depth <= indent or _FENCE.match(line):
            break
        else:
            items[-1] += "<br>" + _inline(line.strip(), c)
        i += 1
    tag = "ol" if number else "ul"
    first = f' start="{start}"' if number else ""
    body = "".join(f'<li style="margin:0 0 4px;line-height:140%">{item}</li>' for item in items)
    return i, f'<{tag}{first} style="margin:0 0 10px">{body}</{tag}>'


def _table_html(rows: list[str], c: dict) -> str:
    html = []
    for n, row in enumerate(rows):
        if n == 1:
            continue
        tag, color = ("th", c["bg_popover"]) if n == 0 else ("td", c["bg_primary"])
        cells = row.strip().strip("|").split("|")
        html.append("<tr>" + "".join(
            f'<{tag} align="left" bgcolor="{color}">{_inline(cell.strip(), c)}</{tag}>' for cell in cells) + "</tr>")
    return (f'<table cellspacing="0" cellpadding="7" border="1" style="border-collapse:collapse;'
            f'border-color:{c["border_strong"]};margin:0 0 10px">{"".join(html)}</table>')


def _code_html(code: str, lang: str, number: int, c: dict) -> str:
    # Qt draws borders and padding on tables only, so a code block is a table.
    return (
        f'<table width="100%" cellspacing="0" cellpadding="8" style="margin:2px 0 12px">'
        f'<tr><td bgcolor="{c["bg_popover"]}" style="font-size:12px;color:{c["text_secondary"]}">'
        f'{escape(lang) or "code"}</td>'
        f'<td bgcolor="{c["bg_popover"]}" align="right" style="font-size:12px">'
        f'<a style="color:{c["link"]};text-decoration:none" href="copy:{number}">Copy</a></td></tr>'
        f'<tr><td colspan="2" bgcolor="{c["bg_code"]}">'
        f'<pre style="margin:0;white-space:pre-wrap;font-family:\'{theme.CODE_FONT}\';font-size:13px;'
        f'line-height:140%">{_highlight(code, lang, c)}</pre></td></tr></table>')


def _highlight(code: str, lang: str, c: dict) -> str:
    lang = _ALIASES.get(lang.lower(), lang.lower())
    keywords = _KEYWORDS.get(lang, frozenset())
    pattern = _HASH_CODE if lang in ("", "python", "bash", "yaml", "toml", "ruby", "r") else _SLASH_CODE
    out, last = [], 0
    for m in pattern.finditer(code):
        out.append(escape(code[last:m.start()], quote=False))
        kind, part = m.lastgroup, escape(m[0], quote=False)
        if kind == "word":
            kind = "keyword" if m[0] in keywords else ""
        out.append(f'<span style="color:{c["code_" + kind]}">{part}</span>' if kind else part)
        last = m.end()
    out.append(escape(code[last:], quote=False))
    return "".join(out)
