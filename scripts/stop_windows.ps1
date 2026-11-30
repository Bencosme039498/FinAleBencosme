# Stop and remove the FinAlly container (Windows PowerShell). Idempotent.
# The 'finally-data' volume is NOT removed, so your portfolio persists.

$Container = 'finally'

$existing = docker ps -aq -f "name=^$Container$"
if ($existing) {
    docker rm -f $Container | Out-Null
    Write-Host "FinAlly stopped. Data is kept in the 'finally-data' volume."
} else {
    Write-Host 'FinAlly is not running.'
}
