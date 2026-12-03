# Installation / mise à jour de Max Retail Reset (Windows 10/11).
# Lancée par la commande en une ligne du README. Télécharge la dernière version publiée,
# vérifie son empreinte SHA-256, crée un raccourci sur le Bureau et démarre l'assistant.

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$Repo = 'macnotif-max/max-retail-reset'
$Dir = Join-Path $env:LOCALAPPDATA 'MaxRetailReset'
$Exe = Join-Path $Dir 'MaxRetailReset.exe'
$Headers = @{ 'User-Agent' = 'MaxRetailReset-Installer' }

function Say($msg, $color = 'White') { Write-Host "  $msg" -ForegroundColor $color }

try {
    Write-Host ''
    Say 'Installation de Max Retail Reset…' 'Cyan'
    New-Item -ItemType Directory -Force -Path $Dir | Out-Null

    $rel = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases/latest" -Headers $Headers
    $exeAsset = $rel.assets | Where-Object { $_.name -eq 'MaxRetailReset.exe' }
    $shaAsset = $rel.assets | Where-Object { $_.name -eq 'MaxRetailReset.exe.sha256' }
    if (-not $exeAsset -or -not $shaAsset) { throw "La dernière version ne contient pas le programme." }
    Say "Version : $($rel.tag_name)"

    $tmp = Join-Path $env:TEMP "MaxRetailReset_$([guid]::NewGuid()).exe"
    Say 'Téléchargement…'
    Invoke-WebRequest $exeAsset.browser_download_url -OutFile $tmp -Headers $Headers -UseBasicParsing
    $expected = ((Invoke-WebRequest $shaAsset.browser_download_url -Headers $Headers -UseBasicParsing).Content `
        -split '\s+')[0].Trim().ToLower()
    $actual = (Get-FileHash $tmp -Algorithm SHA256).Hash.ToLower()
    if ($expected -ne $actual) { Remove-Item $tmp -Force; throw "Fichier corrompu (empreinte SHA-256 différente)." }
    Say 'Fichier vérifié (SHA-256).' 'Green'

    Move-Item $tmp $Exe -Force
    Unblock-File $Exe

    $desktop = [Environment]::GetFolderPath('Desktop')
    $lnk = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path $desktop 'Max Retail Reset.lnk'))
    $lnk.TargetPath = $Exe
    $lnk.WorkingDirectory = $Dir
    $lnk.Description = 'Réinitialiser une tablette Samsung de démonstration'
    $lnk.Save()
    Say 'Raccourci « Max Retail Reset » créé sur le Bureau.' 'Green'

    Say 'Démarrage de l''assistant…' 'Cyan'
    Start-Process -FilePath $Exe -WorkingDirectory $Dir
}
catch {
    Say "ERREUR : $($_.Exception.Message)" 'Red'
    Say 'Vérifiez la connexion Internet puis relancez la commande.' 'Yellow'
    exit 1
}
