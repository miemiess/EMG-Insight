"""Build the report PDF from its Markdown source (Markdown -> HTML -> headless Edge/Chrome).

Needs `pip install markdown` (only for this script) and Microsoft Edge or Google Chrome.
Mermaid diagrams are drawn by mermaid.js from jsDelivr, so the build needs internet access.

Run from the repository root:
    .venv\\Scripts\\python docs\\build_report_pdf.py
    .venv\\Scripts\\python docs\\build_report_pdf.py docs\\最终报告-提交版.md docs\\最终报告-提交版.pdf
"""
from __future__ import annotations

import html
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DOCS = Path(__file__).resolve().parent
DEFAULT_MD = DOCS / "最终报告-提交版.md"
BROWSERS = [
    os.environ.get("REPORT_BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    shutil.which("msedge") or "", shutil.which("chrome") or "", shutil.which("google-chrome") or "",
]

CSS = """
@page { size: A4; margin: 19mm 17mm 17mm 17mm;
  @top-left { content: "EMG-Insight  /  研究报告"; font: 600 8.5pt "Microsoft YaHei", sans-serif; color: #0f766e; }
  @top-right { content: "61.501  ·  2026"; font: 8.5pt "Microsoft YaHei", sans-serif; color: #94a3b8; }
  @bottom-left { content: "第 12 组  ·  Production Ready ML"; font: 8.5pt "Microsoft YaHei", sans-serif; color: #64748b; }
  @bottom-right { content: counter(page); font: 8.5pt "Microsoft YaHei", sans-serif; color: #64748b; } }
html { -webkit-print-color-adjust: exact; print-color-adjust: exact; }
body { font-family: "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC", sans-serif; font-size: 9.6pt;
  line-height: 1.58; color: #1f2933; margin: 0; }
h1 { font-size: 20pt; line-height: 1.35; color: #0f766e; margin: 0 0 4pt; }
.subtitle { color: #64748b; font-size: 9.5pt; margin: 0 0 14pt; padding-bottom: 8pt; border-bottom: 1.5pt solid #0f766e; }
h2 { font-size: 14pt; color: #0f766e; margin: 14pt 0 6pt; padding-top: 6pt; border-top: 1pt solid #cfe5e2; break-after: avoid; }
h2.first { margin-top: 4pt; border-top: none; }
h3 { font-size: 11pt; color: #134e4a; margin: 10pt 0 5pt; break-after: avoid; }
p { margin: 0 0 6pt; text-align: justify; }
a { color: #0f766e; text-decoration: none; }
strong { color: #0f172a; }
table { border-collapse: collapse; width: 100%; margin: 6pt 0 10pt; font-size: 8.3pt; line-height: 1.45; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th { background: #e6f2f1; color: #134e4a; font-weight: 600; text-align: left; }
th, td { border: 0.6pt solid #cbd5e1; padding: 2.5pt 4.5pt; vertical-align: top; }
td[align="right"], th[align="right"] { text-align: right; white-space: nowrap; }
code { font-family: Consolas, "Cascadia Mono", monospace; font-size: 8.4pt; background: #f1f5f9; padding: 0 2pt; border-radius: 2pt; }
pre { background: #f8fafc; border: 0.6pt solid #e2e8f0; border-radius: 3pt; padding: 6pt 8pt; white-space: pre-wrap;
  word-break: break-all; font-size: 8.2pt; line-height: 1.45; break-inside: avoid; }
pre code { background: none; padding: 0; }
p.figure { text-align: center; margin: 8pt 0 2pt; break-inside: avoid; break-after: avoid; }
p.figure img { max-width: 100%; max-height: 128mm; }
p.caption { font-size: 8.2pt; color: #475569; line-height: 1.5; margin: 2pt 0 8pt; }
pre.mermaid { background: none; border: none; text-align: center; padding: 0; margin: 8pt 0 2pt; font-family: "Microsoft YaHei"; }
pre.mermaid svg { max-width: 100% !important; max-height: 150mm; }
ol { padding-left: 18pt; margin: 0 0 8pt; }
li { margin-bottom: 3pt; }
"""

MERMAID = """
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.9.1/dist/mermaid.min.js"></script>
<script>
mermaid.initialize({startOnLoad: true, theme: "base", fontFamily: "Microsoft YaHei",
  themeVariables: {primaryColor: "#e6f2f1", primaryBorderColor: "#0f766e", primaryTextColor: "#1f2933",
                   lineColor: "#64748b", fontSize: "13px"},
  flowchart: {htmlLabels: true, curve: "basis", nodeSpacing: 28, rankSpacing: 30}});
</script>
"""


def _figure(m: re.Match, base: Path) -> str:
    """Centre a figure; small bitmaps (under 1200 px wide) get 62 % of the text width."""
    img = m.group(1)
    src = re.search(r'src="([^"]+)"', img)
    try:
        from PIL import Image
        with Image.open(base / html.unescape(src.group(1))) as im:
            if im.width < 1200:
                img = img.replace("<img ", '<img style="width: 62%" ', 1)
    except Exception:  # missing file or no Pillow: keep the default size
        pass
    return f'<p class="figure">{img}</p>'


def _caption(m: re.Match) -> str:
    """A paragraph that starts with *图 N　...* becomes a caption; text may follow the italics."""
    inner = m.group(1)
    if not re.match(r"<em>图 \d+[a-z]?　", inner):
        return m.group(0)
    end = inner.index("</em>")
    return f'<p class="caption">{inner[4:end]}{inner[end + 5:]}</p>'


def to_html(md_text: str, base: Path) -> str:
    try:
        import markdown
    except ImportError:
        sys.exit("needs the markdown package: pip install markdown")
    lines = md_text.splitlines()
    title = lines[0].lstrip("# ").strip()
    subtitle = lines[2].strip() if len(lines) > 2 else ""
    body = "\n".join(lines[3:])
    out = markdown.markdown(body, extensions=["tables", "fenced_code", "sane_lists"])
    out = re.sub(r'<pre><code class="language-mermaid">(.*?)</code></pre>',
                 lambda m: f'<pre class="mermaid">{m.group(1)}</pre>', out, flags=re.S)
    out = re.sub(r"<p>(<img [^>]+>)</p>", lambda m: _figure(m, base), out)
    out = re.sub(r"<p>(.*?)</p>", _caption, out, flags=re.S)
    out = out.replace("<h2>", '<h2 class="first">', 1)
    # An English report (almost no CJK characters) gets English page headers.
    english = len(re.findall(r"[\u4e00-\u9fff]", md_text)) < 0.005 * len(md_text)
    css, lang = CSS, "zh-CN"
    if english:
        css = CSS.replace("研究报告", "Research Report").replace("第 12 组", "Group 12")
        # Latin text needs less leading than CJK; this keeps the body near the 15-page guide.
        css += ("body { font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; font-size: 9.4pt; line-height: 1.42; }"
                "table { line-height: 1.35; } p.caption { line-height: 1.4; }")
        lang = "en"
    return (f'<!doctype html><html lang="{lang}"><head><meta charset="utf-8">'
            f'<base href="{base.as_uri()}/"><title>{html.escape(title)}</title>'
            f"<style>{css}</style>{MERMAID}</head><body>"
            f'<h1>{html.escape(title)}</h1><p class="subtitle">{html.escape(subtitle)}</p>{out}</body></html>')


def browser() -> str:
    for b in BROWSERS:
        if b and Path(b).exists():
            return b
    sys.exit("Edge or Chrome not found; set REPORT_BROWSER to its executable")


def wait_for(path: Path, timeout: float = 300.0) -> bool:
    """Edge's launcher returns at once and a child process prints, so wait for a stable file."""
    end, last = time.time() + timeout, -1
    while time.time() < end:
        size = path.stat().st_size if path.exists() else -1
        if size > 0 and size == last:
            return True
        last = size
        time.sleep(1.0)
    return False


def main() -> int:
    md = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_MD
    pdf = Path(sys.argv[2]) if len(sys.argv) > 2 else md.with_suffix(".pdf")
    page = to_html(md.read_text("utf-8"), md.resolve().parent)
    tmp = Path(tempfile.mkdtemp(prefix="report_pdf_"))
    try:
        src = tmp / "report.html"
        src.write_text(page, "utf-8")
        out = tmp / "report.pdf"
        subprocess.run([browser(), "--headless=new", "--disable-gpu", "--no-first-run",
                        f"--user-data-dir={tmp / 'profile'}", "--no-pdf-header-footer",
                        "--virtual-time-budget=30000", f"--print-to-pdf={out}", src.as_uri()],
                       check=True, capture_output=True, timeout=300)
        if not wait_for(out):
            sys.exit("browser did not write the PDF")
        shutil.copyfile(out, pdf)
    finally:
        time.sleep(2.0)                        # let the browser release its profile folder
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{pdf} ({pdf.stat().st_size / 1e6:.1f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
