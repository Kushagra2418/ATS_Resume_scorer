import unittest
from unittest.mock import patch

from backend.services import pdf_export


class PdfExportTests(unittest.TestCase):
    def test_reportlab_fallback_generates_a_pdf(self):
        if not pdf_export.REPORTLAB_INSTALLED:
            self.skipTest("ReportLab is not installed")

        with patch.object(pdf_export, "WEASYPRINT_INSTALLED", False):
            pdf_bytes = pdf_export.generate_combined_pdf({
                "summary": "<html><body><h1>Score report</h1><p>Score: 82</p></body></html>",
                "recommendations": "<html><body><h2>Next steps</h2><p>Keep improving.</p></body></html>",
            })

        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))


if __name__ == "__main__":
    unittest.main()
