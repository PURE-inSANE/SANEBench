"""Baut aus Markdown ein druckfertiges PDF (Edge/Chrome headless).

Aufruf:
    python tools/build_docs.py docs/USER_GUIDE.md docs/USER_GUIDE.pdf

Voraussetzungen: `markdown` (siehe requirements-dev.txt) und Edge/Chrome.
"""
from __future__ import annotations

import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import markdown

CSS = """
@page { size: A4; margin: 18mm 16mm 20mm 16mm; }
* { box-sizing: border-box; }
body { font-family: "Segoe UI", "Helvetica Neue", Arial, sans-serif; font-size: 10.5pt;
       line-height: 1.55; color: #1c2333; margin: 0; }
h1 { font-size: 22pt; color: #0f2743; margin: 0 0 6pt; border-bottom: 3px solid #2b6cb0; padding-bottom: 6pt; }
h2 { font-size: 14pt; color: #123a63; margin: 18pt 0 6pt; page-break-after: avoid; }
h3 { font-size: 11.5pt; color: #2b4a6f; margin: 13pt 0 4pt; page-break-after: avoid; }
p, li { orphans: 2; widows: 2; }
code { font-family: Consolas, "Cascadia Mono", monospace; font-size: 9pt;
       background: #f1f4f9; padding: 1pt 3pt; border-radius: 3pt; color: #123a63; }
pre { background: #f7f9fc; border: 1px solid #dde4ee; border-left: 3px solid #2b6cb0;
      border-radius: 4pt; padding: 7pt 9pt; overflow-x: auto; page-break-inside: avoid; }
pre code { background: transparent; padding: 0; font-size: 8.8pt; line-height: 1.4; }
table { width: 100%; border-collapse: collapse; margin: 7pt 0 11pt; font-size: 9.4pt; }
th { background: #eaf0f8; text-align: left; font-weight: 600; color: #123a63; }
th, td { border: 1px solid #d5deea; padding: 4pt 6pt; vertical-align: top; }
tr { page-break-inside: avoid; }
blockquote { margin: 9pt 0; padding: 6pt 10pt; background: #fff8e6;
             border-left: 3px solid #d69e2e; border-radius: 3pt; }
blockquote p { margin: 0; }
hr { border: none; border-top: 1px solid #dde4ee; margin: 14pt 0; }
ul, ol { margin: 5pt 0 9pt; padding-left: 18pt; }
a { color: #2b6cb0; text-decoration: none; }
.toc { background: #f7f9fc; border: 1px solid #dde4ee; border-radius: 5pt; padding: 8pt 12pt; margin: 10pt 0 16pt; }
.toc > ul { margin: 0; padding-left: 14pt; }
.toc ul ul { padding-left: 14pt; }
.toc a { color: #23405f; }
.toc::before { content: "Inhalt"; display: block; font-weight: 600; color: #123a63; margin-bottom: 4pt; }
.meta { color: #5b6b82; font-size: 9pt; margin: 0 0 14pt; }
"""

BROWSERS = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/chromium",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
]


def find_browser() -> str:
    for cand in BROWSERS:
        if Path(cand).exists():
            return cand
    for name in ("msedge", "chrome", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise SystemExit("Kein Edge/Chrome gefunden – PDF-Export nicht möglich.")


def render_html(md_path: Path, html_path: Path, title: str) -> None:
    md = markdown.Markdown(
        extensions=["extra", "tables", "fenced_code", "sane_lists", "toc"],
        extension_configs={"toc": {"toc_depth": "2-3"}},
    )
    body = md.convert(md_path.read_text(encoding="utf-8"))
    toc = md.toc
    m = re.search(r"</h1>", body)
    if m and toc:
        body = body[: m.end()] + f'<div class="toc">{toc}</div>' + body[m.end():]
    stamp = datetime.date.today().strftime("%d.%m.%Y")
    html_path.write_text(
        f"""<!doctype html><html lang="de"><head><meta charset="utf-8">
<title>{title}</title><style>{CSS}</style></head><body>
<div class="meta">{title} · Stand {stamp}</div>
{body}
</body></html>""",
        encoding="utf-8",
    )


def to_pdf(html_path: Path, pdf_path: Path) -> None:
    browser = find_browser()
    with tempfile.TemporaryDirectory() as profile:
        cmd = [
            browser,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-pdf-header-footer",
            f"--user-data-dir={profile}",
            f"--print-to-pdf={pdf_path}",
            html_path.resolve().as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if not pdf_path.exists():
        raise SystemExit(f"PDF-Export fehlgeschlagen (exit {proc.returncode}): {proc.stderr[:400]}")


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    md_path, pdf_path = Path(argv[1]), Path(argv[2])
    if not md_path.exists():
        raise SystemExit(f"Nicht gefunden: {md_path}")
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / "doc.html"
        render_html(md_path, html_path, md_path.stem.replace("_", " "))
        to_pdf(html_path, pdf_path)
    print(f"PDF: {pdf_path} ({pdf_path.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
