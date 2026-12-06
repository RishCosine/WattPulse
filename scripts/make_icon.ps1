Add-Type -AssemblyName System.Drawing

$repoDir = Split-Path -Parent $PSScriptRoot
$assetsDir = Join-Path $repoDir "assets"
New-Item -ItemType Directory -Path $assetsDir -Force | Out-Null
$outIco = Join-Path $assetsDir "wattpulse.ico"

function New-IconPngBytes([int]$size) {
    $bmp = New-Object System.Drawing.Bitmap($size, $size, [System.Drawing.Imaging.PixelFormat]::Format32bppArgb)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.Clear([System.Drawing.Color]::Transparent)

    $pad = [float]($size * 0.06)
    $w = [float]($size - 2 * $pad)
    $r = [float]($size * 0.22)

    $path = New-Object System.Drawing.Drawing2D.GraphicsPath
    $path.AddArc($pad, $pad, $r * 2, $r * 2, 180, 90)
    $path.AddArc($pad + $w - $r * 2, $pad, $r * 2, $r * 2, 270, 90)
    $path.AddArc($pad + $w - $r * 2, $pad + $w - $r * 2, $r * 2, $r * 2, 0, 90)
    $path.AddArc($pad, $pad + $w - $r * 2, $r * 2, $r * 2, 90, 90)
    $path.CloseFigure()

    $bgBrush = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
        (New-Object System.Drawing.PointF(0, 0)),
        (New-Object System.Drawing.PointF($size, $size)),
        [System.Drawing.Color]::FromArgb(255, 19, 28, 46),
        [System.Drawing.Color]::FromArgb(255, 11, 16, 28)
    )
    $g.FillPath($bgBrush, $path)

    $borderPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(160, 56, 189, 248), [Math]::Max(1.2, $size / 28.0))
    $g.DrawPath($borderPen, $path)

    # Lightning bolt
    $boltPts = @(
        (New-Object System.Drawing.PointF(($size * 0.56), ($size * 0.17))),
        (New-Object System.Drawing.PointF(($size * 0.27), ($size * 0.54))),
        (New-Object System.Drawing.PointF(($size * 0.48), ($size * 0.54))),
        (New-Object System.Drawing.PointF(($size * 0.41), ($size * 0.84))),
        (New-Object System.Drawing.PointF(($size * 0.74), ($size * 0.44))),
        (New-Object System.Drawing.PointF(($size * 0.53), ($size * 0.44)))
    )
    $boltBrush = New-Object System.Drawing.Drawing2D.LinearGradientBrush(
        (New-Object System.Drawing.PointF(0, ($size * 0.15))),
        (New-Object System.Drawing.PointF(0, ($size * 0.85))),
        [System.Drawing.Color]::FromArgb(255, 56, 189, 248),
        [System.Drawing.Color]::FromArgb(255, 16, 185, 129)
    )
    $g.FillPolygon($boltBrush, $boltPts)

    $ms = New-Object System.IO.MemoryStream
    $bmp.Save($ms, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
    return ,$ms.ToArray()
}

$sizes = @(64, 32, 16)
$pngs = @()
foreach ($s in $sizes) {
    $pngs += ,(New-IconPngBytes $s)
}

$fs = [System.IO.File]::Open($outIco, [System.IO.FileMode]::Create)
$bw = New-Object System.IO.BinaryWriter($fs)
# ICONDIR: reserved(0), type(1=icon), count
$bw.Write([UInt16]0)
$bw.Write([UInt16]1)
$bw.Write([UInt16]$sizes.Count)

$offset = 6 + (16 * $sizes.Count)
for ($i = 0; $i -lt $sizes.Count; $i++) {
    $s = $sizes[$i]
    $bytes = $pngs[$i]
    $bw.Write([Byte]$(if ($s -ge 256) { 0 } else { $s }))
    $bw.Write([Byte]$(if ($s -ge 256) { 0 } else { $s }))
    $bw.Write([Byte]0)   # color count
    $bw.Write([Byte]0)   # reserved
    $bw.Write([UInt16]1) # planes
    $bw.Write([UInt16]32)# bpp
    $bw.Write([UInt32]$bytes.Length)
    $bw.Write([UInt32]$offset)
    $offset += $bytes.Length
}
foreach ($bytes in $pngs) {
    $bw.Write($bytes)
}
$bw.Flush()
$bw.Close()
$fs.Close()

Write-Output "Generated icon: $outIco ($((Get-Item $outIco).Length) bytes)"
