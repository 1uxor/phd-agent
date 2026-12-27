"""LaTeX compilation: pdflatex (local), Docker, or tectonic fallback."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

GENERATED_DIR = Path(__file__).resolve().parent.parent / "data" / "cv" / "generated"
SOURCE_CV = Path(__file__).resolve().parent.parent / "data" / "cv" / "cv_saad_filali.tex"
PHOTO_DIR = Path(__file__).resolve().parent.parent / "data" / "cv" / "photo"
TIMEOUT = 60


def _find_compiler() -> str:
    """Detect which LaTeX compiler is available."""
    if shutil.which("pdflatex"):
        return "pdflatex"
    if shutil.which("tectonic"):
        return "tectonic"
    if shutil.which("docker"):
        return "docker"
    raise RuntimeError(
        "No LaTeX compiler found. Install pdflatex (MiKTeX/TeX Live), tectonic, or Docker."
    )


def _compile_pdflatex(tex_path: Path, work_dir: Path) -> Path:
    """Compile with pdflatex (run twice for references)."""
    for _ in range(2):
        result = subprocess.run(
            ["pdflatex", "-interaction=nonstopmode", "-output-directory", str(work_dir), str(tex_path)],
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            cwd=str(work_dir),
        )
    pdf_path = work_dir / tex_path.with_suffix(".pdf").name
    if not pdf_path.exists():
        raise RuntimeError(f"pdflatex failed:\n{result.stdout[-2000:]}\n{result.stderr[-500:]}")
    return pdf_path


def _compile_tectonic(tex_path: Path, work_dir: Path) -> Path:
    """Compile with tectonic."""
    result = subprocess.run(
        ["tectonic", str(tex_path), "--outdir", str(work_dir)],
        capture_output=True,
        text=True,
        timeout=TIMEOUT,
        cwd=str(work_dir),
    )
    pdf_path = work_dir / tex_path.with_suffix(".pdf").name
    if not pdf_path.exists():
        raise RuntimeError(f"tectonic failed:\n{result.stdout[-2000:]}\n{result.stderr[-500:]}")
    return pdf_path


def _compile_docker(tex_path: Path, work_dir: Path) -> Path:
    """Compile with Docker texlive image."""
    result = subprocess.run(
        [
            "docker", "run", "--rm",
            "-v", f"{work_dir}:/work",
            "-w", "/work",
            "texlive/texlive:latest-small",
            "pdflatex", "-interaction=nonstopmode", tex_path.name,
        ],
        capture_output=True,
        text=True,
        timeout=TIMEOUT + 30,  # extra time for Docker overhead
        cwd=str(work_dir),
    )
    pdf_path = work_dir / tex_path.with_suffix(".pdf").name
    if not pdf_path.exists():
        raise RuntimeError(f"Docker pdflatex failed:\n{result.stdout[-2000:]}\n{result.stderr[-500:]}")
    return pdf_path


def compile_tex(tex_path: Path, work_dir: Path | None = None) -> Path:
    """
    Compile a .tex file to PDF.

    Args:
        tex_path: Path to the .tex file
        work_dir: Directory for output files (defaults to tex_path's parent)

    Returns:
        Path to the generated PDF
    """
    if work_dir is None:
        work_dir = tex_path.parent
    work_dir.mkdir(parents=True, exist_ok=True)

    # Copy the tex file to work_dir if it's not already there
    if tex_path.parent.resolve() != work_dir.resolve():
        dest = work_dir / tex_path.name
        shutil.copy2(tex_path, dest)
        tex_path = dest

    compiler = _find_compiler()

    if compiler == "pdflatex":
        return _compile_pdflatex(tex_path, work_dir)
    if compiler == "tectonic":
        return _compile_tectonic(tex_path, work_dir)
    return _compile_docker(tex_path, work_dir)


def compile_offer_cv(offer_id: int, tex_content: str) -> Path:
    """
    Write adapted CV tex and compile it for a specific offer.

    Returns path to the generated PDF.
    """
    out_dir = GENERATED_DIR / str(offer_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Copy photo directory so \includegraphics{photo/photo} resolves
    dest_photo = out_dir / "photo"
    if PHOTO_DIR.exists() and not dest_photo.exists():
        shutil.copytree(PHOTO_DIR, dest_photo)

    tex_path = out_dir / "cv.tex"
    tex_path.write_text(tex_content, encoding="utf-8")

    return compile_tex(tex_path, out_dir)


def compile_aptitude_doc(offer_id: int, tex_content: str) -> Path:
    """
    Write aptitude document tex and compile it for a specific offer.

    Returns path to the generated PDF.
    """
    out_dir = GENERATED_DIR / str(offer_id)
    out_dir.mkdir(parents=True, exist_ok=True)

    tex_path = out_dir / "aptitude.tex"
    tex_path.write_text(tex_content, encoding="utf-8")

    return compile_tex(tex_path, out_dir)


def get_pdf_page_count(pdf_path: Path) -> int:
    """Get the number of pages in a PDF using pdfinfo or a fallback."""
    if shutil.which("pdfinfo"):
        result = subprocess.run(
            ["pdfinfo", str(pdf_path)],
            capture_output=True, text=True, timeout=10,
        )
        for line in result.stdout.splitlines():
            if line.startswith("Pages:"):
                return int(line.split(":")[1].strip())

    # Fallback: read PDF and count /Page objects
    content = pdf_path.read_bytes()
    # Simple heuristic: count /Type /Page (not /Pages)
    import re
    pages = re.findall(rb"/Type\s*/Page[^s]", content)
    return len(pages) if pages else 1
