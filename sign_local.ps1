# TrayTune version 1.1
<#
  Signs a file with a certificate that only YOUR Windows account trusts, so the app carries a named
  publisher and Windows does not treat it as an unknown program on this PC.
  Called by build.bat.  Safe to run again and again.

  It does NOT help on other people's PCs - for that you would need a paid code-signing certificate.
  uninstall.bat removes the certificate again.
#>
param(
    [Parameter(Mandatory = $true)][string]$Target,
    [string]$Subject = "CN=Tray Tune"
)
$ErrorActionPreference = "Stop"
$friendly = "Tray Tune local signing"

if (-not (Test-Path -LiteralPath $Target)) {
    Write-Host "File not found: $Target"
    exit 1
}

# 1. a code-signing certificate in your own user store (made once; its private key cannot be exported)
$cert = Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert |
    Where-Object { $_.Subject -eq $Subject -and $_.FriendlyName -eq $friendly -and $_.NotAfter -gt (Get-Date).AddDays(30) } |
    Sort-Object NotAfter -Descending |
    Select-Object -First 1
if (-not $cert) {
    Write-Host "Creating your local signing certificate ($Subject) ..."
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Subject -FriendlyName $friendly `
        -CertStoreLocation Cert:\CurrentUser\My -KeyExportPolicy NonExportable `
        -HashAlgorithm SHA256 -KeyLength 3072 -NotAfter (Get-Date).AddYears(5)
}

# 2. trust it for this Windows account only
$cer = Join-Path $env:TEMP "traytune-signing.cer"
Export-Certificate -Cert $cert -FilePath $cer -Force | Out-Null
foreach ($store in "TrustedPublisher", "Root") {
    $have = Get-ChildItem "Cert:\CurrentUser\$store" | Where-Object { $_.Thumbprint -eq $cert.Thumbprint }
    if (-not $have) {
        Write-Host "Trusting it in your account ($store). If Windows asks, click Yes."
        Import-Certificate -FilePath $cer -CertStoreLocation "Cert:\CurrentUser\$store" | Out-Null
    }
}
Remove-Item -LiteralPath $cer -ErrorAction SilentlyContinue

# 3. sign, with a timestamp if the internet allows it (so the signature outlives the certificate)
$sig = $null
try {
    $sig = Set-AuthenticodeSignature -FilePath $Target -Certificate $cert -HashAlgorithm SHA256 `
        -TimestampServer "http://timestamp.digicert.com"
} catch {
    Write-Host "Timestamp server not reachable - signing without a timestamp."
}
if (-not $sig -or $sig.Status -ne "Valid") {
    $sig = Set-AuthenticodeSignature -FilePath $Target -Certificate $cert -HashAlgorithm SHA256
}
Write-Host ("Signature: " + $sig.Status)
if ($sig.Status -ne "Valid") { exit 2 }
exit 0
