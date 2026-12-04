param(
    [Parameter(Mandatory=$true)][string]$Python,
    [Parameter(Mandatory=$true)][string]$StateDir,
    [Parameter(Mandatory=$true)][string]$Manifest,
    [Parameter(Mandatory=$true)][ValidatePattern('^[0-9a-f]{64}$')][string]$ArtifactSha256,
    [switch]$Once
)
$ErrorActionPreference = 'Stop'
foreach ($PathValue in @($Python, $StateDir, $Manifest)) {
    if ($PathValue -notmatch '^[A-Za-z]:[\\/]' -or -not (Test-Path -LiteralPath $PathValue)) {
        throw 'Use an existing local absolute path.'
    }
}
$InvokeArgs = @('-m', 'simmer_master.ops.cli', '--state-dir', $StateDir, 'run',
                '--manifest', $Manifest, '--artifact-sha256', $ArtifactSha256)
if ($Once) { $InvokeArgs += '--once' }
& $Python @InvokeArgs
exit $LASTEXITCODE
