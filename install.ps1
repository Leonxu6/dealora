# Install Dealora on Windows: an AI sales employee who works around the clock.
#
#   irm https://raw.githubusercontent.com/Leonxu6/dealora/main/install.ps1 | iex
#
# in PowerShell (from the Command Prompt: powershell -ExecutionPolicy Bypass -c "irm
# https://raw.githubusercontent.com/Leonxu6/dealora/main/install.ps1 | iex"). No administrator rights
# are needed. Everything goes under %USERPROFILE%\.dealora: Dealora itself, and the agent runtime it runs
# on (Hermes Agent, pinned to the version this release is tested with, installed by its own Windows
# installer) with its own data folder. The dealora command (in %USERPROFILE%\.dealora\bin) goes on your
# PATH; an existing Hermes installation and its hermes command are left alone. It asks your language
# first and speaks it from then on; then it gets everything in place, one line each, while the details go
# to %USERPROFILE%\.dealora\install.log; then the setup wizard asks about her model, your mailbox, your
# company and your phone, and she starts with her workbench open in your browser.
#
# Run it again to update: it moves to the latest release, keeps her company profile, her settings and
# every file you edited, and restarts her.
#
# Options (as a file: powershell -ExecutionPolicy Bypass -File install.ps1 ...; from the web:
# & ([scriptblock]::Create((irm https://raw.githubusercontent.com/Leonxu6/dealora/main/install.ps1))) ...):
#   -Version TAG     the Dealora release to install (default: the latest release; or DEALORA_VERSION)
#   -NoStart         install and set up, but do not start her
#   -Yes, -Set KEY=VALUE[,KEY=VALUE...], -Answers FILE, -Preset NAME, -NoModel, -NoMail, -NoPhone
#                    passed to dealora setup (-Yes: no questions; -Set boss_language=en: the language,
#                    unasked)
# Run from a checkout, it uses that checkout as it is.
#
# Environment: DEALORA_HOME (default %USERPROFILE%\.dealora), DEALORA_VERSION, WEBAPP_PORT, her model
# without questions (DEALORA_MODEL_PROVIDER, DEALORA_MODEL and the provider's key variable; see
# .env.example), HERMES_REPO_URL (another place to get the runtime's code from, such as a mirror),
# DEALORA_WORKBENCH_TARBALL (a workbench bundle to use, path or URL), DEALORA_ARCHIVE (Dealora's source as a
# .zip to install instead of downloading the release, path or URL: from a mirror, or offline), NO_COLOR.
#
# This file is ASCII: Windows PowerShell 5.1 reads a script file in the computer's own code page, so the
# lines it prints in Chinese are written in \u escapes. They are install.sh's own lines
# (employee/tests/test_install_ps1.py keeps the two equal).

param(
    [string]$Version = "",
    [switch]$NoStart,
    [switch]$Yes,
    [switch]$NoModel,
    [switch]$NoMail,
    [switch]$NoPhone,
    [string[]]$Set = @(),
    [string]$Answers = "",
    [string]$Preset = ""
)

# `irm ... | iex` runs this text in the caller's own PowerShell, where `exit` would close the window: only
# a script file may end with an exit status. A scriptblock literal knows the file it was read from;
# iex'd text has none.
$DealoraAsFile = [bool]{}.File

function Install-Dealora {
    param([hashtable]$Opts)
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'          # Invoke-WebRequest crawls while it draws progress
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch { }

    # >>> texts (employee/tests/test_install_ps1.py writes this block: install.sh's lines, and Windows' own)
    $Texts = @{
        'zh' = @{
            'plan' = '\u63a5\u4e0b\u6765\u5728\u8fd9\u53f0\u7535\u8111\u4e0a\u88c5\u597d Dora\uff0c\u4f60\u7684 AI \u9500\u552e\u5458\u5de5\uff1a'
            'plan_get' = '\u4e0b\u8f7d Dealora'
            'plan_runtime' = '\u5b89\u88c5\u5979\u7684\u8fd0\u884c\u73af\u5883 Hermes Agent\uff08\u7b2c\u4e00\u6b21\u8981\u51e0\u5206\u949f\uff09'
            'plan_workbench' = '\u51c6\u5907\u5979\u7684\u5de5\u4f5c\u53f0'
            'plan_setup' = '\u8bbe\u7f6e\uff1a\u5979\u7528\u7684\u6a21\u578b\u3001\u4f60\u7684\u90ae\u7bb1\u3001\u4f60\u7684\u516c\u53f8\u3001\u4f60\u7684\u624b\u673a\uff08\u5927\u7ea6 5 \u5206\u949f\uff09'
            'plan_start' = '\u5979\u5f00\u5de5\uff0c\u5de5\u4f5c\u53f0\u5728\u6d4f\u89c8\u5668\u91cc\u6253\u5f00'
            'ready' = '\u5148\u51c6\u5907\u597d\u4e24\u6837\u4e1c\u897f\uff1a'
            'ready_key' = '\u5979\u7528\u7684\u6a21\u578b\u7684 API key\uff1aDeepSeek\u3001\u901a\u4e49\u5343\u95ee\u3001OpenAI\u3001Claude\u2026\u2026\u54ea\u4e00\u5bb6\u90fd\u884c'
            'ready_mail' = '\u4e00\u4e2a\u5979\u80fd\u7528\u6765\u5199\u4fe1\u7684\u90ae\u7bb1\uff0c\u548c\u5b83\u7ed9\u90ae\u4ef6\u7a0b\u5e8f\u7528\u7684\u5bc6\u7801\uff08QQ \u90ae\u7bb1\u53eb\u6388\u6743\u7801\uff0cGmail \u53eb\u5e94\u7528\u4e13\u7528\u5bc6\u7801\uff09'
            'update' = '\u66f4\u65b0 Dealora\uff1a\u5979\u7684\u516c\u53f8\u8d44\u6599\u3001\u8bbe\u7f6e\u548c\u4f60\u6539\u8fc7\u7684\u6587\u4ef6\u90fd\u4f1a\u4fdd\u7559\u3002'
            'log' = '\u8be6\u7ec6\u8bb0\u5f55\uff1a%s'
            'here' = '\u7528\u8fd9\u4efd\u4ee3\u7801\uff1a%s'
            'getting' = '\u4e0b\u8f7d Dealora'
            'updating' = '\u66f4\u65b0 Dealora'
            'got' = '\u4e0b\u8f7d Dealora %s'
            'updated' = '\u66f4\u65b0 Dealora \u5230 %s'
            'get_failed' = '\u62ff\u4e0d\u5230 Dealora %s\uff08%s\uff09\uff1a\u68c0\u67e5\u4e00\u4e0b\u7f51\u7edc\uff0c\u518d\u8fd0\u884c\u4e00\u6b21\u5b89\u88c5\u3002'
            'runtime_have' = '\u8fd0\u884c\u73af\u5883 Hermes Agent %s \u5df2\u7ecf\u88c5\u597d'
            'runtime' = '\u5b89\u88c5\u8fd0\u884c\u73af\u5883 Hermes Agent %s'
            'runtime_hint' = '\u7b2c\u4e00\u6b21\u8981\u51e0\u5206\u949f'
            'runtime_get_failed' = '\u4e0b\u8f7d\u4e0d\u5230\u8fd0\u884c\u73af\u5883\u7684\u5b89\u88c5\u7a0b\u5e8f\uff1a\u68c0\u67e5\u4e00\u4e0b\u548c GitHub \u7684\u8fde\u63a5\uff0c\u518d\u8fd0\u884c\u4e00\u6b21\u5b89\u88c5\u3002'
            'retrying' = '\u4ece GitHub \u4e0b\u8f7d\u6ca1\u6210\u529f\uff0c%s \u79d2\u540e\u518d\u8bd5\u4e00\u6b21\u3002'
            'runtime_failed' = '\u8fd0\u884c\u73af\u5883\u6ca1\u6709\u88c5\u597d\u3002\u4e0a\u9762\u662f\u5b83\u6700\u540e\u7684\u51e0\u884c\uff0c\u5b8c\u6574\u8bb0\u5f55\u5728 %s \u548c %s\u3002\u518d\u8fd0\u884c\u4e00\u6b21\u5b89\u88c5\u5c31\u4f1a\u91cd\u8bd5\u3002'
            'workbench' = '\u51c6\u5907\u5de5\u4f5c\u53f0'
            'workbench_failed' = '\u5de5\u4f5c\u53f0\u6ca1\u51c6\u5907\u597d\uff1a\u5979\u7167\u6837\u80fd\u5de5\u4f5c\uff0c\u4e4b\u540e\u7528 %s \u518d\u62ff\u3002'
            'version_main' = '\u67e5\u4e0d\u5230\u6700\u65b0\u53d1\u5e03\u7248\u672c\uff0c\u5148\u4ece main \u5b89\u88c5\u3002'
            'setup' = '\u8bbe\u7f6e\u5979'
            'start' = '\u5f00\u5de5'
            'unsupported' = 'Dealora \u9700\u8981 64 \u4f4d\u7684 Windows 10 \u6216\u66f4\u65b0\u7684\u7248\u672c\u3002'
            'update_stop' = '\u5979\u6b63\u5728\u5de5\u4f5c\uff1a\u5148\u505c\u4e0b\u6765\u6362\u65b0\u7248\u672c\uff0c\u88c5\u5b8c\u518d\u5f00\u5de5\u3002'
            'too_old' = 'Dealora %s \u8fd8\u4e0d\u80fd\u88c5\u5728 Windows \u4e0a\uff1a\u4e0d\u6307\u5b9a\u7248\u672c\u518d\u8fd0\u884c\u4e00\u6b21\u5b89\u88c5\uff0c\u5c31\u4f1a\u88c5\u4e0a\u6700\u65b0\u7248\u3002'
            'tagline' = '\u4f60\u7684 AI \u9500\u552e\u5458\u5de5\uff1a\u627e\u5ba2\u6237\u3001\u5199\u5f00\u53d1\u4fe1\u3001\u8ddf\u8fdb\u56de\u590d\uff0c\u5168\u5929\u4e0d\u505c\u3002'
        }
        'zh-hant' = @{
            'plan' = '\u63a5\u4e0b\u4f86\u5728\u9019\u53f0\u96fb\u8166\u4e0a\u88dd\u597d Dora\uff0c\u4f60\u7684 AI \u92b7\u552e\u54e1\u5de5\uff1a'
            'plan_get' = '\u4e0b\u8f09 Dealora'
            'plan_runtime' = '\u5b89\u88dd\u5979\u7684\u57f7\u884c\u74b0\u5883 Hermes Agent\uff08\u7b2c\u4e00\u6b21\u8981\u5e7e\u5206\u9418\uff09'
            'plan_workbench' = '\u6e96\u5099\u5979\u7684\u5de5\u4f5c\u53f0'
            'plan_setup' = '\u8a2d\u5b9a\uff1a\u5979\u7528\u7684\u6a21\u578b\u3001\u4f60\u7684\u90f5\u7bb1\u3001\u4f60\u7684\u516c\u53f8\u3001\u4f60\u7684\u624b\u6a5f\uff08\u5927\u7d04 5 \u5206\u9418\uff09'
            'plan_start' = '\u5979\u958b\u5de5\uff0c\u5de5\u4f5c\u53f0\u5728\u700f\u89bd\u5668\u88cf\u6253\u958b'
            'ready' = '\u5148\u6e96\u5099\u597d\u5169\u6a23\u6771\u897f\uff1a'
            'ready_key' = '\u5979\u7528\u7684\u6a21\u578b\u7684 API key\uff1aDeepSeek\u3001\u901a\u7fa9\u5343\u554f\u3001OpenAI\u3001Claude\u2026\u2026\u54ea\u4e00\u5bb6\u90fd\u884c'
            'ready_mail' = '\u4e00\u500b\u5979\u80fd\u7528\u4f86\u5beb\u4fe1\u7684\u90f5\u7bb1\uff0c\u548c\u5b83\u7d66\u90f5\u4ef6\u7a0b\u5f0f\u7528\u7684\u5bc6\u78bc\uff08Gmail \u53eb\u61c9\u7528\u7a0b\u5f0f\u5bc6\u78bc\uff09'
            'update' = '\u66f4\u65b0 Dealora\uff1a\u5979\u7684\u516c\u53f8\u8cc7\u6599\u3001\u8a2d\u5b9a\u548c\u4f60\u6539\u904e\u7684\u6a94\u6848\u90fd\u6703\u4fdd\u7559\u3002'
            'log' = '\u8a73\u7d30\u8a18\u9304\uff1a%s'
            'here' = '\u7528\u9019\u4efd\u7a0b\u5f0f\u78bc\uff1a%s'
            'getting' = '\u4e0b\u8f09 Dealora'
            'updating' = '\u66f4\u65b0 Dealora'
            'got' = '\u4e0b\u8f09 Dealora %s'
            'updated' = '\u66f4\u65b0 Dealora \u5230 %s'
            'get_failed' = '\u62ff\u4e0d\u5230 Dealora %s\uff08%s\uff09\uff1a\u6aa2\u67e5\u4e00\u4e0b\u7db2\u7d61\uff0c\u518d\u57f7\u884c\u4e00\u6b21\u5b89\u88dd\u3002'
            'runtime_have' = '\u57f7\u884c\u74b0\u5883 Hermes Agent %s \u5df2\u7d93\u88dd\u597d'
            'runtime' = '\u5b89\u88dd\u57f7\u884c\u74b0\u5883 Hermes Agent %s'
            'runtime_hint' = '\u7b2c\u4e00\u6b21\u8981\u5e7e\u5206\u9418'
            'runtime_get_failed' = '\u4e0b\u8f09\u4e0d\u5230\u57f7\u884c\u74b0\u5883\u7684\u5b89\u88dd\u7a0b\u5f0f\uff1a\u6aa2\u67e5\u4e00\u4e0b\u548c GitHub \u7684\u9023\u7dda\uff0c\u518d\u57f7\u884c\u4e00\u6b21\u5b89\u88dd\u3002'
            'retrying' = '\u5f9e GitHub \u4e0b\u8f09\u6c92\u6210\u529f\uff0c%s \u79d2\u5f8c\u518d\u8a66\u4e00\u6b21\u3002'
            'runtime_failed' = '\u57f7\u884c\u74b0\u5883\u6c92\u6709\u88dd\u597d\u3002\u4e0a\u9762\u662f\u5b83\u6700\u5f8c\u7684\u5e7e\u884c\uff0c\u5b8c\u6574\u8a18\u9304\u5728 %s \u548c %s\u3002\u518d\u57f7\u884c\u4e00\u6b21\u5b89\u88dd\u5c31\u6703\u91cd\u8a66\u3002'
            'workbench' = '\u6e96\u5099\u5de5\u4f5c\u53f0'
            'workbench_failed' = '\u5de5\u4f5c\u53f0\u6c92\u6e96\u5099\u597d\uff1a\u5979\u7167\u6a23\u80fd\u5de5\u4f5c\uff0c\u4e4b\u5f8c\u7528 %s \u518d\u62ff\u3002'
            'version_main' = '\u67e5\u4e0d\u5230\u6700\u65b0\u767c\u4f48\u7248\u672c\uff0c\u5148\u5f9e main \u5b89\u88dd\u3002'
            'setup' = '\u8a2d\u5b9a\u5979'
            'start' = '\u958b\u5de5'
            'unsupported' = 'Dealora \u9700\u8981 64 \u4f4d\u5143\u7684 Windows 10 \u6216\u66f4\u65b0\u7684\u7248\u672c\u3002'
            'update_stop' = '\u5979\u6b63\u5728\u5de5\u4f5c\uff1a\u5148\u505c\u4e0b\u4f86\u63db\u65b0\u7248\u672c\uff0c\u88dd\u5b8c\u518d\u958b\u5de5\u3002'
            'too_old' = 'Dealora %s \u9084\u4e0d\u80fd\u88dd\u5728 Windows \u4e0a\uff1a\u4e0d\u6307\u5b9a\u7248\u672c\u518d\u57f7\u884c\u4e00\u6b21\u5b89\u88dd\uff0c\u5c31\u6703\u88dd\u4e0a\u6700\u65b0\u7248\u3002'
            'tagline' = '\u4f60\u7684 AI \u92b7\u552e\u54e1\u5de5\uff1a\u627e\u5ba2\u6236\u3001\u5beb\u958b\u767c\u4fe1\u3001\u8ddf\u9032\u56de\u8986\uff0c\u5168\u5929\u4e0d\u505c\u3002'
        }
        'en' = @{
            'plan' = 'Next, Dora, your AI sales employee, gets set up on this computer:'
            'plan_get' = 'Download Dealora'
            'plan_runtime' = 'Install her runtime, Hermes Agent (a few minutes the first time)'
            'plan_workbench' = 'Get her workbench ready'
            'plan_setup' = 'Set up: her model, your mailbox, your company, your phone (about 5 minutes)'
            'plan_start' = 'She starts, and her workbench opens in your browser'
            'ready' = 'Have two things ready:'
            'ready_key' = 'an API key for her model: DeepSeek, OpenAI, Claude, Gemini... any of them'
            'ready_mail' = 'a mailbox she can write from, and its password for mail programs (Gmail calls it an app password)'
            'update' = 'Updating Dealora: her company profile, her settings and every file you edited are kept.'
            'log' = 'Details: %s'
            'here' = 'Using this checkout: %s'
            'getting' = 'Download Dealora'
            'updating' = 'Update Dealora'
            'got' = 'Download Dealora %s'
            'updated' = 'Update Dealora to %s'
            'get_failed' = 'Could not get Dealora %s from %s: check the connection and run the installer again.'
            'runtime_have' = 'Runtime: Hermes Agent %s, already installed'
            'runtime' = 'Install the runtime, Hermes Agent %s'
            'runtime_hint' = 'a few minutes the first time'
            'runtime_get_failed' = 'Could not download the runtime''s installer: check the connection to GitHub and run the installer again.'
            'retrying' = 'The download from GitHub did not go through: trying again in %s seconds.'
            'runtime_failed' = 'The runtime did not install. Its last lines are above; all of it is in %s and %s. Run the installer again to retry.'
            'workbench' = 'Get the workbench ready'
            'workbench_failed' = 'No workbench yet: she still works; get it later with %s.'
            'version_main' = 'Could not find the latest release; installing from main.'
            'setup' = 'Setting her up'
            'start' = 'Starting'
            'unsupported' = 'Dealora needs 64-bit Windows 10 or later.'
            'update_stop' = 'She is at work: she stops for the new version and starts again at the end.'
            'too_old' = 'Dealora %s does not install on Windows: run the installer without a version for the latest.'
            'tagline' = 'Your AI sales employee: finds buyers, writes, follows up.'
        }
    }
    $Menu = @{ 'title' = '\u9009\u62e9\u8bed\u8a00 \u00b7 \u9078\u64c7\u8a9e\u8a00 \u00b7 Language'; 'zh' = '\u7b80\u4f53\u4e2d\u6587'; 'zh-hant' = '\u7e41\u9ad4\u4e2d\u6587'; 'en' = 'English' }
    # <<< texts

    $GithubRepo = 'Leonxu6/dealora'
    $OneLiner = "irm https://raw.githubusercontent.com/$GithubRepo/main/install.ps1 | iex"
    $UserHome = [Environment]::GetFolderPath('UserProfile')   # its long name, never an 8.3 alias
    $DealoraHome = if ($env:DEALORA_HOME) { $env:DEALORA_HOME } else { Join-Path $UserHome '.dealora' }
    New-Item -ItemType Directory -Force -Path $DealoraHome | Out-Null
    $Log = Join-Path $DealoraHome 'install.log'
    Add-Content -LiteralPath $Log -Encoding UTF8 -Value ("`r`n=== {0} install.ps1" -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'))
    $Root = Join-Path $DealoraHome 'hermes'
    $CodeDir = Join-Path $DealoraHome 'dealora'
    $Bin = Join-Path $DealoraHome 'bin'
    $Modern = [bool]$env:WT_SESSION -or $env:TERM_PROGRAM -eq 'vscode'
    $Marks = if ($Modern) { @{ ok = [string][char]0x2713; bad = [string][char]0x2717; head = [string][char]0x25C6; spin = @([string][char]0x280B, [string][char]0x2819, [string][char]0x2839, [string][char]0x2838, [string][char]0x283C, [string][char]0x2834, [string][char]0x2826, [string][char]0x2827, [string][char]0x2807, [string][char]0x280F) } }
              else { @{ ok = [string][char]0x221A; bad = [string][char]0xD7; head = [string][char]0x25A0; spin = @('|', '/', '-', '\') } }
    $Dot = [string][char]0xB7
    $Tty = -not [Console]::IsOutputRedirected
    $Interactive = (-not $Opts.Yes) -and [Environment]::UserInteractive -and -not [Console]::IsInputRedirected

    # ------------------------------------------------------------------ how it looks
    function T([string]$Key) {
        $text = [regex]::Unescape($Texts[$Lang][$Key])
        foreach ($value in $args) {
            $at = $text.IndexOf('%s')
            if ($at -ge 0) { $text = $text.Substring(0, $at) + [string]$value + $text.Substring($at + 2) }
        }
        return $text
    }
    function Say([string]$Text) { Write-Host "  $Text" }
    function Ok([string]$Text) { Write-Host -NoNewline '  '; Write-Host -NoNewline -ForegroundColor Green $Marks.ok; Write-Host " $Text" }
    function Bad([string]$Text) { Write-Host -NoNewline '  '; Write-Host -NoNewline -ForegroundColor Red $Marks.bad; Write-Host " $Text" }
    function Warn([string]$Text) { Write-Host -NoNewline '  '; Write-Host -NoNewline -ForegroundColor Yellow '!'; Write-Host " $Text" }
    function Note([string]$Text) { Write-Host -ForegroundColor DarkGray "  $Text" }
    function Head([string]$Text) { Write-Host ''; Write-Host -ForegroundColor Magenta ("  " + $Marks.head + " " + $Text) }
    function Cells([string]$Text) {         # columns on a console: Chinese characters take two
        $n = 0
        foreach ($ch in $Text.ToCharArray()) { if ([int]$ch -ge 0x1100) { $n += 2 } else { $n += 1 } }
        return $n
    }
    function Clock([datetime]$Since) {
        $t = (Get-Date) - $Since
        return ('{0}:{1:00}' -f [int][math]::Floor($t.TotalMinutes), $t.Seconds)
    }
    function Draw([string]$Text, [ConsoleColor]$Color, [string]$Mark) {     # one line, written over the last
        $width = 80
        try { $width = [Console]::WindowWidth } catch { }
        $pad = [math]::Max(0, $width - 1 - (Cells $Text) - 4)
        Write-Host -NoNewline "`r  "
        Write-Host -NoNewline -ForegroundColor $Color $Mark
        Write-Host -NoNewline (" $Text" + (' ' * $pad))
    }

    # A step that runs a program while one line turns; its output goes to the log. Returns its status.
    function Run-Step([string]$Label, [string]$Hint, [string]$Exe, [string[]]$Arguments) {
        $out = Join-Path $DealoraHome 'install-step.out'
        $err = Join-Path $DealoraHome 'install-step.err'
        Remove-Item -LiteralPath $out, $err -Force -ErrorAction SilentlyContinue
        $line = ($Arguments | ForEach-Object { Quote-Arg $_ }) -join ' '
        $started = Get-Date
        if (-not $Tty) { Write-Host "  -> $Label" }
        $proc = Start-Process -FilePath $Exe -ArgumentList $line -NoNewWindow -PassThru -WorkingDirectory ([IO.Path]::GetTempPath()) `
            -RedirectStandardOutput $out -RedirectStandardError $err
        $null = $proc.Handle                           # without it the exit code is lost
        $i = 0
        while (-not $proc.WaitForExit(150)) {
            if ($Tty) { Draw ("$Label  " + (Clock $started) + "  $Hint") Magenta $Marks.spin[$i % $Marks.spin.Count] }
            $i++
        }
        $proc.WaitForExit()
        $code = $proc.ExitCode
        foreach ($f in $out, $err) {
            if (Test-Path -LiteralPath $f) {
                $lines = @(Get-Content -LiteralPath $f -ErrorAction SilentlyContinue)
                if ($lines.Count) { Add-Content -LiteralPath $Log -Encoding UTF8 -Value $lines }
                Remove-Item -LiteralPath $f -Force -ErrorAction SilentlyContinue
            }
        }
        if ($Tty) {
            if ($code -eq 0) { Draw ("$Label  " + (Clock $started)) Green $Marks.ok } else { Draw $Label Red $Marks.bad }
            Write-Host ''
        } elseif ($code -eq 0) { Ok "$Label  $(Clock $started)" } else { Bad $Label }
        return $code
    }
    function Quote-Arg([string]$Arg) {               # one argument, as Windows programs read their command line
        if ($Arg -and $Arg -notmatch '[\s"]') { return $Arg }
        return '"' + ($Arg -replace '(\\*)"', '$1$1\"' -replace '(\\+)$', '$1$1') + '"'
    }
    function Show-Tail {
        Write-Host ''
        Get-Content -LiteralPath $Log -Tail 12 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host -ForegroundColor DarkGray "    $_" }
    }
    # URI into the file OUTFILE. GitHub now and then turns a download away (429: too many requests from an
    # address that many people share) or drops it: five tries, 5, 10, 20 and 40 seconds apart, each wait
    # said (in the log only, with -Quiet, while a line turns).
    function Get-Url([string]$Uri, [string]$OutFile, [switch]$Quiet) {
        $delay = 5
        while ($true) {
            try { Invoke-WebRequest -UseBasicParsing -Uri $Uri -OutFile $OutFile; return } catch {
                if ($delay -gt 40) { throw }
                Add-Content -LiteralPath $Log -Encoding UTF8 -Value "${Uri}: $_"
                if (-not $Quiet) { Note (T retrying $delay) }
                Start-Sleep -Seconds $delay
                $delay *= 2
            }
        }
    }
    function Remove-Folder([string]$Path) {
        if (Test-Path -LiteralPath $Path) {
            try { [IO.Directory]::Delete($Path, $true) } catch { Add-Content -LiteralPath $Log -Encoding UTF8 -Value "could not remove $Path : $_" }
        }
    }
    function Is-Link([string]$Path) {
        $item = Get-Item -LiteralPath $Path -Force -ErrorAction SilentlyContinue
        return [bool]($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint))
    }
    function Find-Hermes {                           # the runtime's command: where its installer publishes it, or in its checkout
        foreach ($p in (Join-Path $Root 'bin\hermes.exe'), (Join-Path $Root 'hermes-agent\.hermes\bin\hermes.exe')) {
            if (Test-Path -LiteralPath $p) { return $p }
        }
        return ''
    }
    function Find-Python {                           # the runtime's own Python
        $dir = Get-ChildItem -LiteralPath (Join-Path $Root 'tools') -Directory -Filter 'python-*' -ErrorAction SilentlyContinue |
            Where-Object { Test-Path -LiteralPath (Join-Path $_.FullName 'python.exe') } |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($dir) { return (Join-Path $dir.FullName 'python.exe') }
        return ''
    }
    function Quiet([string]$Exe, [string[]]$Arguments) {     # a program's exit status, its output dropped
        $ErrorActionPreference = 'Continue'
        & $Exe @Arguments *> $null
        return $LASTEXITCODE
    }
    function Get-UserPath {                          # the user's PATH as written (%VARIABLES% unexpanded)
        $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment')
        if (-not $key) { return $null }
        try {
            if ($key.GetValueNames() -notcontains 'Path') { return $null }
            return @{ Value = [string]$key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames); Kind = $key.GetValueKind('Path') }
        } finally { $key.Close() }
    }
    function Restore-UserPath($Before) {             # as it was before the runtime's installer added its own folder
        $now = Get-UserPath
        if (($null -eq $Before -and $null -eq $now) -or ($Before -and $now -and $Before.Value -eq $now.Value)) { return $false }
        $key = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment')
        try {
            if ($null -eq $Before) { $key.DeleteValue('Path', $false) } else { $key.SetValue('Path', $Before.Value, $Before.Kind) }
        } finally { $key.Close() }
        return $true
    }

    # The computer's proxy (Settings > Network > Proxy), for the programs this runs: git, uv and Python's
    # downloads read only these variables.
    if (-not ($env:HTTPS_PROXY -or $env:https_proxy -or $env:HTTP_PROXY -or $env:http_proxy -or $env:ALL_PROXY)) {
        try {
            $probe = [Uri]'https://github.com'
            $proxy = [Net.WebRequest]::GetSystemWebProxy().GetProxy($probe)
            if ($proxy -and $proxy.Scheme -eq 'http' -and $proxy.Authority -ne $probe.Authority) {
                $env:HTTPS_PROXY = "http://$($proxy.Authority)"
                $env:HTTP_PROXY = $env:HTTPS_PROXY
                if (-not ($env:NO_PROXY -or $env:no_proxy)) { $env:NO_PROXY = 'localhost,127.0.0.1,::1' }
            }
        } catch { }
    }

    # ------------------------------------------------------------------ the language
    # The one given (-Set boss_language=...), else hers from an earlier setup, else asked, offering
    # the computer's own first.
    $Lang = ''
    foreach ($item in $Opts.Set) { if ($item -like 'boss_language=*') { $Lang = $item.Substring(14) } }
    $Saved = Join-Path $Root 'profiles\dora\employee\company.json'
    $Update = Test-Path -LiteralPath $Saved
    if (-not $Lang -and $Update) {
        try { $Lang = [string]([IO.File]::ReadAllText($Saved, [Text.Encoding]::UTF8) | ConvertFrom-Json).boss_language } catch { }
    }
    if (@('zh', 'zh-hant', 'en') -notcontains $Lang) { $Lang = '' }
    $culture = (Get-UICulture).Name
    $guess = if ($culture -match '^zh-(TW|HK|MO|Hant)') { 'zh-hant' } elseif ($culture -like 'zh*') { 'zh' } else { 'en' }

    Write-Host ''
    Write-Host -ForegroundColor Magenta '  DEALORA'
    Write-Host -ForegroundColor DarkGray ('  ' + [regex]::Unescape($Texts[$(if ($Lang) { $Lang } else { $guess })]['tagline']))

    if (-not $Lang) {
        $Lang = $guess
        if ($Interactive) {
            $codes = @('zh', 'zh-hant', 'en')
            Write-Host ''
            Write-Host ('  ' + [regex]::Unescape($Menu['title']))
            for ($i = 0; $i -lt 3; $i++) { Write-Host ('    {0}  {1}' -f ($i + 1), [regex]::Unescape($Menu[$codes[$i]])) }
            $answer = Read-Host ('  1-3 [{0}]' -f ([array]::IndexOf($codes, $guess) + 1))
            if ($answer -match '^\s*([123])\s*$') { $Lang = $codes[[int]$Matches[1] - 1] }
        }
    }

    if ([Environment]::OSVersion.Version.Major -lt 10 -or -not [Environment]::Is64BitOperatingSystem) {
        Bad (T unsupported)
        $Opts.Exit = 1; return
    }

    if ($Update) {
        Write-Host ''
        Say (T update)
    } else {
        Write-Host ''
        Write-Host ('  ' + (T plan))
        $n = 1
        foreach ($step in 'get', 'runtime', 'workbench', 'setup', 'start') {
            Write-Host -NoNewline -ForegroundColor Magenta "    $n"
            Write-Host ('  ' + (T "plan_$step"))
            $n++
        }
        Write-Host ''
        Say (T ready)
        foreach ($thing in 'ready_key', 'ready_mail') {
            Write-Host -NoNewline -ForegroundColor Magenta "    $Dot"
            Write-Host (' ' + (T $thing))
        }
    }
    Note (T log $Log)
    Write-Host ''

    # Clean up any half-deleted .dealora-removing-* folders left behind by an interrupted uninstall.
    $homeParent = Split-Path -Parent $DealoraHome
    $homeLeaf = Split-Path -Leaf $DealoraHome
    if ($homeParent -and (Test-Path -LiteralPath $homeParent)) {
        Get-ChildItem -LiteralPath $homeParent -Directory -Filter "$homeLeaf-removing-*" -ErrorAction SilentlyContinue | ForEach-Object {
            try { Remove-Folder $_.FullName } catch { }
        }
    }

    # ------------------------------------------------------------------ Dealora itself
    $Release = ''                                    # the release being installed, when it is one
    $Stopped = $false                                # she was stopped for the update: she starts again at the end
    $Here = $Opts.Here
    if ($Here -and (Test-Path -LiteralPath (Join-Path $Here 'plugin\dealora\__init__.py')) -and (Test-Path -LiteralPath (Join-Path $Here 'employee\dealora_win.py'))) {
        $Repo = (Resolve-Path -LiteralPath $Here).Path         # run from a checkout: use it as it is
        if (Test-Path -LiteralPath $CodeDir) {
            if (Is-Link $CodeDir) { [IO.Directory]::Delete($CodeDir, $false) } else { Remove-Folder $CodeDir }
        }
        New-Item -ItemType Junction -Path $CodeDir -Target $Repo | Out-Null
        Ok (T here $Repo)
    } else {
        $Version = if ($Opts.Version) { $Opts.Version } else { [string]$env:DEALORA_VERSION }
        $archive = [string]$env:DEALORA_ARCHIVE
        if ($archive -and -not $Version) { $Version = 'archive' }
        if (-not $Version) {
            try {
                $req = [System.Net.HttpWebRequest]::Create("https://github.com/$GithubRepo/releases/latest")
                $req.Timeout = 15000
                $req.AllowAutoRedirect = $false
                $resp = $req.GetResponse()
                $loc = $resp.Headers['Location']
                $resp.Close()
                if ($loc -match '/releases/tag/([^/?#]+)$') { $Version = $Matches[1] }
            } catch {
                $resp = $_.Exception.Response
                if ($resp) {
                    $loc = $resp.Headers['Location']
                    if ($loc -match '/releases/tag/([^/?#]+)$') { $Version = $Matches[1] }
                }
            }
        }
        if (-not $Version) {
            try { $Version = [string](Invoke-RestMethod -UseBasicParsing -TimeoutSec 15 -Uri "https://api.github.com/repos/$GithubRepo/releases/latest").tag_name } catch { }
        }
        if (-not $Version) {
            $Version = 'main'
            Warn (T version_main)
        }
        $fresh = -not (Test-Path -LiteralPath (Join-Path $CodeDir 'employee\dealora_win.py'))
        $label = if ($fresh) { T getting } else { T updating }
        $started = Get-Date
        if ($Tty) { Draw $label Magenta $Marks.spin[0] } else { Write-Host "  -> $label" }
        $zipUrl = if ($archive) { $archive } elseif ($Version -eq 'main') { "https://github.com/$GithubRepo/archive/refs/heads/main.zip" } else { "https://github.com/$GithubRepo/archive/refs/tags/$Version.zip" }
        $zip = Join-Path $DealoraHome 'dealora-download.zip'
        $unpacked = Join-Path $DealoraHome 'dealora.download'
        try {
            Remove-Folder $unpacked
            if ($zipUrl -match '^https?://') { Get-Url $zipUrl $zip -Quiet:$Tty }
            else { Copy-Item -LiteralPath $zipUrl -Destination $zip -Force }
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($zip, $unpacked)   # never Windows' tar: it skips Chinese names
            Remove-Item -LiteralPath $zip -Force
            $top = @(Get-ChildItem -LiteralPath $unpacked -Directory)
            if ($top.Count -ne 1) { throw "unexpected layout in $zipUrl" }
            if (-not (Test-Path -LiteralPath (Join-Path $top[0].FullName 'employee\dealora_win.py'))) {
                Remove-Folder $unpacked                  # a release from before Dealora ran on Windows
                if ($Tty) { Draw $label Red $Marks.bad; Write-Host '' }
                Bad (T too_old $Version)
                $Opts.Exit = 1; return
            }
            [IO.File]::WriteAllText((Join-Path $top[0].FullName '.dealora-version'), "$Version`r`n", [Text.Encoding]::ASCII)
            $old = "$CodeDir.old"
            Remove-Folder $old
            if (Test-Path -LiteralPath $CodeDir) {
                if (Is-Link $CodeDir) {
                    [IO.Directory]::Delete($CodeDir, $false)
                } else {
                    try { [IO.Directory]::Move($CodeDir, $old) } catch {
                        # Her files are in use: she stops, and starts again at the end.
                        $py = Find-Python
                        if ($Tty) { Write-Host '' }
                        Say (T update_stop)
                        if ($py) { & $py -X utf8 (Join-Path $CodeDir 'employee\dealora_win.py') stop | Out-Null }
                        $Stopped = $true
                        Start-Sleep -Seconds 2
                        [IO.Directory]::Move($CodeDir, $old)
                    }
                }
            }
            [IO.Directory]::Move($top[0].FullName, $CodeDir)
            Remove-Folder $old
            Remove-Folder $unpacked
        } catch {
            Add-Content -LiteralPath $Log -Encoding UTF8 -Value "$_"
            if ($Tty) { Draw $label Red $Marks.bad; Write-Host '' }
            Bad (T get_failed $Version $zipUrl)
            $Opts.Exit = 1; return
        }
        $label = if ($fresh) { T got $Version } else { T updated $Version }
        if ($Tty) { Draw ("$label  " + (Clock $started)) Green $Marks.ok; Write-Host '' } else { Ok $label }
        $Repo = $CodeDir
        $Release = if ($Version -eq 'archive') { '' } else { $Version }
    }

    # ------------------------------------------------------------------ the agent runtime
    $ref = @((Get-Content -LiteralPath (Join-Path $Repo 'workbench\HERMES_REF') | Where-Object { $_.Trim() }) | Select-Object -First 1)[0].Trim() -split '\s+'
    $HermesSha = $ref[0]
    $HermesVersion = $ref[-1]
    $Hermes = Find-Hermes
    $env:HERMES_HOME = $Root
    $installed = ''
    if ($Hermes) {
        $ErrorActionPreference = 'Continue'
        $said = (& $Hermes --version 2>$null) | Out-String
        $ErrorActionPreference = 'Stop'
        if ($said -match 'v\d+\.\d+\.\d+') { $installed = $Matches[0] }
    }
    if ($installed -eq $HermesVersion) {
        Ok (T runtime_have $installed)
    } else {
        $installer = Join-Path ([IO.Path]::GetTempPath()) ('hermes-install-' + [guid]::NewGuid().ToString('N') + '.ps1')
        try {
            Get-Url "https://raw.githubusercontent.com/NousResearch/hermes-agent/$HermesSha/scripts/install.ps1" $installer
        } catch {
            Add-Content -LiteralPath $Log -Encoding UTF8 -Value "$_"
            Bad (T runtime_get_failed)
            $Opts.Exit = 1; return
        }
        # Its own installer puts its folder first on the user's PATH: put back the PATH as it was, so that
        # an existing hermes command stays the one that answers (this one is `dealora hermes`).
        $pathBefore = Get-UserPath
        $shell = (Get-Process -Id $PID).Path
        $code = Run-Step (T runtime $HermesVersion) (T runtime_hint) $shell @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', $installer,
            '-Commit', $HermesSha, '-HermesHome', $Root, '-NonInteractive', '-SkipBrowser', '-SkipComputerUse')
        $PathRestored = Restore-UserPath $pathBefore
        Remove-Item -LiteralPath $installer -Force -ErrorAction SilentlyContinue
        if ($code -ne 0 -or -not (Find-Hermes)) {
            Show-Tail
            Bad (T runtime_failed $Log (Join-Path $Root 'logs'))
            $Opts.Exit = 1; return
        }
    }
    $Py = Find-Python
    if (-not $Py) {
        Bad (T runtime_failed $Log (Join-Path $Root 'logs'))
        $Opts.Exit = 1; return
    }
    $Win = Join-Path $CodeDir 'employee\dealora_win.py'

    # ------------------------------------------------------------------ the workbench
    $env:DEALORA_VERSION = $Release
    $code = Run-Step (T workbench) '' $Py @('-X', 'utf8', (Join-Path $Repo 'workbench\scripts\get.py'))
    if ($code -ne 0) { Warn (T workbench_failed $OneLiner) }

    # ------------------------------------------------------------------ the dealora command
    New-Item -ItemType Directory -Force -Path $Bin | Out-Null
    $shim = @(
        '@echo off',
        'rem The dealora command (install.ps1 wrote it): Dealora on the agent runtime''s own Python.',
        'setlocal',
        'set "DEALORA_PY="',
        'for /d %%D in ("%~dp0..\hermes\tools\python-*") do if exist "%%D\python.exe" set "DEALORA_PY=%%D\python.exe"',
        'if not defined DEALORA_PY (',
        '  echo Dealora cannot find its Python: run the installer again. 1>&2',
        '  exit /b 1',
        ')',
        '"%DEALORA_PY%" -X utf8 "%~dp0..\dealora\employee\dealora_win.py" %*',
        'exit /b %ERRORLEVEL%'
    )
    [IO.File]::WriteAllText((Join-Path $Bin 'dealora.cmd'), (($shim -join "`r`n") + "`r`n"), [Text.Encoding]::ASCII)
    # On the user's PATH for every window opened from now on, and in this one at once.
    $null = Quiet $Py @('-X', 'utf8', '-c', 'import sys; sys.path.insert(0, sys.argv[1]); import winsys; winsys.add_to_user_path(sys.argv[2]); winsys.announce_environment()', (Join-Path $Repo 'employee'), $Bin)
    if (@($env:Path -split ';' | ForEach-Object { $_.TrimEnd('\') }) -notcontains $Bin.TrimEnd('\')) { $env:Path = "$Bin;$env:Path" }
    [IO.File]::WriteAllText((Join-Path $DealoraHome 'dealora.env'), "HERMES_HOME=$Root`r`nPROFILE=dora`r`n", (New-Object Text.UTF8Encoding $false))

    # The workbench's port, the first time: the default, unless another Hermes installation here uses it
    # or it is taken. Later runs keep what setup recorded.
    if (-not (Test-Path -LiteralPath (Join-Path $Root 'profiles\dora')) -and -not $env:WEBAPP_PORT) {
        $port = if ((Test-Path -LiteralPath (Join-Path $UserHome '.hermes')) -or ($env:LOCALAPPDATA -and (Test-Path -LiteralPath (Join-Path $env:LOCALAPPDATA 'hermes')))) { 9130 } else { 9120 }
        $listening = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | ForEach-Object { $_.Port })
        while ($listening -contains $port) { $port++ }
        $env:WEBAPP_PORT = [string]$port
    }

    # ------------------------------------------------------------------ her company
    Head (T setup)
    $env:DEALORA_FROM_INSTALL = '1'
    $env:DEALORA_LANGUAGE = $Lang              # the lines speak it before setup has saved it
    $setupArgs = @('setup') + $Opts.SetupArgs + @('--set', "boss_language=$($Lang)")
    if (-not $Interactive -and $setupArgs -notcontains '--yes') { $setupArgs += '--yes' }
    $ErrorActionPreference = 'Continue'
    & $Py -X utf8 $Win @setupArgs
    $code = $LASTEXITCODE
    if ($code -ne 0) { $Opts.Exit = $code; return }

    # What comes next, in the boss's language (the dealora command knows it once she is set up).
    $running = (Quiet $Py @('-X', 'utf8', $Win, 'is-running')) -eq 0
    if ((Quiet $Py @('-X', 'utf8', $Win, 'model', '--check', '--offline')) -ne 0) {
        & $Py -X utf8 $Win line install_no_model --style warn
    } elseif (-not $Opts.NoStart -or $Stopped) {
        Head (T start)
        if ($running) { & $Py -X utf8 $Win restart } else { & $Py -X utf8 $Win start }
        if ($LASTEXITCODE -ne 0) { $Opts.Exit = $LASTEXITCODE; return }
    } elseif ($running) {
        & $Py -X utf8 $Win line install_old_version --style warn
    } else {
        & $Py -X utf8 $Win line next_start --style note
    }
    & $Py -X utf8 $Win line installed
    $Opts.Exit = 0
}

# -Set a=1,b=2 reaches a script file (-File) as one string: split it before each KEY=.
$DealoraSet = @($Set | ForEach-Object { $_ -split ',(?=[A-Za-z_][A-Za-z0-9_.\[\]]*=)' } | Where-Object { $_ })
$DealoraOpts = @{
    Version = $Version; NoStart = [bool]$NoStart; Yes = [bool]$Yes; Set = $DealoraSet; Here = $PSScriptRoot; Exit = 1
    SetupArgs = @(@(
        $(if ($Yes) { '--yes' }); $(if ($NoModel) { '--no-model' }); $(if ($NoMail) { '--no-mail' }); $(if ($NoPhone) { '--no-phone' })
        $(if ($Answers) { '--answers'; $Answers }); $(if ($Preset) { '--preset'; $Preset })
        $(foreach ($item in $DealoraSet) { '--set'; $item })
    ) | Where-Object { $_ })
}
# Variables this sets for the programs it runs, put back afterwards (under iex they are the caller's).
$DealoraKept = @{}
foreach ($name in 'HERMES_HOME', 'DEALORA_VERSION', 'DEALORA_FROM_INSTALL', 'DEALORA_LANGUAGE', 'WEBAPP_PORT', 'HTTPS_PROXY', 'HTTP_PROXY', 'NO_PROXY') {
    $DealoraKept[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
}
try {
    # Called as a statement, never captured: the programs it runs (the setup wizard above all) keep the
    # console. Its exit status comes back in $DealoraOpts.Exit.
    Install-Dealora $DealoraOpts
} finally {
    foreach ($name in $DealoraKept.Keys) {
        if ($null -eq $DealoraKept[$name]) { Remove-Item -LiteralPath "Env:$name" -ErrorAction SilentlyContinue }
        else { [Environment]::SetEnvironmentVariable($name, $DealoraKept[$name], 'Process') }
    }
}
if ($DealoraAsFile) { exit $DealoraOpts.Exit }
if ($DealoraOpts.Exit) { $global:LASTEXITCODE = $DealoraOpts.Exit }
