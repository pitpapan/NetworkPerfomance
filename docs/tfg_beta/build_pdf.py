#!/usr/bin/env python3
"""
Build docs/tfg_beta/thesis_beta.pdf, a readable review copy of thesis_beta.md.
Plain A4 layout; no institutional template is implied.

Needs Python packages pypandoc_binary (bundles pandoc), weasyprint and cairosvg.
On the project host they were installed into a throwaway virtualenv:
    python3 -m venv /tmp/venv && /tmp/venv/bin/pip install pypandoc_binary weasyprint cairosvg
    /tmp/venv/bin/python docs/tfg_beta/build_pdf.py
The SVG figures are rasterized with cairosvg (at 2x) for the PDF only; the repository
keeps the SVGs as the figure sources.
"""
import os
import re
import sys
import tempfile

import cairosvg
import pypandoc
from weasyprint import HTML

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "thesis_beta.md")
OUT = os.path.join(HERE, "thesis_beta.pdf")
DATE = "2026-11-30"

CSS = """
@page { size: A4; margin: 20mm 18mm 20mm 18mm;
        @bottom-center { content: counter(page); font: 9pt 'DejaVu Sans'; color: #555; }
        @top-right { content: "Beta draft for supervisor review — provisional title"; font: 8pt 'DejaVu Sans'; color: #777; } }
html { font: 10pt/1.42 'DejaVu Serif', serif; color: #111; }
header#title-block-header { margin: 25mm 0 12mm 0; }
h1.title { font: bold 19pt/1.25 'DejaVu Sans', sans-serif; margin: 0 0 5mm 0; }
p.subtitle { font: italic 11pt/1.4 'DejaVu Serif', serif; color: #333; }
p.date { font: 10pt 'DejaVu Sans', sans-serif; color: #555; }
h2 { font: bold 13.5pt/1.3 'DejaVu Sans', sans-serif; margin-top: 9mm; page-break-after: avoid; }
h2.chapter { page-break-before: always; }
h3 { font: bold 11.5pt/1.3 'DejaVu Sans', sans-serif; margin-top: 6mm; page-break-after: avoid; }
h4 { font: bold 10.5pt/1.3 'DejaVu Sans', sans-serif; page-break-after: avoid; }
p, li { text-align: left; hyphens: auto; }
code { font: 8.8pt 'DejaVu Sans Mono', monospace; background: #f3f3f1; padding: 0 1px; }
pre { font: 7.4pt/1.25 'DejaVu Sans Mono', monospace; background: #f6f6f4; padding: 3mm;
      white-space: pre; overflow: hidden; page-break-inside: avoid; }
pre code { background: none; font-size: 7.4pt; }
table { border-collapse: collapse; width: 100%; margin: 3mm 0; font-size: 8.4pt;
        page-break-inside: auto; }
th, td { border: 0.5pt solid #bbb; padding: 1.2mm 1.6mm; vertical-align: top; }
th { background: #eeeeea; }
tr { page-break-inside: avoid; }
blockquote { margin: 3mm 8mm; color: #333; font-style: italic; }
img { max-width: 100%; display: block; margin: 4mm auto 1mm auto; }
nav#TOC { page-break-after: always; font-size: 9.5pt; }
nav#TOC ul { list-style: none; padding-left: 5mm; }
nav#TOC > ul { padding-left: 0; }
nav#TOC a { color: #111; text-decoration: none; }
a { color: #1a4f8f; text-decoration: none; }
hr { border: 0; border-top: 0.5pt solid #ccc; }
"""


def main():
    md = open(SRC, encoding="utf-8").read()
    tmp = tempfile.mkdtemp()

    def raster(m):
        alt, path = m.group(1), m.group(2)
        svg = os.path.normpath(os.path.join(HERE, path))
        png = os.path.join(tmp, os.path.basename(svg).replace(".svg", ".png"))
        cairosvg.svg2png(url=svg, write_to=png, scale=2.0)
        return "![%s](%s)" % (alt, png)

    md = re.sub(r"!\[([^\]]*)\]\(([^)]+\.svg)\)", raster, md)
    # the first-level heading becomes the title block, so it precedes the contents
    m = re.match(r"# (.+)\n", md)
    title, md = m.group(1).strip(), md[m.end():]
    html = pypandoc.convert_text(
        md, "html5", format="markdown+pipe_tables-implicit_figures",
        extra_args=["--standalone", "--toc", "--toc-depth=2", "--wrap=none",
                    "--metadata", "title=" + title,
                    "--metadata", "subtitle=Beta draft for supervisor review. Provisional title, not approved; "
                                  "no institutional template.",
                    "--metadata", "date=" + DATE])
    html = html.replace("</head>", "<style>%s</style></head>" % CSS, 1)
    # chapters (## N. ...) start on a new page; front matter and references do not
    html = re.sub(r'<h2 id="([^"]*)">(\d+\. )', r'<h2 class="chapter" id="\1">\2', html)
    HTML(string=html, base_url=HERE).write_pdf(OUT)
    print("wrote", OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
