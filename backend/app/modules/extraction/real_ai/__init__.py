"""Local document processing for medical record extraction."""

from .pdf_parser import UnsupportedDocument, parse_pdf

__all__ = ["UnsupportedDocument", "parse_pdf"]
