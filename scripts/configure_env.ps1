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

    try {
        $raw = & $PythonExe $PinterestCheckScript --json --detect-validate --save-local
        $obj = ($raw | Out-String).Trim() | ConvertFrom-Json -ErrorAction Stop
        if (-not $obj.status) { throw "missing_status" }
    }
    catch {
        return @{
            authenticated = $false
            attempts = @()
            status = "checker_error"
            message = "登录检测脚本未能返回有效结果，请检查 Python 环境或重新运行配置。"
        }
    }
    return @{
        authenticated = [bool]$obj.authenticated
        source = [string]$obj.source
        attempts = @($obj.attempts)
        status = [string]$obj.status
        message = [string]$obj.message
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

function Format-PinterestAttempt {
    param($Attempt)

    $label = $Attempt.label
    if (-not $label) {
        $label = Get-BrowserLabel $Attempt.browser
    }
    if ($Attempt.ok) {
        return "  ${label}: 已读取登录信息"
    }

    $err = [string]$Attempt.error
    if (-not $err -or $err -eq "cookie_not_found") {
        return "  ${label}: 未找到 Cookie"
    }
    if ($err -in @("unsupported", "missing_profile")) {
        return "  ${label}: 未找到浏览器资料"
    }
    if ($err -eq "in_use") {
        return "  ${label}: 浏览器正在占用文件。可完全退出该浏览器后按 Enter 重试。"
    }
    if ($err -in @("unreadable", "RequiresAdminError")) {
        return "  ${label}: 文件被占用或无权读取。可退出该浏览器后重试，无需提权。"
    }
    if ($err -eq "encryption" -and $Attempt.browser -eq "chrome") {
        return "  ${label}: 登录信息受加密保护，可能是 Windows Chrome 的应用绑定加密（App-Bound Encryption）。请用专用窗口登录。"
    }
    if ($err -eq "encryption") { return "  ${label}: 登录信息受加密保护。" }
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
    Write-Host "  按 Enter 先检测日常使用的 Chrome 或默认浏览器，再尝试其他支持的浏览器。"
    Write-Host "  仅在 Pinterest 联网验证成功后，才把检测到的登录信息保存到本机 .env。"
    if ($ExistingValue) {
        Write-Host "  已有本机配置。输入 S 保留，输入 C 清空。"
    }
    $prompt = "按 Enter 自动检测并保存 / L 打开专用登录窗口 / S 跳过 / M 手动粘贴"
    $allowLogin = $true
    while ($true) {
        $choice = (Read-Host $prompt).Trim().ToUpperInvariant()
        if ($choice -eq "S") { return @{ value = $ExistingValue } }
        if ($choice -eq "C" -and $ExistingValue) { return @{ value = "" } }
        if ($choice -eq "M") {
            return @{ value = (ConvertFrom-SecurePrompt "粘贴 _pinterest_sess（输入时会隐藏）").Trim() }
        }
        if ($choice -eq "L" -and $allowLogin) {
            Write-Host "请在专用窗口内完成登录和验证，成功后保存到本机。" -ForegroundColor Cyan
            $helper = Invoke-PinterestLoginHelper $PythonExe
            if ($helper.authenticated -and $helper.session) {
                $label = Get-BrowserLabel $helper.browser
                Write-Host "专用登录窗口已获取并验证 Pinterest 登录态，来源：$label" -ForegroundColor Green
                return @{ value = $helper.session.Trim(); verified = $true }
            }
            Write-Host "专用登录窗口未获取到登录态：$($helper.message)" -ForegroundColor Yellow
            continue
        }
        if ($choice -notin @("", "A")) {
            Write-Host "请按提示选择，按 Enter 自动检测。"
            continue
        }

        Write-Host "正在检测浏览器登录状态并联网验证..."
        $det = Invoke-PinterestDetection $PythonExe
        Show-PinterestDetection $det
        if ($det.authenticated -and $det.status -eq "auth_ok") {
            $saved = [string](Read-ExistingEnv $EnvPath)["PINTEREST_SESS"]
            if (-not $saved) { throw "验证通过，但未能从本机配置确认保存结果。" }
            $label = Get-BrowserLabel $det.source
            Write-Host "Pinterest 登录已验证，来源：$label" -ForegroundColor Green
            return @{ value = $saved; verified = $true }
        }
        if ($det.message) { Write-Host $det.message -ForegroundColor Yellow }
        $allowLogin = $det.status -in @("cookie_missing", "unauthenticated", "auth_failed", "cookie_expired")
        if (-not $allowLogin) {
            Write-Host "本次未能验证登录状态，未替换本机配置。"
            $prompt = "Enter 重试检测 / S 跳过"
            continue
        }
        Write-Host "  日常 Chrome 打开时可能锁住资料。Chrome 136 起也不允许调试默认资料目录。"
        Write-Host "  Pinterest 专用登录窗口使用独立资料，不会接管日常窗口，首次可能需要重新登录。"
        Write-Host "  优先使用 Chrome，找不到时使用 Edge。"
        $prompt = "Enter 重试检测 / L 打开专用登录窗口 / S 跳过 / M 手动粘贴"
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

$pinConfig = Read-PinterestSessionConfig $existing["PINTEREST_SESS"] $pythonExe
$pinterestSess = $pinConfig.value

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
    "# Pinterest 登录 Cookie：可选。按 Enter 优先检测 Chrome 或默认浏览器。",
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
$pinterestValidated = [bool]$pinConfig.verified
if ($pinterestSess -and -not $pinterestValidated) {
    Write-Host "正在验证本机已有的 Pinterest 登录信息..."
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
}
Write-Host "下一步："
if ($pinterestValidated) {
    Write-Host "  Pinterest 已验证，可启动工具使用。"
}
else {
    Write-Host "  1. Pinterest 未完成有效验证，工具仍会启动，但会自动降级到其他图源。"
    Write-Host "  2. 进入网页后可点击右上角 Pinterest 状态重新打开配置。"
}
Write-Host "  双击 2_启动工具.bat，或运行 start.bat。"
Write-Host ""
