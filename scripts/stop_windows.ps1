# Stop and remove the FinAle Bencosme container (Windows PowerShell). Idempotent.
# The 'finally-data' volume is NOT removed, so your portfolio persists.

$Container = 'finally'

$existing = docker ps -aq -f "name=^$Container$"
if ($existing) {
    docker rm -f $Container | Out-Null
    Write-Host "FinAle Bencosme stopped. Data is kept in the 'finally-data' volume."
} else {
    Write-Host 'FinAle Bencosme is not running.'
}
