<#
Installe GoldenBrain Zéro pour la session Windows en cours : le service démarre à l'ouverture de session,
et la commande `gb` est trouvée par le terminal et par les agents. Aucun droit d'administrateur.

  powershell -ExecutionPolicy Bypass -File installation\windows.ps1 [-Python C:\chemin\python.exe]
  powershell -ExecutionPolicy Bypass -File installation\windows.ps1 -Desinstaller
#>
param([string]$Python = '', [switch]$Desinstaller)
$ErrorActionPreference = 'Stop'

$tache = 'GoldenBrainZero'          # le même nom que TACHE_WINDOWS dans gb/plateforme.py
$depot = Split-Path -Parent $PSScriptRoot
$commandes = Join-Path $depot 'bin\windows'

# Lu et réécrit sans développer %USERPROFILE% et consorts : ils seraient figés dans le PATH de l'utilisateur.
$cle = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true)
$brut = [string]$cle.GetValue('Path', '', 'DoNotExpandEnvironmentNames')
$chemins = @($brut -split ';' | Where-Object { $_ -and $_ -ne $commandes })

if ($Desinstaller) {
    if (Get-ScheduledTask -TaskName $tache -ErrorAction SilentlyContinue) {
        Stop-ScheduledTask -TaskName $tache
        Unregister-ScheduledTask -TaskName $tache -Confirm:$false
    }
    $cle.SetValue('Path', ($chemins -join ';'), 'ExpandString')
    [Environment]::SetEnvironmentVariable('GB_PYTHON', $null, 'User')
    Write-Host 'Service et commande retirés. Votre configuration et vos notes sont intactes.'
    exit 0
}

if (-not $Python) {
    if (Get-Command py -ErrorAction SilentlyContinue) { $Python = & py -3 -c 'import sys; print(sys.executable)' }
    elseif (Get-Command python -ErrorAction SilentlyContinue) { $Python = & python -c 'import sys; print(sys.executable)' }
}
if (-not $Python -or -not (Test-Path $Python)) { throw 'Python est introuvable : installez-le depuis python.org, ou donnez -Python <chemin>.' }
& $Python -c 'import sys; sys.exit(sys.version_info < (3, 11))'
if ($LASTEXITCODE) { throw "Python 3.11 ou plus récent est requis ($Python)." }
$muet = Join-Path (Split-Path -Parent $Python) 'pythonw.exe'      # sans fenêtre de console
if (-not (Test-Path $muet)) { throw "pythonw.exe est absent à côté de $Python." }

$cle.SetValue('Path', (($chemins + $commandes) -join ';'), 'ExpandString')
[Environment]::SetEnvironmentVariable('GB_PYTHON', $Python, 'User')     # annonce aussi le nouveau PATH aux programmes

$moi = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $muet -Argument "`"$depot\bin\gb`" servir" -WorkingDirectory $depot
$ouverture = New-ScheduledTaskTrigger -AtLogOn -User $moi
$compte = New-ScheduledTaskPrincipal -UserId $moi -LogonType Interactive -RunLevel Limited
# Par défaut, Windows arrête une tâche au bout de trois jours, ou dès que le portable passe sur batterie.
$reglages = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) -Priority 5
Register-ScheduledTask -TaskName $tache -Action $action -Trigger $ouverture -Principal $compte -Settings $reglages `
    -Description 'GoldenBrain Zéro : second cerveau et agents' -Force | Out-Null

$configuration = if ($env:GB_CONFIG) { $env:GB_CONFIG } else { Join-Path $HOME '.config\goldenbrain-zero\config.toml' }
if (Test-Path $configuration) {
    Start-ScheduledTask -TaskName $tache
    Write-Host 'Service installé et démarré : http://127.0.0.1:8400 (ou le port de votre configuration)'
} else {
    Write-Host 'Service installé. Ouvrez un nouveau terminal, puis : gb init <dossier de notes>, puis : gb redemarrer'
}
