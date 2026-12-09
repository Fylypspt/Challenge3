# GreenFactory security tests from a laptop on Tailscale (not on the greenfactory Wi-Fi).
# Used for the Validation file (SEC2, SEC6, SEC7, SEC12).
#
#   powershell -ExecutionPolicy Bypass -File .\pc_security_tests.ps1
#
# Run it BEFORE pi_security_tests.sh, so the Pi can show these attempts in its logs.

$Pi = "greenfactory"   # Tailscale address of the Pi (100.101.19.122)

function Show-Title($t) { Write-Host "`n################  $t  ################" -ForegroundColor Cyan }
function Run([scriptblock]$s) {
    Write-Host ("PS> " + $s.ToString().Trim()) -ForegroundColor Yellow
    & $s 2>&1 | ForEach-Object { "$_" } | Out-Host
}

Show-Title "GreenFactory tests from $env:COMPUTERNAME  $(Get-Date -Format 'dd/MM/yyyy HH:mm')"
Run { Resolve-DnsName $Pi -Type A | Select-Object -ExpandProperty IPAddress }

Show-Title "SEC6 / SEC2  Port scan from a Tailscale laptop (SR-01, SR-02)"
$ports = @(
    @{ Port = 22;   What = "SSH, admin only";            Expect = $true  },
    @{ Port = 443;  What = "Dashboard over HTTPS";       Expect = $true  },
    @{ Port = 80;   What = "Dashboard without HTTPS";    Expect = $false },
    @{ Port = 8000; What = "FastAPI without nginx";      Expect = $false },
    @{ Port = 1883; What = "MQTT without TLS";           Expect = $false },
    @{ Port = 8883; What = "MQTT TLS, Wi-Fi only";       Expect = $false }
)
"{0,-6}{1,-26}{2,-10}{3,-10}{4}" -f "Port", "What", "Expected", "Result", "" | Out-Host
foreach ($p in $ports) {
    $tcp  = New-Object Net.Sockets.TcpClient
    try { $open = $tcp.ConnectAsync($Pi, $p.Port).Wait(3000) -and $tcp.Connected } catch { $open = $false }
    $tcp.Close()
    $exp  = if ($p.Expect) { "open" } else { "closed" }
    $got  = if ($open) { "open" } else { "closed" }
    $ok   = if ($open -eq $p.Expect) { "PASS" } else { "FAIL" }
    "{0,-6}{1,-26}{2,-10}{3,-10}{4}" -f $p.Port, $p.What, $exp, $got, $ok | Out-Host
}

Show-Title "SEC7  HTTPS and certificate (SR-08)"
Run {
    $tcp = New-Object Net.Sockets.TcpClient($Pi, 443)
    $ssl = New-Object Net.Security.SslStream($tcp.GetStream(), $false)
    $ssl.AuthenticateAsClient($Pi)   # fails if Windows does not trust the certificate
    $c = [Security.Cryptography.X509Certificates.X509Certificate2]$ssl.RemoteCertificate
    "Certificate trusted by Windows: yes"
    "Subject : $($c.Subject)"
    "Issuer  : $($c.Issuer)"
    "Valid to: $($c.NotAfter)"
    "TLS     : $($ssl.SslProtocol)"
    $ssl.Dispose(); $tcp.Close()
}
Run { curl.exe -sS --ssl-revoke-best-effort -o NUL -w "https://$Pi/ -> HTTP %{http_code}`n" "https://$Pi/" }
Run { curl.exe -sS -m 5 "http://${Pi}/" }
Run { curl.exe -sS -m 5 "http://${Pi}:8000/" }

Show-Title "SEC12  SSH without a key (SR-11)"
Run { ssh -o BatchMode=yes -o ConnectTimeout=5 -o PubkeyAuthentication=no -o PreferredAuthentications=password,keyboard-interactive hugo@$Pi exit }
Run { ssh -o BatchMode=yes -o ConnectTimeout=5 root@$Pi exit }

Show-Title "Done"
