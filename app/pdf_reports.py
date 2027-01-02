import io
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from fastapi import Response
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

_font_dir = Path(reportlab.__file__).parent / "fonts"
pdfmetrics.registerFont(TTFont("WebshootVera", str(_font_dir / "Vera.ttf")))
pdfmetrics.registerFont(TTFont("WebshootVeraBold", str(_font_dir / "VeraBd.ttf")))
_title = ParagraphStyle("title", fontName="WebshootVeraBold", fontSize=19, leading=24, spaceAfter=12)
_heading = ParagraphStyle("heading", fontName="WebshootVeraBold", fontSize=11, leading=15, spaceBefore=10, spaceAfter=5)
_body = ParagraphStyle("body", fontName="WebshootVera", fontSize=9, leading=13, spaceAfter=4, splitLongWords=True)


def safe(value):
    return escape(str(value)).replace("\n", "<br/>")


def pdf_response(filename, title, subtitle, sections):
    """Sections are (heading, lines) pairs; paragraphs can flow across pages."""
    stream = io.BytesIO()
    doc = SimpleDocTemplate(stream, pagesize=A4, rightMargin=42, leftMargin=42, topMargin=45, bottomMargin=45,
                            title=title, author="Webshoot Inc.")
    story = [Paragraph("WEBSHOOT INC.", _body), Paragraph(safe(title), _title),
             Paragraph(safe(subtitle), _body), Spacer(1, 10)]
    for heading, lines in sections:
        story.append(Paragraph(safe(heading), _heading))
        story.extend(Paragraph(safe(line), _body) for line in lines)
    def footer(canvas, document):
        canvas.setFont("WebshootVera", 8)
        canvas.setFillColor(colors.HexColor("#555555"))
        canvas.drawString(42, 25, "Webshoot Inc. | " + datetime.now(timezone.utc).strftime("%Y-%m-%d UTC"))
        canvas.drawRightString(A4[0] - 42, 25, str(document.page))
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return Response(stream.getvalue(), media_type="application/pdf", headers={
        "Content-Disposition": f'attachment; filename="{filename}.pdf"', "Cache-Control": "no-store"})
