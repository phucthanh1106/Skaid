import json
from collections import defaultdict
from pathlib import Path
import subprocess

from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, InputFormat, PdfFormatOption
from docling_core.types.doc import TableItem, TextItem

# Tạo bộ đọc Docling một lần để dùng lại cho cả folder.
options = PdfPipelineOptions(do_ocr=True)
docling = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})

# Extract one PDF and keep its text and tables in page order.
def extract_pdf(pdf_path):
    result = docling.convert(pdf_path)
    doc = result.document # doc has structured parts like headings, tables, paragraphs
    blocks = defaultdict(list) # blocks of content for each page (blocks[2] holds all blocks of content for page 2)
    empty_formula_pages = set()

    # Looks at each thing Docling found and then put it in blocks
    for item, _ in doc.iterate_items(traverse_pictures=True):
        # Check whether this is a table
        if isinstance(item, TableItem):
            for page in {prov.page_no for prov in item.prov}:
                blocks[page].append(("table", item.export_to_markdown(doc=doc)))
        if not isinstance(item, TextItem) or item.label.value == "page_footer":
            continue
        # This item might be normal text, title,...
        for prov in item.prov: # item.prov tells you where Docling found an item
            start, end = prov.charspan
            text = item.text[start:end].strip()
            if text:
                blocks[prov.page_no].append((item.label.value, text))
            # Handle empty page with formula
            elif item.label.value == "formula":
                empty_formula_pages.add(prov.page_no)

    # Keep every PDF page and use a leading heading when Docling finds one.
    pages = []
    for page in sorted(doc.pages):
        page_blocks = blocks[page]
        title = None
        if page_blocks and page_blocks[0][0] in {"title", "section_header"}:
            title = page_blocks[0][1]

        # Get rid of empty pages and pages with only title (check whether it's an empty page with unrecognized formula first)
        text = "\n".join(text for _, text in page_blocks).strip()

        # Try poppler if page has unrecognized formula and not actually empty
        if page in empty_formula_pages and (not text or text == title):
            raw = subprocess.check_output(["pdftotext", "-f", str(page), "-l", str(page), "-enc", "UTF-8", str(pdf_path), "-"], text=True)
            lines = [line.strip() for line in raw.splitlines() if line.strip()]

            footers = set()
            for item in doc.texts:
                if item.label.value == "page_footer" and any(prov.page_no == page for prov in item.prov):
                    footers.add(" ".join(item.text.split()))

            # Get rid of all footers
            while lines and " ".join(lines[-1].split()) in footers:
                lines.pop()

            # Only add text if the text is not title
            recovered = "\n".join(lines)
            if recovered and recovered.split() != (title or "").split():
                text = recovered

        if not text or (title is not None and text == title):
            continue

        pages.append({"page": page, "title": title, "text": text})

    return pages
