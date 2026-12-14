param([string]$RdkIp = '192.168.127.10')
$ErrorActionPreference = 'Stop'
# Read-only direct Ethernet example. It never changes robot or PC settings.
# The inventory endpoint is separate from the camera and Agent registration.
$ip = $null
if (-not [System.Net.IPAddress]::TryParse($RdkIp, [ref]$ip) -or $ip.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    throw 'Invalid RDK IPv4 address.'
}
$inventory = Invoke-RestMethod -Uri ('http://' + $RdkIp + ':18991/status') -Method Get -TimeoutSec 4
if ([string]$inventory.protocol -ne 'RBIDEPRO_LAB_ETH_INVENTORY_V1') { throw 'Unexpected inventory protocol.' }
Write-Host ('ROBOT_ID=' + [string]$inventory.robot_id)
Write-Host ('HOSTNAME=' + [string]$inventory.hostname)
Write-Host ('RDK_WIFI_IP=' + [string]$inventory.wlan0_ipv4)
Write-Host ('CAMERA_HEALTH_URL=http://' + [string]$inventory.wlan0_ipv4 + ':8000/health')
Write-Host 'READ_ONLY_INVENTORY=PASS'
