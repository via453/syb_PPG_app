$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Drawing
$project = Split-Path -Parent $PSScriptRoot
$folder = Join-Path $project 'docs\ui-acceptance\final'
$names = @('01-home.png', '04-live-result.png', '07-journal-with-report.png', '06-report-advice.png')
$canvas = New-Object System.Drawing.Bitmap 1472, 846
$graphics = [System.Drawing.Graphics]::FromImage($canvas)
try {
    $graphics.Clear([System.Drawing.Color]::FromArgb(235,235,231))
    $graphics.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    for ($i = 0; $i -lt $names.Count; $i++) {
        $source = [System.Drawing.Image]::FromFile((Join-Path $folder $names[$i]))
        try { $graphics.DrawImage($source, (16 + 364 * $i), 16, 348, 773) } finally { $source.Dispose() }
    }
    $font = New-Object System.Drawing.Font 'Segoe UI', 11
    $brush = New-Object System.Drawing.SolidBrush ([System.Drawing.Color]::FromArgb(60,65,70))
    try { $graphics.DrawString('Native Android screenshots | REDMI K80 | v1.5.0 | Real model / sample UDP replay', $font, $brush, 16, 810) }
    finally { $font.Dispose(); $brush.Dispose() }
    $canvas.Save((Join-Path $folder 'four-screens.png'), [System.Drawing.Imaging.ImageFormat]::Png)
} finally { $graphics.Dispose(); $canvas.Dispose() }
