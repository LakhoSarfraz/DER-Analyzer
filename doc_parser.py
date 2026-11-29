import re
import os
import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

EXCLUDED_STYLE_PREFIXES = (
    "heading", "title", "subtitle", "caption", "toc", "table of contents",
    "quote", "intense quote", "bibliography", "footnote", "endnote",
)
EXCLUDED_STYLE_NAMES = {
    "list paragraph", "list", "list bullet", "list number",
    "list bullet 2", "list bullet 3", "list number 2", "list number 3",
}

VALIDATION_RE = re.compile(
    r"^(?:"
    r"On\s+\d{1,2}(?:st|nd|rd|th)?(?:\s+[a-zA-Z]+|\s*[/\-]\s*\d{1,2})"
    r"|It\s+is\s+learnt"
    r")", re.IGNORECASE
)

LIST_MARKER_RE = re.compile(
    r"^\s*(?:"
    r"[•\-\*\u2022\u25E6\u25AA\u25AB\u25CB\u25CF\u25A0]\s"
    r"|\(?\d{1,3}[\.\)]\s"
    r"|\(?[a-zA-Z][\.\)]\s"
    r"|\(?[ivxlcdmIVXLCDM]{1,7}[\.\)]\s"
    r")")

def _iter_block_items(parent):
    from docx.oxml.table import CT_Tbl
    from docx.oxml.text.paragraph import CT_P
    parent_elm = parent.element.body
    for child in parent_elm.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, parent)
        elif isinstance(child, CT_Tbl):
            yield Table(child, parent)

def _is_native_list(p):
    try:
        pPr = p._p.pPr
        return pPr is not None and pPr.numPr is not None
    except Exception: return False

def _get_clean_text(paragraph):
    text = paragraph.text
    if not text.strip(): return ""

    match = re.search(r'(On\s+\d{1,2}|It\s+is\s+learnt)', text, re.IGNORECASE)
    
    if match:
        prefix = text[:match.start()]
        if len(prefix.split()) <= 10:
            is_underlined = True
            if prefix.strip():
                char_idx = 0
                for run in paragraph.runs:
                    if char_idx >= match.start(): break
                    if run.text.strip():
                        if not run.underline:
                            is_underlined = False
                            break
                    char_idx += len(run.text)

            is_asterisk = bool(re.match(r'^\s*\*([^\*]+)\*\s*$', prefix))
            no_letters = not re.search(r'[a-zA-Z]', prefix)

            if is_underlined or is_asterisk or no_letters:
                text = text[match.start():]

    text = re.sub(r'^[^a-zA-Z]+', '', text)
    text = re.sub(r'\s+', ' ', text)

    return text.strip()

def extract_paragraphs_from_docx(file_path, min_words=10):
    if file_path.lower().endswith('.doc'):
        try:
            import win32com.client
            word = win32com.client.Dispatch("Word.Application")
            word.Visible = False
            doc = word.Documents.Open(file_path)
            new_path = file_path + "x"
            doc.SaveAs2(new_path, FileFormat=16) 
            doc.Close()
            word.Quit()
            file_path = new_path
        except ImportError:
            raise IOError("Reading .doc files requires 'pywin32' and Microsoft Word installed on this PC.\nPlease save the file as .docx.")
        except Exception as e:
            raise IOError(f"Failed to convert .doc file. Is Microsoft Word installed?\nError: {e}")

    try:
        doc = docx.Document(file_path)
    except Exception as e:
        raise IOError(f"Failed to read Word document '{file_path}'. Error: {e}")

    stats = {"headings": 0, "lists": 0, "short": 0, "imported": 0}
    result = []

    for block in _iter_block_items(doc):
        if isinstance(block, Table):
            cells_text = []
            for row in block.rows:
                for cell in row.cells:
                    cells_text.append(cell.text.strip())
            full_text = " ".join(cells_text)
            full_text = re.sub(r'\s+', ' ', full_text).strip()
            
            preview_lines = []
            for row_idx, row in enumerate(block.rows):
                if row_idx >= 2: break
                row_text = " | ".join(c.text.strip() for c in row.cells)
                preview_lines.append(re.sub(r'\s+', ' ', row_text).strip())
            preview_text = " // ".join(preview_lines)
                
            if len(full_text.split()) >= min_words:
                result.append({
                    "type": "table",
                    "text": full_text,
                    "display_text": preview_text,
                    "is_valid": True, 
                    "obj": block
                })
                stats["imported"] += 1
            else:
                stats["short"] += 1
                
        elif isinstance(block, Paragraph):
            style = getattr(block, "style", None)
            style_name = (getattr(style, "name", "") or "").strip().lower()
            
            if style_name in EXCLUDED_STYLE_NAMES or any(style_name.startswith(pref) for pref in EXCLUDED_STYLE_PREFIXES):
                stats["headings"] += 1; continue
                
            try:
                if block.paragraph_format.outline_level is not None:
                    stats["headings"] += 1; continue
            except Exception: pass
            
            if _is_native_list(block):
                stats["lists"] += 1; continue
                
            text = _get_clean_text(block)
            if not text: continue
            
            if not VALIDATION_RE.match(text) and LIST_MARKER_RE.match(text):
                stats["lists"] += 1; continue
                
            if len(text.split()) < min_words:
                stats["short"] += 1; continue
                
            is_valid = bool(VALIDATION_RE.match(text))
            
            result.append({
                "type": "paragraph",
                "text": text,
                "display_text": text,
                "is_valid": is_valid,
                "obj": block
            })
            stats["imported"] += 1

    return result, stats