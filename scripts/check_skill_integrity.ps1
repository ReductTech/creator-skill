param([string]$SkillRoot = (Split-Path -Parent $PSScriptRoot))
$ErrorActionPreference = 'Stop'
$SkillRoot = (Resolve-Path -LiteralPath $SkillRoot).Path
$lock = Get-Content -LiteralPath (Join-Path $SkillRoot 'references/integration/d16-source-lock.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$maintained = Get-Content -LiteralPath (Join-Path $SkillRoot 'references/integration/maintained-source-lock.json') -Raw -Encoding UTF8 | ConvertFrom-Json
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archivePath = Join-Path $SkillRoot 'assets/component-extraction/history/d16-engine.zip'
if ((Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant() -ne $lock.frozen_archive_sha256) { throw 'Historical D16 archive changed' }
$archive = [System.IO.Compression.ZipFile]::OpenRead($archivePath)
$verified = 0
try {
    foreach ($property in $lock.files.PSObject.Properties) {
        $entry = $archive.GetEntry($property.Name)
        if (-not $entry) { throw "Missing historical D16 source: $($property.Name)" }
        $stream = $entry.Open()
        $hasher = [System.Security.Cryptography.SHA256]::Create()
        try { $actual = [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '').ToLowerInvariant() }
        finally { $stream.Dispose(); $hasher.Dispose() }
        if ($actual -ne $property.Value) { throw "Historical D16 source changed: $($property.Name)" }
        if ($property.Name.StartsWith('scripts/visual_evaluation/')) {
            $file = Join-Path $SkillRoot $property.Name
            if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $property.Value) { throw "Evaluator boundary changed: $($property.Name)" }
        }
        $verified++
    }
} finally { $archive.Dispose() }
$currentVerified = 0
foreach ($set in @($maintained.engine_files, $maintained.integration_files)) {
    foreach ($property in $set.PSObject.Properties) {
        $file = Join-Path $SkillRoot $property.Name
        if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw "Missing maintained source: $($property.Name)" }
        if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() -ne $property.Value) { throw "Maintained source changed: $($property.Name)" }
        $currentVerified++
    }
}
foreach ($relative in @('SKILL.md','player-preview/package.json','shared/react/presentation/index.ts','scripts/tools.py','scripts/module/package_course.py','scripts/paperfigure_components.py','scripts/paperfigure_html.py','scripts/integration/html-save.js','references/integration/html-delivery.md','requirements.lock.txt')) {
    if (-not (Test-Path -LiteralPath (Join-Path $SkillRoot $relative) -PathType Leaf)) { throw "Missing integration entry: $relative" }
}
foreach ($relative in @('scripts/paperfigure_shuku.py','scripts/paperfigure_agent.py','scripts/integration/shuku-agent.mjs','assets/shuku-react/agent.ts','assets/shuku-react/picking.ts','assets/shuku-react/selection.ts','assets/shuku-react/PaperFigure.tsx','assets/shuku-react/scene.ts','assets/shuku-react/svg-runtime.ts','assets/shuku-react/paperfigure.css','references/integration/shuku-react.md','references/integration/agent-editing.md')) {
    if (-not (Test-Path -LiteralPath (Join-Path $SkillRoot $relative) -PathType Leaf)) { throw "Missing React integration entry: $relative" }
}
$skill = Get-Content -LiteralPath (Join-Path $SkillRoot 'SKILL.md') -Raw -Encoding UTF8
foreach ($match in [regex]::Matches($skill,'\]\(([^)#]+)(?:#[^)]*)?\)')) {
    $link = $match.Groups[1].Value
    if ($link -notmatch '^[a-zA-Z]+:' -and -not (Test-Path -LiteralPath (Join-Path $SkillRoot $link))) { throw "Broken Skill link: $link" }
}
[ordered]@{status='passed';historicalD16FilesVerified=$verified;maintainedFilesVerified=$currentVerified;maintainedVersion=$maintained.version;frozenArchiveSha256=$lock.frozen_archive_sha256;scope='historical archive, current source hashes, unchanged evaluator, framework entries and Skill links; excludes visual accuracy'} | ConvertTo-Json
