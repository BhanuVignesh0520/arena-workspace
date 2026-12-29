"""A script as PDF: keeps the file, takes its text, and draws every page so scanned or handwritten scripts can be read too."""
import os, re, shutil
PAGES = 60

def read(pdf, folder):
    """-> {"pages", "text" (file or None), "images" (folder), "scanned"}; folder is emptied first (only this program writes there)"""
    try: import pymupdf
    except ImportError: raise ValueError("Reading PDFs needs one more Python part. Install it with: python -m pip install pymupdf")
    try: d = pymupdf.open(pdf)
    except Exception: raise ValueError("This PDF could not be opened. It may be damaged.")
    with d:
        if d.needs_pass: raise ValueError("This PDF has a password. Save a copy without one and attach that.")
        if not d.is_pdf or not len(d): raise ValueError("This file is not a readable PDF.")
        if len(d) > PAGES: raise ValueError(f"This PDF has {len(d)} pages. Attach only the script, {PAGES} pages at most.")
        if os.path.isdir(folder): shutil.rmtree(folder)
        os.makedirs(folder); T = []; thin = 0
        for i, p in enumerate(d):
            t = p.get_text("text", sort=True).replace("\r", ""); t = re.sub(r"\n{3,}", "\n\n", t).strip(); letters = len(re.findall(r"\w", t)); thin += letters < 25; T.append(f"--- page {i+1} ---\n{t}")
            z = min(2.2, 1500/max(p.rect.width, p.rect.height, 1)); p.get_pixmap(matrix=pymupdf.Matrix(z, z), alpha=False).save(os.path.join(folder, f"page_{i+1:02d}.png"))
        with open(os.path.join(folder, "text.txt"), "w", encoding="utf-8", newline="\n") as f: f.write("\n\n".join(T)+"\n")
        return {"pages": len(d), "thin": thin}
