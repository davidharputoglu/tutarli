# Tutarlı — installation du moteur OCR (Tesseract) sous Windows
# Clic droit sur ce fichier → « Exécuter avec PowerShell ».
# Les langues de lecture (français, turc, anglais, arabe…) se téléchargent ensuite depuis l'application :
# Paramètres → Lecture OCR des scans et photos.

$ErrorActionPreference = 'Stop'
if (-not (Get-Command winget -ErrorAction SilentlyContinue)) {
    Write-Host "winget n'est pas disponible sur ce PC. Ouverture de la page de téléchargement de Tesseract…"
    Start-Process 'https://github.com/UB-Mannheim/tesseract/wiki'
    exit 1
}
Write-Host 'Installation du moteur OCR Tesseract…'
winget install -e --id UB-Mannheim.TesseractOCR --accept-package-agreements --accept-source-agreements
Write-Host ''
Write-Host "Moteur OCR installé. Relancez l'application, puis choisissez les langues dans Paramètres → Lecture OCR."
Read-Host 'Appuyez sur Entrée pour fermer'
