# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 David HARPUTOGLU
"""OCR multilingue des factures scannées ou photographiées (moteur Tesseract).

- Toutes les langues Tesseract (plus de 120) téléchargeables depuis l'application, indépendamment de la langue
  de l'interface ; modèles « par écriture » pour les langues sans modèle propre (turkmène, bachkir…).
- Détection automatique de l'orientation et de l'écriture (latine, arabe, cyrillique…) puis choix des langues.
- Second passage si le vocabulaire du document indique une autre langue cochée (ex. facture turque).
- Préparation des photos (rotation EXIF, gris, contraste, agrandissement) si Pillow est installé.
- Confiance de lecture par ligne : les chiffres douteux sont signalés.
Fonctionne sans bibliothèque lourde : Raspberry Pi 3 compris.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from .. import config, ocr_langs
from ..i18n import MsgError

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif", ".pnm", ".pbm", ".pgm", ".ppm"}
TESSDATA_URLS = {
    "rapide": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{code}.traineddata",
    "precis": "https://raw.githubusercontent.com/tesseract-ocr/tessdata_best/main/{code}.traineddata",
}
_BIDI = re.compile("[\u200e\u200f\u202a-\u202e\u2066-\u2069]")  # marques de sens d'écriture
_NUMERIC = re.compile(r"^[\d\s.,٫٬\-–%€$₺₽]+$|^[٠-٩۰-۹\s.,٫٬\-]+$")  # mots qui sont des nombres (prix, quantités)
_NO_WINDOW = 0x08000000 if sys.platform.startswith("win") else 0  # pas de fenêtre console sous Windows


@dataclass
class OcrResult:
    text: str
    confs: list[float | None] = field(default_factory=list)   # confiance (0-100) de chaque ligne de `text`
    langs: str = ""
    script: str | None = None
    rotated: int = 0
    mean_conf: float | None = None
    words: list[list[tuple[str, float]]] = field(default_factory=list)  # pour l'affichage (mots + confiance)


# ====================================================================== moteur et dossiers

def tesseract_exe() -> str | None:
    exe = os.environ.get("VDF_TESSERACT") or shutil.which("tesseract")
    if exe:
        return exe
    if sys.platform.startswith("win"):
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
                     os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"),
                     str(config.DATA_DIR / "ocr")):
            cand = Path(base) / "Tesseract-OCR" / "tesseract.exe"
            if base and cand.exists():
                return str(cand)
    return None


def _run(args: list[str], timeout: int = 600, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, timeout=timeout, creationflags=_NO_WINDOW, **kw)


def system_tessdata() -> Path | None:
    exe = tesseract_exe()
    if not exe:
        return None
    try:
        out = _run([exe, "--list-langs"], timeout=30).stdout.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r'"([^"]+)"', out)
    return Path(m.group(1)) if m else None


def app_tessdata() -> Path:
    return config.DATA_DIR / "ocr" / "tessdata"


def _models_in(d: Path | None) -> set[str]:
    if not d or not d.exists():
        return set()
    out = {p.stem for p in d.glob("*.traineddata")}
    out |= {"script/" + p.stem for p in (d / "script").glob("*.traineddata")} if (d / "script").exists() else set()
    return out


def installed_models() -> set[str]:
    return _models_in(app_tessdata())


_FAILED: set[str] = set()  # téléchargements déjà ratés pendant cette session (hors ligne…)


def ensure_models(models: list[str], quality: str = "rapide", download: bool = True, retry: bool = False) -> list[str]:
    """Met les modèles demandés dans le dossier OCR de l'application : copie depuis Tesseract s'ils y sont,
    sinon téléchargement. Renvoie la liste des modèles absents."""
    dest = app_tessdata()
    dest.mkdir(parents=True, exist_ok=True)
    sysd = system_tessdata()
    missing = []
    for m in dict.fromkeys(models):
        target = dest / f"{m}.traineddata"
        if target.exists() and quality == "rapide":
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        src = sysd / f"{m}.traineddata" if sysd else None
        if src and src.exists() and not target.exists():
            shutil.copyfile(src, target)
            continue
        if not download or (m in _FAILED and not retry):
            if not target.exists():
                missing.append(m)
            continue
        try:
            _download(TESSDATA_URLS[quality].format(code=m), target)
            _FAILED.discard(m)
        except Exception:  # noqa: BLE001
            _FAILED.add(m)
            if not target.exists():
                missing.append(m)
    return missing


def _download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "tutarli"})
    tmp = target.with_suffix(".part")
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    if tmp.stat().st_size < 10000:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"Fichier de langue invalide : {url}")
    tmp.replace(target)


def remove_model(code: str) -> None:
    p = app_tessdata() / f"{code}.traineddata"
    p.unlink(missing_ok=True)


def _pdf_renderer() -> str | None:
    if os.environ.get("VDF_PDFTOPPM") or shutil.which("pdftoppm"):
        return "pdftoppm"
    try:
        import pypdfium2  # noqa: F401
        return "pdfium"
    except Exception:  # noqa: BLE001
        return None


def _pillow() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def status() -> dict:
    exe = tesseract_exe()
    version = None
    if exe:
        try:
            version = _run([exe, "--version"], timeout=20).stdout.decode("utf-8", "replace").splitlines()[0]
        except Exception:  # noqa: BLE001
            pass
    sysd = system_tessdata()
    return {
        "tesseract": bool(exe), "version": version, "chemin": exe,
        "langues_installees": sorted(installed_models() | _models_in(sysd)),
        "dossier_langues": str(app_tessdata()),
        "orientation": "osd" in (installed_models() | _models_in(sysd)),
        "pdf_scannes": _pdf_renderer(), "preparation_photos": _pillow(),
        "systeme": sys.platform, "installation": install_hint(),
    }


def install_hint() -> dict:
    if sys.platform.startswith("win"):
        return {"type": "windows", "commande": "winget install -e --id UB-Mannheim.TesseractOCR",
                "auto": shutil.which("winget") is not None}
    if sys.platform == "darwin":
        return {"type": "mac", "commande": "brew install tesseract poppler", "auto": False}
    osr = ""
    try:
        osr = Path("/etc/os-release").read_text(encoding="utf-8").lower()
    except Exception:  # noqa: BLE001
        pass
    if any(k in osr for k in ("debian", "ubuntu", "raspbian", "mint")):
        cmd = "sudo apt install -y tesseract-ocr tesseract-ocr-fra tesseract-ocr-tur tesseract-ocr-osd poppler-utils"
    elif any(k in osr for k in ("fedora", "rhel", "centos", "rocky", "alma")):
        cmd = "sudo dnf install -y tesseract tesseract-langpack-fra tesseract-langpack-tur tesseract-osd poppler-utils"
    elif "arch" in osr or "manjaro" in osr:
        cmd = "sudo pacman -S --needed tesseract tesseract-data-fra tesseract-data-tur tesseract-data-osd poppler"
    elif "suse" in osr:
        cmd = "sudo zypper install -y tesseract-ocr tesseract-ocr-traineddata-french poppler-tools"
    else:
        cmd = "Installez « tesseract » et « poppler » avec le gestionnaire de paquets de votre système."
    return {"type": "linux", "commande": cmd, "auto": False}


def install_engine_windows() -> str:
    """Installe Tesseract sous Windows avec winget (lancé depuis le PC lui-même)."""
    if not sys.platform.startswith("win"):
        raise MsgError("err.winget_windows_only")
    winget = shutil.which("winget")
    if not winget:
        raise MsgError("err.winget_missing")
    p = _run([winget, "install", "-e", "--id", "UB-Mannheim.TesseractOCR", "--accept-package-agreements",
              "--accept-source-agreements", "--silent"], timeout=900)
    return (p.stdout or b"").decode("utf-8", "replace")[-1500:]


# ====================================================================== préparation des images

def _prepare(src: Path, workdir: Path) -> Path:
    """Photo de téléphone -> image propre pour l'OCR. Sans Pillow, l'image est utilisée telle quelle."""
    try:
        from PIL import Image, ImageFilter, ImageOps
    except Exception:  # noqa: BLE001
        return src
    try:
        im = Image.open(src)
        im = ImageOps.exif_transpose(im)
        im = im.convert("L")
        long_side = max(im.size)
        if long_side < 1800:
            f = 2400 / long_side
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
        elif long_side > 5000:
            f = 4000 / long_side
            im = im.resize((int(im.width * f), int(im.height * f)), Image.LANCZOS)
        im = ImageOps.autocontrast(im, cutoff=1)
        im = im.filter(ImageFilter.UnsharpMask(radius=1.5, percent=80, threshold=3))
        out = workdir / (src.stem + "-prep.png")
        im.save(out)
        return out
    except Exception:  # noqa: BLE001
        return src


def _rotate(src: Path, degrees: int, workdir: Path) -> Path:
    try:
        from PIL import Image
    except Exception:  # noqa: BLE001
        return src
    im = Image.open(src)
    out = workdir / (src.stem + f"-r{degrees}.png")
    im.rotate(-degrees, expand=True).save(out)
    return out


def _tessdata_args() -> list[str]:
    d = app_tessdata()
    return ["--tessdata-dir", str(d)] if installed_models() else []


def _osd(exe: str, img: Path) -> tuple[int, str | None, float]:
    """(rotation à appliquer, écriture, confiance d'écriture). Nécessite le modèle 'osd'."""
    if "osd" not in installed_models() and "osd" not in _models_in(system_tessdata()):
        return 0, None, 0.0
    try:
        p = _run([exe, str(img), "stdout", *_tessdata_args(), "--psm", "0", "--dpi", "300", "-l", "osd"], timeout=120)
        out = p.stdout.decode("utf-8", "replace")
    except Exception:  # noqa: BLE001
        return 0, None, 0.0
    rot = re.search(r"Rotate:\s*(\d+)", out)
    oconf = re.search(r"Orientation confidence:\s*([\d.]+)", out)
    sc = re.search(r"Script:\s*(\w+)", out)
    sconf = re.search(r"Script confidence:\s*([\d.]+)", out)
    r = int(rot.group(1)) if rot and oconf and float(oconf.group(1)) >= 1.5 else 0
    return r, (sc.group(1) if sc else None), (float(sconf.group(1)) if sconf else 0.0)


# ====================================================================== choix des langues

def _available() -> set[str]:
    return installed_models() | _models_in(system_tessdata())


def choose_langs(active: list[str], detected_script: str | None, script_conf: float) -> list[str]:
    """Langues cochées, filtrées par l'écriture détectée, 3 au maximum (au-delà l'OCR ralentit et se trompe plus)."""
    avail = _available()
    models: list[str] = []
    for code in active:
        if detected_script and script_conf >= 1.0 and ocr_langs.script(code) != _osd_to_catalog(detected_script):
            continue
        models += [m for m in ocr_langs.models_for(code) if m in avail]
    if not models and detected_script:
        sm = f"script/{_osd_to_catalog(detected_script)}"
        if sm in avail:
            models = [sm]
    if not models:
        models = [m for code in active for m in ocr_langs.models_for(code) if m in avail]
    if not models:
        models = [m for m in ("fra", "eng") if m in avail] or sorted(avail - {"osd", "equ"})[:1]
    models = list(dict.fromkeys(models))[:3]
    # écriture non latine : l'anglais aide pour les chiffres et les codes articles en caractères latins
    if all(ocr_langs.script(m) not in (None, "Latin") for m in models) and "eng" in avail:
        models = models[:2] + ["eng"]
    return models


def _osd_to_catalog(sc: str) -> str:
    return {"Katakana": "Japanese", "Hiragana": "Japanese", "Korean": "Hangul", "Hani": "Han", "Cyrillic": "Cyrillic"}.get(sc, sc)


# ====================================================================== lecture

def _tsv(exe: str, img: Path, langs: list[str], psm: int) -> OcrResult:
    p = _run([exe, str(img), "stdout", *_tessdata_args(), "-l", "+".join(langs), "--psm", str(psm), "--dpi", "300",
              "-c", "preserve_interword_spaces=1", "-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"],
             timeout=900)
    if p.returncode != 0:
        raise MsgError("err.ocr_failed", detail=p.stderr.decode("utf-8", "replace").strip()[:300])
    rows = p.stdout.decode("utf-8", "replace").splitlines()[1:]
    lines: dict[tuple, list[tuple[int, int, int, str, float]]] = {}
    order: list[tuple] = []
    for r in rows:
        c = r.split("\t")
        if len(c) < 12 or c[0] != "5":
            continue
        text = _BIDI.sub("", c[11])
        if not text.strip():
            continue
        key = (int(c[1]), int(c[2]), int(c[3]), int(c[4]))
        if key not in lines:
            lines[key] = []
            order.append(key)
        lines[key].append((int(c[6]), int(c[8]), int(c[9]), text, float(c[10])))
    out_lines, confs, words_all, all_conf = [], [], [], []
    for key in order:
        ws = lines[key]  # ordre de lecture de Tesseract (gère aussi l'arabe et l'hébreu, de droite à gauche)
        hs = sorted(w[2] for w in ws)
        h = hs[len(hs) // 2] or 10
        s, prev = "", None
        for left, width, _hh, text, _conf in ws:
            if prev is not None:
                gap = max(left - (prev[0] + prev[1]), prev[0] - (left + width))
                s += "   " if gap > 1.2 * h else " "
            s += text
            prev = (left, width)
        out_lines.append(s)
        num_conf = [w[4] for w in ws if _NUMERIC.match(w[3]) and w[4] >= 0]
        any_conf = [w[4] for w in ws if w[4] >= 0]
        confs.append(min(num_conf) if num_conf else (sum(any_conf) / len(any_conf) if any_conf else None))
        words_all.append([(w[3], w[4]) for w in ws])
        all_conf += any_conf
    mean = sum(all_conf) / len(all_conf) if all_conf else None
    return OcrResult("\n".join(out_lines), confs, "+".join(langs), None, 0, mean, words_all)


def read_image(path: Path, active: list[str] | None = None, psm: int = 6) -> OcrResult:
    exe = tesseract_exe()
    if not exe:
        raise MsgError("err.ocr_missing")
    active = active or list(ocr_langs.DEFAULT_ACTIVE)
    # modèles des langues cochées + orientation : copiés ou téléchargés si besoin (sans bloquer hors ligne)
    try:
        ensure_models(["osd"] + [m for c in active for m in ocr_langs.models_for(c)], download=True)
    except Exception:  # noqa: BLE001
        pass
    with tempfile.TemporaryDirectory(prefix="vdf-ocr-") as tmp:
        wd = Path(tmp)
        img = _prepare(path, wd)
        rot, sc, sconf = _osd(exe, img)
        if rot:
            img = _rotate(img, rot, wd)
        langs = choose_langs(active, sc, sconf)
        res = _tsv(exe, img, langs, psm)
        # second passage si le vocabulaire indique une autre langue cochée
        from .textinvoice import guess_language

        guess = guess_language(res.text)
        if guess and guess in active and guess not in langs:
            extra = [m for m in ocr_langs.models_for(guess) if m in _available()]
            if extra:
                res2 = _tsv(exe, img, list(dict.fromkeys(extra + langs))[:3], psm)
                if (res2.mean_conf or 0) >= (res.mean_conf or 0) - 1:
                    res = res2
        res.script, res.rotated = (sc if sconf >= 1.0 else None), rot
        return res


def pdf_pages(path: Path, workdir: Path, dpi: int = 300) -> list[Path]:
    r = _pdf_renderer()
    if r == "pdftoppm":
        exe = os.environ.get("VDF_PDFTOPPM") or shutil.which("pdftoppm")
        _run([exe, "-r", str(dpi), "-gray", "-png", str(path), str(workdir / "page")], timeout=900, check=True)
    elif r == "pdfium":
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(str(path))
        for i in range(len(pdf)):
            pdf[i].render(scale=dpi / 72).to_pil().convert("L").save(workdir / f"page-{i + 1:03d}.png")
        pdf.close()
    else:  # images intégrées au PDF (cas des scanners)
        from pypdf import PdfReader

        for n, page in enumerate(PdfReader(str(path)).pages, 1):
            for k, im in enumerate(page.images):
                (workdir / f"page-{n:03d}-{k}{Path(im.name).suffix or '.png'}").write_bytes(im.data)
    pages = sorted(p for p in workdir.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    if not pages:
        raise MsgError("err.pdf_images")
    return pages


def read_pdf(path: Path, active: list[str] | None = None, psm: int = 6) -> OcrResult:
    with tempfile.TemporaryDirectory(prefix="vdf-pdf-") as tmp:
        pages = pdf_pages(path, Path(tmp))
        results = [read_image(p, active, psm) for p in pages]
    confs = [c for r in results for c in r.confs]
    means = [r.mean_conf for r in results if r.mean_conf is not None]
    return OcrResult("\n".join(r.text for r in results), confs, results[0].langs, results[0].script,
                     results[0].rotated, sum(means) / len(means) if means else None,
                     [w for r in results for w in r.words])


def read_any(path: Path, active: list[str] | None = None, psm: int = 6) -> OcrResult:
    if path.suffix.lower() == ".pdf":
        return read_pdf(path, active, psm)
    return read_image(path, active, psm)


# compatibilité
def image_to_text(path: Path) -> str:
    return read_image(path).text


def pdf_to_text(path: Path) -> str:
    return read_pdf(path).text
