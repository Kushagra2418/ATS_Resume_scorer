import re
import io
from html import escape
from html.parser import HTMLParser
import logging

try:
    from weasyprint import HTML
    WEASYPRINT_INSTALLED = True
except (ImportError, OSError):
    HTML = None
    WEASYPRINT_INSTALLED = False

try:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.enums import TA_CENTER
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
    REPORTLAB_INSTALLED = True
except ImportError:
    REPORTLAB_INSTALLED = False

logger = logging.getLogger('ats_resume_scorer')


class _ReportTextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skipping = False

    def handle_starttag(self, tag, attrs):
        if self.skipping:
            return
        if tag in ('head', 'style', 'script'):
            self.skipping = True
        elif tag in ('h1', 'h2', 'h3'):
            self.parts.append('\n\n' + ('\x01' if tag == 'h1' else '\x02'))
        elif tag == 'li':
            self.parts.append('\n- ')
        elif tag in ('p', 'div', 'section', 'tr', 'br', 'ul', 'ol', 'footer'):
            self.parts.append('\n')
        elif tag == 'td':
            self.parts.append(' | ')

    def handle_endtag(self, tag):
        if self.skipping:
            if tag in ('head', 'style', 'script'):
                self.skipping = False
            return
        if tag in ('h1', 'h2', 'h3', 'p', 'div', 'section', 'li', 'tr', 'ul', 'ol', 'footer'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def _generate_reportlab_pdf(html_docs: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name='ReportTitle',
        parent=styles['Title'],
        alignment=TA_CENTER,
        fontName='Helvetica-Bold',
        fontSize=18,
        leading=22,
        spaceAfter=12,
    ))
    styles.add(ParagraphStyle(
        name='ReportHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=13,
        leading=16,
        spaceBefore=10,
        spaceAfter=6,
    ))
    styles.add(ParagraphStyle(
        name='ReportBody',
        parent=styles['BodyText'],
        fontName='Helvetica',
        fontSize=9,
        leading=12,
        spaceAfter=4,
    ))
    story = []

    for index, html_doc in enumerate(html_docs.values()):
        if index:
            story.append(PageBreak())

        parser = _ReportTextParser()
        parser.feed(html_doc)
        text = ''.join(parser.parts)
        lines = [re.sub(r'\s+', ' ', line).strip() for line in text.splitlines()]
        for line in lines:
            if not line:
                continue
            style = styles['ReportBody']
            if line.startswith('\x01'):
                style = styles['ReportTitle']
                line = line[1:].strip()
            elif line.startswith('\x02'):
                style = styles['ReportHeading']
                line = line[1:].strip()
            if line:
                story.append(Paragraph(escape(line), style))
                story.append(Spacer(1, 2 * mm))

    if not story:
        raise ValueError('No report content was provided for PDF generation.')

    document = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=18 * mm,
        leftMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title='ATS Resume Score Report',
    )
    document.build(story)
    return buffer.getvalue()


def generate_combined_pdf(html_docs: dict[str, str]) -> bytes:
    if not WEASYPRINT_INSTALLED:
        if REPORTLAB_INSTALLED:
            return _generate_reportlab_pdf(html_docs)
        raise ImportError(
            "PDF export requires either WeasyPrint with Cairo/Pango or the ReportLab fallback."
        )
        
    documents = []
    
    # Render all 3 HTML strings to WeasyPrint Document objects
    for name, html_str in html_docs.items():
        doc = HTML(string=html_str).render()
        documents.append(doc)
    
    # Merge them into the first document
    first_doc = documents[0]
    for other_doc in documents[1:]:
        for page in other_doc.pages:
            first_doc.pages.append(page)
            
    # Write combined PDF bytes
    pdf_bytes = first_doc.write_pdf()
    return pdf_bytes