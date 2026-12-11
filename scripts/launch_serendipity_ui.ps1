# Serendipity V2 Graphical Launcher (Windows PowerShell WinForms)
# Starts/stops backend (8703, with --env-file ../../.env) and frontend (5173),
# monitors live health, and opens http://127.0.0.1:5173 in the default browser.

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[System.Windows.Forms.Application]::EnableVisualStyles()

$repoRoot    = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$backendDir  = Join-Path $repoRoot 'v2\backend'
$frontendDir = Join-Path $repoRoot 'v2\frontend'
$envFile     = Join-Path $repoRoot '.env'
$backendPort = 8703
$frontendPort = 5173
$frontendUrl = "http://127.0.0.1:$frontendPort"
$healthUrl   = "http://127.0.0.1:$backendPort/api/v2/health"
$logDir      = Join-Path $repoRoot '_tmp\launcher-logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$beOutLog    = Join-Path $logDir 'backend.out.log'
$beErrLog    = Join-Path $logDir 'backend.err.log'
$feOutLog    = Join-Path $logDir 'frontend.out.log'
$feErrLog    = Join-Path $logDir 'frontend.err.log'

function Resolve-HostPython {
    $preferred = 'C:\veighna_studio\python.exe'
    if (Test-Path -LiteralPath $preferred) { return $preferred }
    $cmd = Get-Command python -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

function Get-ListeningPorts {
    $ports = New-Object 'System.Collections.Generic.HashSet[int]'
    try {
        $listeners = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
        foreach ($ep in $listeners) {
            [void]$ports.Add($ep.Port)
        }
    } catch {}
    return $ports
}

function Test-PortListening([int]$Port) {
    return (Get-ListeningPorts).Contains($Port)
}

function Stop-PortListener([int]$Port) {
    try {
        $conns = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
        $pids = @($conns | Select-Object -ExpandProperty OwningProcess -Unique | Where-Object { $_ -gt 4 })
        foreach ($procId in $pids) {
            Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
        }
        return $pids.Count
    } catch {
        return 0
    }
}

function Start-BackendService {
    if (Test-PortListening $backendPort) {
        return '后端 (8703) 已在运行中。'
    }
    $py = Resolve-HostPython
    if (-not $py) {
        [System.Windows.Forms.MessageBox]::Show(
            '未找到宿主 Python（C:\veighna_studio\python.exe 或 PATH 中的 python）。',
            'Serendipity V2',
            [System.Windows.Forms.MessageBoxButtons]::OK,
            [System.Windows.Forms.MessageBoxIcon]::Error
        ) | Out-Null
        return '未找到宿主 Python，启动失败。'
    }
    $uvicornArgs = @('-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', "$backendPort")
    if (Test-Path -LiteralPath $envFile) {
        $uvicornArgs += @('--env-file', '../../.env')
    }
    Start-Process -FilePath $py `
        -ArgumentList $uvicornArgs `
        -WorkingDirectory $backendDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $beOutLog `
        -RedirectStandardError $beErrLog | Out-Null
    return '已在后台静默启动后端（8703）。'
}

function Start-FrontendService {
    if (Test-PortListening $frontendPort) {
        return '前端 (5173) 已在运行中。'
    }
    Start-Process -FilePath 'cmd.exe' `
        -ArgumentList @('/c', 'npm run dev') `
        -WorkingDirectory $frontendDir `
        -WindowStyle Hidden `
        -RedirectStandardOutput $feOutLog `
        -RedirectStandardError $feErrLog | Out-Null
    return '已在后台静默启动前端（5173）。'
}

# --- Build Form ---
$form = New-Object System.Windows.Forms.Form
$form.Text = 'Serendipity V2 启动控制台'
$form.Size = New-Object System.Drawing.Size(440, 340)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.BackColor = [System.Drawing.Color]::FromArgb(18, 22, 30)
$form.ForeColor = [System.Drawing.Color]::FromArgb(236, 240, 248)
$form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9.5)

$titleLabel = New-Object System.Windows.Forms.Label
$titleLabel.Text = 'Serendipity V2 投研终端'
$titleLabel.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 14, [System.Drawing.FontStyle]::Bold)
$titleLabel.ForeColor = [System.Drawing.Color]::FromArgb(245, 248, 255)
$titleLabel.Location = New-Object System.Drawing.Point(22, 16)
$titleLabel.AutoSize = $true
$form.Controls.Add($titleLabel)

$subLabel = New-Object System.Windows.Forms.Label
$subLabel.Text = 'D 盘统一双库 · 一键启停前后端（8703 / 5173）'
$subLabel.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
$subLabel.Location = New-Object System.Drawing.Point(24, 46)
$subLabel.AutoSize = $true
$form.Controls.Add($subLabel)

# Status card panel
$statusPanel = New-Object System.Windows.Forms.Panel
$statusPanel.Location = New-Object System.Drawing.Point(22, 76)
$statusPanel.Size = New-Object System.Drawing.Size(380, 74)
$statusPanel.BackColor = [System.Drawing.Color]::FromArgb(28, 34, 46)
$form.Controls.Add($statusPanel)

$beStatusLabel = New-Object System.Windows.Forms.Label
$beStatusLabel.Text = '后端 API (8703)：检测中...'
$beStatusLabel.Location = New-Object System.Drawing.Point(14, 14)
$beStatusLabel.Size = New-Object System.Drawing.Size(350, 22)
$statusPanel.Controls.Add($beStatusLabel)

$feStatusLabel = New-Object System.Windows.Forms.Label
$feStatusLabel.Text = '前端界面 (5173)：检测中...'
$feStatusLabel.Location = New-Object System.Drawing.Point(14, 42)
$feStatusLabel.Size = New-Object System.Drawing.Size(350, 22)
$statusPanel.Controls.Add($feStatusLabel)

function New-ActionButton([string]$Text, [int]$X, [int]$Y, [int]$W, [int]$H, [System.Drawing.Color]$Bg) {
    $btn = New-Object System.Windows.Forms.Button
    $btn.Text = $Text
    $btn.Location = New-Object System.Drawing.Point($X, $Y)
    $btn.Size = New-Object System.Drawing.Size($W, $H)
    $btn.FlatStyle = 'Flat'
    $btn.FlatAppearance.BorderSize = 0
    $btn.BackColor = $Bg
    $btn.ForeColor = [System.Drawing.Color]::White
    $btn.Cursor = [System.Windows.Forms.Cursors]::Hand
    return $btn
}

$btnStartAll = New-ActionButton '一键启动全部并打开工作台' 22 164 380 40 ([System.Drawing.Color]::FromArgb(37, 99, 235))
$btnStartAll.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10, [System.Drawing.FontStyle]::Bold)
$form.Controls.Add($btnStartAll)

$btnStartBe = New-ActionButton '仅启动后端' 22 214 120 32 ([System.Drawing.Color]::FromArgb(45, 55, 72))
$btnStartFe = New-ActionButton '仅启动前端' 152 214 120 32 ([System.Drawing.Color]::FromArgb(45, 55, 72))
$btnOpenWeb = New-ActionButton '打开工作台' 282 214 120 32 ([System.Drawing.Color]::FromArgb(16, 128, 92))
$form.Controls.Add($btnStartBe)
$form.Controls.Add($btnStartFe)
$form.Controls.Add($btnOpenWeb)

$btnStopAll = New-ActionButton '一键停止前后端服务' 22 256 260 30 ([System.Drawing.Color]::FromArgb(153, 27, 27))
$btnLogs    = New-ActionButton '查看日志' 292 256 110 30 ([System.Drawing.Color]::FromArgb(51, 65, 85))
$form.Controls.Add($btnStopAll)
$form.Controls.Add($btnLogs)

$msgLabel = New-Object System.Windows.Forms.Label
$msgLabel.Text = '就绪。'
$msgLabel.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
$msgLabel.Location = New-Object System.Drawing.Point(22, 294)
$msgLabel.Size = New-Object System.Drawing.Size(380, 22)
$form.Controls.Add($msgLabel)

function Update-StatusUI {
    $ports = Get-ListeningPorts
    $beUp = $ports.Contains($backendPort)
    $feUp = $ports.Contains($frontendPort)
    if ($beUp) {
        $beStatusLabel.Text = "后端 API ($backendPort)：● 运行中  ($healthUrl)"
        $beStatusLabel.ForeColor = [System.Drawing.Color]::FromArgb(74, 222, 128)
    } else {
        $beStatusLabel.Text = "后端 API ($backendPort)：○ 未启动"
        $beStatusLabel.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
    }
    if ($feUp) {
        $feStatusLabel.Text = "前端界面 ($frontendPort)：● 运行中  ($frontendUrl)"
        $feStatusLabel.ForeColor = [System.Drawing.Color]::FromArgb(74, 222, 128)
    } else {
        $feStatusLabel.Text = "前端界面 ($frontendPort)：○ 未启动"
        $feStatusLabel.ForeColor = [System.Drawing.Color]::FromArgb(148, 163, 184)
    }
    return @{ Backend = $beUp; Frontend = $feUp }
}

$script:pendingOpenBrowser = $false
$script:openTicksLeft = 0

$btnStartAll.Add_Click({
    try {
        [void](Start-BackendService)
        [void](Start-FrontendService)
        $msgLabel.Text = '正在后台拉起前后端，就绪后自动打开浏览器...'
        $script:pendingOpenBrowser = $true
        $script:openTicksLeft = 20
        [void](Update-StatusUI)
    } catch {
        $msgLabel.Text = "启动异常：$($_.Exception.Message)"
    }
})

$btnStartBe.Add_Click({
    try {
        $msgLabel.Text = Start-BackendService
        [void](Update-StatusUI)
    } catch {
        $msgLabel.Text = "启动后端异常：$($_.Exception.Message)"
    }
})

$btnStartFe.Add_Click({
    try {
        $msgLabel.Text = Start-FrontendService
        [void](Update-StatusUI)
    } catch {
        $msgLabel.Text = "启动前端异常：$($_.Exception.Message)"
    }
})

$btnOpenWeb.Add_Click({
    Start-Process $frontendUrl | Out-Null
    $msgLabel.Text = "已打开 $frontendUrl"
})

$btnStopAll.Add_Click({
    $msgLabel.Text = '正在停止服务...'
    [System.Windows.Forms.Application]::DoEvents()
    $c1 = Stop-PortListener $backendPort
    $c2 = Stop-PortListener $frontendPort
    $script:pendingOpenBrowser = $false
    $msgLabel.Text = "已停止服务（后端 $c1 个，前端 $c2 个）。"
    [void](Update-StatusUI)
})

$btnLogs.Add_Click({
    Start-Process explorer.exe -ArgumentList $logDir | Out-Null
    $msgLabel.Text = '已打开后台日志目录（_tmp\launcher-logs）。'
})

$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 1500
$timer.Add_Tick({
    $st = Update-StatusUI
    if ($script:pendingOpenBrowser) {
        $script:openTicksLeft--
        if ($st.Backend -and $st.Frontend) {
            $script:pendingOpenBrowser = $false
            Start-Process $frontendUrl | Out-Null
            $msgLabel.Text = "前后端已就绪，已自动打开 $frontendUrl"
        } elseif ($script:openTicksLeft -le 0) {
            $script:pendingOpenBrowser = $false
            $msgLabel.Text = '等待超时，请点击「查看日志」检查原因。'
        }
    }
})
$timer.Start()

$form.Add_Shown({ [void](Update-StatusUI) })
$form.Add_FormClosed({ $timer.Stop(); $timer.Dispose() })

[void]$form.ShowDialog()
