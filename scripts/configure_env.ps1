param(
    [string]$PythonCommand = ""
)

$ErrorActionPreference = "Stop"

$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$EnvPath = Join-Path $Root ".env"
$PinterestCheckScript = Join-Path $Root "scripts\check_pinterest_auth.py"
$PinterestLoginHelperScript = Join-Path $Root "scripts\pinterest_login_helper.py"

function ConvertFrom-SecurePrompt {
    param([string]$Prompt)

    $secure = Read-Host $Prompt -AsSecureString
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secure)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    finally {
        if ($bstr -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
        }
    }
}

function Get-PythonExecutable {
    if ($PythonCommand -and $PythonCommand.Trim()) {
        return $PythonCommand.Trim()
    }
    return "python"
}

function Read-ExistingEnv {
    param([string]$Path)

    $values = @{}
    if (-not (Test-Path $Path)) {
        return $values
    }

    foreach ($raw in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith("#") -or -not $line.Contains("=")) {
            continue
        }
        $parts = $line.Split("=", 2)
        $key = $parts[0].Trim()
        $value = $parts[1].Trim().Trim('"').Trim("'")
        if ($key) {
            $values[$key] = $value
        }
    }
    return $values
}

function Get-BrowserLabel {
    param([string]$Browser)

    $normalized = ""
    if ($Browser) {
        $normalized = $Browser.ToLowerInvariant()
    }
    switch ($normalized) {
        "edge" { return "Microsoft Edge" }
        "chrome" { return "Google Chrome" }
        "firefox" { return "Mozilla Firefox" }
        "brave" { return "Brave" }
        "chromium" { return "Chromium" }
        "env" { return "Environment Variable" }
        default {
            if ($Browser) {
                return $Browser
            }
            return "Unknown"
        }
    }
}

function Invoke-PinterestDetection {
    param([string]$PythonExe)

    if (-not (Test-Path -LiteralPath $PinterestCheckScript)) {
        return @{
            authenticated = $false
            source = $null
            attempts = @(
                @{
                    browser = "checker"
                    label = "Checker Script"
                    ok = $false
                    error = "missing_check_script"
                }
            )
            exit_code = 1
            error = "missing_check_script"
        }
    }

    try {
        $raw = & $PythonExe $PinterestCheckScript --json 2>&1
        $exitCode = $LASTEXITCODE
    }
    catch {
        return @{
            authenticated = $false
            source = $null
            attempts = @(
                @{
                    browser = "checker"
                    label = "Checker Script"
                    ok = $false
                    error = "invoke_failed: $($_.Exception.GetType().Name)"
                }
            )
            exit_code = 1
            error = "invoke_failed"
        }
    }

    $rawText = ($raw | Out-String).Trim()
    if (-not $rawText) {
        return @{
            authenticated = $false
            source = $null
            attempts = @(
                @{
                    browser = "checker"
                    label = "Checker Script"
                    ok = $false
                    error = "empty_output"
                }
            )
            exit_code = $exitCode
            error = "empty_output"
        }
    }

    try {
        $obj = $rawText | ConvertFrom-Json -ErrorAction Stop
    }
    catch {
        return @{
            authenticated = $false
            source = $null
            attempts = @(
                @{
                    browser = "checker"
                    label = "Checker Script"
                    ok = $false
                    error = "invalid_json"
                }
            )
            exit_code = $exitCode
            error = "invalid_json"
        }
    }

    $attempts = @()
    foreach ($item in @($obj.attempts)) {
        $browser = [string]$item.browser
        if (-not $browser) {
            $browser = "unknown"
        }
        $label = [string]$item.label
        if (-not $label) {
            $label = Get-BrowserLabel $browser
        }
        $attempts += @{
            browser = $browser
            label = $label
            ok = [bool]$item.ok
            error = [string]$item.error
        }
    }

    return @{
        authenticated = [bool]$obj.authenticated
        source = [string]$obj.source
        attempts = $attempts
        exit_code = $exitCode
        error = ""
    }
}

function Invoke-PinterestLoginHelper {
    param([string]$PythonExe)

    if (-not (Test-Path -LiteralPath $PinterestLoginHelperScript)) {
        return @{
            authenticated = $false
            source = "login_helper"
            browser = $null
            session = ""
            message = "missing_login_helper_script"
            exit_code = 1
        }
    }

    try {
        $raw = & $PythonExe $PinterestLoginHelperScript --save-local
        $exitCode = $LASTEXITCODE
    }
    catch {
        return @{
            authenticated = $false
            source = "login_helper"
            browser = $null
            session = ""
            message = "invoke_failed: $($_.Exception.GetType().Name)"
            exit_code = 1
        }
    }

    $rawText = ($raw | Out-String).Trim()
    if (-not $rawText) {
        return @{
            authenticated = $false
            source = "login_helper"
            browser = $null
            session = ""
            message = "empty_output"
            exit_code = $exitCode
        }
    }

    try {
        $obj = $rawText | ConvertFrom-Json -ErrorAction Stop
    }
    catch {
        return @{
            authenticated = $false
            source = "login_helper"
            browser = $null
            session = ""
            message = "invalid_json"
            exit_code = $exitCode
        }
    }

    return @{
        authenticated = [bool]$obj.authenticated
        source = [string]$obj.source
        browser = [string]$obj.browser
        session = [string](Read-ExistingEnv $EnvPath)["PINTEREST_SESS"]
        message = [string]$obj.message
        exit_code = $exitCode
    }
}

function Get-PinterestSessionForSave {
    param([string]$PythonExe)

    try {
        $raw = & $PythonExe $PinterestCheckScript --json --save-local
        $rawText = ($raw | Out-String).Trim()
        if (-not $rawText) {
            return @{ authenticated = $false; source = $null; session = "" }
        }
        $obj = $rawText | ConvertFrom-Json -ErrorAction Stop
        return @{
            authenticated = [bool]$obj.authenticated
            source = [string]$obj.source
            session = [string](Read-ExistingEnv $EnvPath)["PINTEREST_SESS"]
        }
    }
    catch {
        return @{ authenticated = $false; source = $null; session = "" }
    }
}

function Format-PinterestAttempt {
    param([hashtable]$Attempt)

    $label = $Attempt["label"]
    if (-not $label) {
        $label = Get-BrowserLabel $Attempt["browser"]
    }
    if ($Attempt["ok"]) {
        return "  ${label}: 已登录"
    }

    $err = [string]$Attempt["error"]
    if (-not $err -or $err -eq "cookie_not_found") {
        return "  ${label}: 未找到 Cookie"
    }
    if ($err -eq "unsupported") {
        return "  ${label}: 未安装或未找到 Cookie"
    }
    if ($err -match "RequiresAdminError") {
        return "  ${label}: 读取失败：RequiresAdminError"
    }
    if ($err -eq "missing_check_script") {
        return "  ${label}: 检测脚本缺失"
    }
    return "  ${label}: 读取失败：$err"
}

function Show-PinterestDetection {
    param([hashtable]$Detection)

    Write-Host ""
    Write-Host "Pinterest 登录态检测："
    foreach ($attempt in @($Detection["attempts"])) {
        Write-Host (Format-PinterestAttempt $attempt)
    }
    Write-Host ""
}

function Get-AiProviderLabel {
    param([string]$Provider)

    $normalized = ""
    if ($Provider) {
        $normalized = $Provider.Trim().ToLowerInvariant()
    }
    switch ($normalized) {
        "deepseek" { return "DeepSeek" }
        "claude" { return "Claude" }
        "openai" { return "GPT / OpenAI" }
        "gpt" { return "GPT / OpenAI" }
        default { return "DeepSeek" }
    }
}

function Get-AiDefaultModel {
    param([string]$Provider)

    $normalized = ""
    if ($Provider) {
        $normalized = $Provider.Trim().ToLowerInvariant()
    }
    switch ($normalized) {
        "claude" { return "claude-3-5-haiku-latest" }
        "openai" { return "gpt-4.1-mini" }
        "gpt" { return "gpt-4.1-mini" }
        default { return "deepseek-chat" }
    }
}

function Get-ExistingOrDefault {
    param(
        [hashtable]$Existing,
        [string]$Name,
        [string]$Default
    )

    $value = [string]$Existing[$Name]
    if ($value -and $value.Trim()) {
        return $value.Trim()
    }
    return $Default
}

function Read-AiConfig {
    param(
        [hashtable]$Existing,
        [string]$ExistingSkip
    )

    $existingProvider = [string]$Existing["AI_PROVIDER"]
    if (-not $existingProvider) {
        $existingProvider = "deepseek"
    }
    $existingProvider = $existingProvider.Trim().ToLowerInvariant()
    if ($existingProvider -eq "gpt") {
        $existingProvider = "openai"
    }
    if ($existingProvider -notin @("deepseek", "claude", "openai")) {
        $existingProvider = "deepseek"
    }
    if (-not $ExistingSkip) {
        $ExistingSkip = ""
    }

    $skipConfigured = $ExistingSkip.Trim().ToLowerInvariant() -in @("1", "true", "yes", "on")
    Write-Host "AI 关键词扩展："
    Write-Host "  支持 DeepSeek / Claude / GPT，使用者直接输入 API 密钥即可。"
    Write-Host "  没有 DeepSeek API 也可以继续使用本地关键词扩展；Claude / GPT 同样可选。"
    Write-Host "  没有 API 也可以继续使用本地关键词扩展：直接按 Enter。（推荐）"
    Write-Host "  只想完全使用原始输入：输入 R。"
    if ($skipConfigured) {
        Write-Host "  当前状态：只用原始输入。"
        Write-Host "  提示：当前是“只用原始输入”模式，这会导致搜索结果很少。" -ForegroundColor Yellow
        Write-Host "  建议改为“本地关键词扩展”。直接按 Enter 即可切换。"
    }
    else {
        $label = Get-AiProviderLabel $existingProvider
        $keyName = switch ($existingProvider) {
            "claude" { "CLAUDE_API_KEY" }
            "openai" { "OPENAI_API_KEY" }
            default { "DEEPSEEK_API_KEY" }
        }
        if ($Existing[$keyName]) {
            Write-Host "  当前状态：已配置 $label API Key。"
        }
        else {
            Write-Host "  当前状态：AI 未配置，将默认使用本地关键词扩展。"
        }
        Write-Host "  启动后网页端也会提示 AI 未配置 / 当前使用本地关键词扩展，可点击直接配置。"
    }
    Write-Host "  AI_PROVIDER 可选：deepseek / claude / openai。"

    $choice = Read-Host "AI 配置 [Enter=本地扩展 / D=DeepSeek / C=Claude / G=GPT / R=只用原始输入]"
    $choice = $choice.Trim().ToUpperInvariant()

    if ($choice -eq "R") {
        return @{
            Skip = "1"
            Provider = $existingProvider
            DeepSeekKey = ""
            DeepSeekModel = "deepseek-chat"
            ClaudeKey = ""
            ClaudeModel = "claude-3-5-haiku-latest"
            OpenAiKey = ""
            OpenAiModel = "gpt-4.1-mini"
        }
    }

    $provider = ""
    if ($choice -eq "D") { $provider = "deepseek" }
    elseif ($choice -eq "C") { $provider = "claude" }
    elseif ($choice -eq "G" -or $choice -eq "O") { $provider = "openai" }

    if ($provider) {
        $label = Get-AiProviderLabel $provider
        $keyName = switch ($provider) {
            "claude" { "CLAUDE_API_KEY" }
            "openai" { "OPENAI_API_KEY" }
            default { "DEEPSEEK_API_KEY" }
        }
        $modelName = switch ($provider) {
            "claude" { "CLAUDE_MODEL" }
            "openai" { "OPENAI_MODEL" }
            default { "DEEPSEEK_MODEL" }
        }
        $key = [string]$Existing[$keyName]
        $model = [string]$Existing[$modelName]
        if (-not $model) {
            $model = Get-AiDefaultModel $provider
        }
        if ($key) {
            Write-Host "已存在 $keyName。"
            $keep = Read-Host "直接按 Enter 保留；输入 R 重新填写；输入 C 清空并改用本地扩展"
            $keep = $keep.Trim().ToUpperInvariant()
            if ($keep -eq "R") {
                $key = ""
            }
            elseif ($keep -eq "C") {
                $key = ""
            }
        }
        if (-not $key.Trim()) {
            $value = ConvertFrom-SecurePrompt "请输入 $label API Key（留空则不使用 API，仍会使用本地扩展）"
            if ($value.Trim()) {
                $key = $value.Trim()
            }
        }

        if ($key.Trim()) {
            Write-Host "  模型将使用默认值：$model"
        }

        return @{
            Skip = "0"
            Provider = $provider
            DeepSeekKey = $(if ($provider -eq "deepseek") { $key.Trim() } else { [string]$Existing["DEEPSEEK_API_KEY"] })
            DeepSeekModel = $(if ($provider -eq "deepseek") { $model.Trim() } else { Get-ExistingOrDefault $Existing "DEEPSEEK_MODEL" "deepseek-chat" })
            ClaudeKey = $(if ($provider -eq "claude") { $key.Trim() } else { [string]$Existing["CLAUDE_API_KEY"] })
            ClaudeModel = $(if ($provider -eq "claude") { $model.Trim() } else { Get-ExistingOrDefault $Existing "CLAUDE_MODEL" "claude-3-5-haiku-latest" })
            OpenAiKey = $(if ($provider -eq "openai") { $key.Trim() } else { [string]$Existing["OPENAI_API_KEY"] })
            OpenAiModel = $(if ($provider -eq "openai") { $model.Trim() } else { Get-ExistingOrDefault $Existing "OPENAI_MODEL" "gpt-4.1-mini" })
        }
    }

    return @{
        Skip = "0"
        Provider = $existingProvider
        DeepSeekKey = [string]$Existing["DEEPSEEK_API_KEY"]
        DeepSeekModel = Get-ExistingOrDefault $Existing "DEEPSEEK_MODEL" "deepseek-chat"
        ClaudeKey = [string]$Existing["CLAUDE_API_KEY"]
        ClaudeModel = Get-ExistingOrDefault $Existing "CLAUDE_MODEL" "claude-3-5-haiku-latest"
        OpenAiKey = [string]$Existing["OPENAI_API_KEY"]
        OpenAiModel = Get-ExistingOrDefault $Existing "OPENAI_MODEL" "gpt-4.1-mini"
    }
}

function Read-PinterestSessionConfig {
    param(
        [string]$ExistingValue,
        [string]$PythonExe
    )

    Write-Host ""
    Write-Host "Pinterest 登录态："
    Write-Host "  支持自动检测：Edge / Chrome / Firefox / Brave / Chromium。"
    Write-Host "  推荐输入 L，在专用窗口内登录并完成人工验证。"
    Write-Host "  选择自动检测时才读取系统浏览器中的 Pinterest 登录信息。"

    $openLogin = (Read-Host "输入 L 直接打开专用登录窗口，按 Enter 继续配置或检测").Trim().ToUpperInvariant() -eq "L"
    if (-not $openLogin -and $ExistingValue -and $ExistingValue.Trim()) {
        Write-Host "  当前状态：已手动配置 Pinterest Cookie。"
        $existingChoice = Read-Host "Pinterest 配置 [Enter=保留 / A=重新自动检测 / L=专用登录窗口 / M=重新粘贴 / C=清空]"
        $existingChoice = $existingChoice.Trim().ToUpperInvariant()
        switch ($existingChoice) {
            "" { return $ExistingValue.Trim() }
            "M" { return (ConvertFrom-SecurePrompt "粘贴 _pinterest_sess（输入时会隐藏）").Trim() }
            "C" { return "" }
            "A" { }
            "L" { $openLogin = $true }
            default { return $ExistingValue.Trim() }
        }
    }

    while ($true) {
        if (-not $openLogin) {
            $det = Invoke-PinterestDetection $PythonExe
            Show-PinterestDetection $det

            if ($det["authenticated"]) {
                $source = [string]$det["source"]
                if (-not $source) {
                    $source = "unknown"
                }
                $sourceLabel = Get-BrowserLabel $source
                Write-Host "结果：已读取 Pinterest Cookie（稍后仍会联网验证）" -ForegroundColor Green
                Write-Host "来源：$sourceLabel"
                $save = Read-Host "是否保存到本机 .env，避免下次重复读取？[Y/n]"
                $save = $save.Trim().ToUpperInvariant()
                if ($save -eq "N" -or $save -eq "NO") {
                    return ""
                }

                $fresh = Get-PinterestSessionForSave $PythonExe
                if ($fresh["authenticated"] -and $fresh["session"]) {
                    return $fresh["session"].Trim()
                }

                Write-Host "自动检测成功，但读取 Cookie 值失败。你可以手动粘贴或重试检测。" -ForegroundColor Yellow
                $fallback = Read-Host "输入 M 手动粘贴；输入 S 跳过；直接 Enter 重试检测"
                $fallback = $fallback.Trim().ToUpperInvariant()
                if ($fallback -eq "M") {
                    return (ConvertFrom-SecurePrompt "粘贴 _pinterest_sess（输入时会隐藏）").Trim()
                }
                if ($fallback -eq "S") {
                    return ""
                }
                continue
            }

            Write-Host "结果：未获取 Pinterest 登录态" -ForegroundColor Yellow
            Write-Host "Enter = 打开 Pinterest 专用登录窗口"
            Write-Host "M     = 手动粘贴 _pinterest_sess"
            Write-Host "S     = 跳过，以后重新运行配置向导"
            $choice = Read-Host "请选择 [Enter/M/S]"
            $choice = $choice.Trim().ToUpperInvariant()
            if ($choice -eq "M") {
                return (ConvertFrom-SecurePrompt "粘贴 _pinterest_sess（输入时会隐藏）").Trim()
            }
            if ($choice -eq "S") {
                return ""
            }
        }
        $openLogin = $false
        Write-Host "正在打开 Pinterest 专用登录窗口，请在窗口内完成登录..." -ForegroundColor Cyan
        $helper = Invoke-PinterestLoginHelper $PythonExe
        if ($helper["authenticated"] -and $helper["session"]) {
            $b = [string]$helper["browser"]
            if (-not $b) { $b = "unknown" }
            $label = Get-BrowserLabel $b
            Write-Host "专用登录窗口已获取并验证 Pinterest 登录态，来源：$label" -ForegroundColor Green
            return $helper["session"].Trim()
        }

        $msg = [string]$helper["message"]
        if (-not $msg) { $msg = "unknown_error" }
        Write-Host "专用登录窗口未获取到登录态：$msg" -ForegroundColor Yellow
        Write-Host "你可以选择手动粘贴，或按 Enter 重试检测。"
    }
}

Write-Host ""
Write-Host "Reference Board Finder - 首次配置"
Write-Host "================================================"
if ($PythonCommand) {
    Write-Host "检测到 Python 命令：$PythonCommand"
}
Write-Host "输入 API Key 或 Cookie 时会隐藏内容，并且只保存到本机 .env。"
Write-Host ""

$existing = Read-ExistingEnv $EnvPath
$pythonExe = Get-PythonExecutable

$ai = Read-AiConfig $existing $existing["DEEPSEEK_SKIP"]

$pinterestSess = Read-PinterestSessionConfig $existing["PINTEREST_SESS"] $pythonExe

$lines = @(
    "# Reference Board Finder 本机配置",
    "# 本文件只保存在你的电脑上，不要发给别人，也不要放进发布 ZIP。",
    "",
    "# AI Provider：deepseek / claude / openai。网页端也可以点击 AI 状态直接配置。",
    "AI_PROVIDER=$($ai.Provider)",
    "",
    "# 是否跳过所有关键词扩展：0=启用扩展；1=完全跳过，只用原始输入搜索。",
    "# 推荐保持 0。没有 AI API 时，工具会自动使用本地关键词扩展。",
    "DEEPSEEK_SKIP=$($ai.Skip)",
    "",
    "# DeepSeek API Key：可选。有 Key 时用 DeepSeek 扩展；没有 Key 时自动使用本地扩展。",
    "DEEPSEEK_API_KEY=$($ai.DeepSeekKey)",
    "",
    "# DeepSeek 模型名称：通常保持 deepseek-chat 即可。",
    "DEEPSEEK_MODEL=$($ai.DeepSeekModel)",
    "",
    "# Claude API Key：可选。网页端选择 Claude 后只需输入 Key。",
    "CLAUDE_API_KEY=$($ai.ClaudeKey)",
    "",
    "# Claude 模型名称：通常保持默认即可。",
    "CLAUDE_MODEL=$($ai.ClaudeModel)",
    "",
    "# GPT / OpenAI API Key：可选。网页端选择 GPT 后只需输入 Key。",
    "OPENAI_API_KEY=$($ai.OpenAiKey)",
    "",
    "# GPT / OpenAI 模型名称：通常保持默认即可。",
    "OPENAI_MODEL=$($ai.OpenAiModel)",
    "",
    "# Pinterest 登录 Cookie：可选。配置阶段会自动检测 Edge/Chrome/Firefox/Brave/Chromium。",
    "# 自动检测失败时推荐使用 Pinterest 专用登录窗口；仍失败再手动粘贴。",
    "PINTEREST_SESS=$pinterestSess"
)

# Keep advanced local settings when the user repeats interactive setup.
foreach ($name in @("RBF_OUTPUT_ROOT","ENABLE_LOCAL_SOURCE","PINTEREST_ENABLED","ENABLE_DUCKDUCKGO_SOURCE","ENABLE_PEXELS_SOURCE","ENABLE_PIXABAY_SOURCE","PIXABAY_API_KEY","PEXELS_API_KEY")) {
    if ($existing.ContainsKey($name)) { $lines += "$name=$($existing[$name])" }
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($EnvPath, $lines, $utf8NoBom)

Write-Host ""
Write-Host "配置已保存到 .env"
Write-Host "正在进行 Pinterest 联网验证（可跳过）："
$pinterestValidated = $false
try {
    $validateRaw = & $pythonExe $PinterestCheckScript --validate --json 2>$null
    $validateText = ($validateRaw | Out-String).Trim()
    if ($validateText) {
        try {
            $validate = $validateText | ConvertFrom-Json -ErrorAction Stop
            $vStatus = [string]$validate.status
            $vMessage = [string]$validate.message
            if ($validate.authenticated -and $vStatus -eq "auth_ok") {
                Write-Host "  Pinterest 验证成功：$vStatus" -ForegroundColor Green
                $pinterestValidated = $true
            }
            else {
                if (-not $vStatus) { $vStatus = "unknown" }
                if (-not $vMessage) { $vMessage = "验证未通过，可稍后在启动后再检查 /api/pinterest/status" }
                Write-Host "  Cookie 已保存，但 Pinterest 联网验证未通过：$vStatus" -ForegroundColor Yellow
                Write-Host "  说明：$vMessage"
                Write-Host "  这不是最终配置成功。请点击网页右上角 Pinterest 状态重新配置，或重新运行 1_首次配置.bat。"
            }
        }
        catch {
            Write-Host "  Pinterest 验证输出无法解析，稍后可运行 scripts/check_pinterest_auth.py --validate --json" -ForegroundColor Yellow
        }
    }
    else {
        Write-Host "  Pinterest 验证未返回内容，稍后可在启动后查看 /api/pinterest/status" -ForegroundColor Yellow
    }
}
catch {
    Write-Host "  Pinterest 验证失败：$($_.Exception.GetType().Name)" -ForegroundColor Yellow
}
Write-Host "下一步："
if ($pinterestValidated) {
    Write-Host "  1. Pinterest 已验证，可启动工具使用。"
}
else {
    Write-Host "  1. Pinterest 未完成有效验证，工具仍会启动，但会自动降级到其他图源。"
    Write-Host "  2. 进入网页后可点击右上角 Pinterest 状态重新打开配置。"
}
Write-Host "  3. 双击 2_启动工具.bat，或运行 start.bat。"
Write-Host ""
