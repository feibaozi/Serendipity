# Dot-source in the PowerShell that will launch the application.
Remove-Item -LiteralPath 'Env:SERENDIPITY_PERSONAL_VAULT_ROOT' -ErrorAction SilentlyContinue
Remove-Item -LiteralPath 'Env:SERENDIPITY_PERSONAL_VAULT_SYNTHETIC' -ErrorAction SilentlyContinue
Write-Output 'Delivery environment cleared for this PowerShell process. Existing processes retain their own environment.'
