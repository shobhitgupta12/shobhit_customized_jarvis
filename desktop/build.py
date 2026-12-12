"""Rebuild the Windows client from the local Microsoft SDK and .NET Framework."""
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import zlib


HERE = Path(__file__).resolve().parent
OUT = HERE / "bin"
WINDOWS = Path(os.environ["WINDIR"])


def chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))


def glyph(size):
    """Draw the desktop J mark at each taskbar scale, with a transparent border."""
    scan = bytearray()
    scale = 4 if size <= 64 else 2
    for row in range(size):
        scan.append(0)
        for col in range(size):
            colors = []
            for i in range(scale * scale):
                x = (col + (i % scale + 0.5) / scale) * 100 / size - 50
                y = (row + (i // scale + 0.5) / scale) * 100 / size - 50
                r = math.hypot(x, y)
                if r > 49:
                    continue
                if ((-12 < x < 22 and -26 < y < -16) or (7 < x < 17 and -20 < y <= 7)
                        or (y >= 7 and 10 <= math.hypot(x + 3, y - 7) <= 20)):
                    color = (241, 254, 255)
                elif 37 <= r <= 44 and abs(y + x * .38) > 4:
                    color = (58, 225, 248) if y < 0 else (37, 174, 249)
                elif 37 <= r <= 44:
                    color = (255, 255, 255)
                else:
                    color = (8, 19, 36)
                colors.append(color)
            if colors:
                scan.extend(sum(c) // len(colors) for c in zip(*colors))
                scan.append(round(len(colors) * 255 / scale**2))
            else:
                scan.extend(bytes(4))
    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(scan)) + chunk(b"IEND", b"")


def icon():
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    directory = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    data = bytearray()
    for size in sizes:
        image = glyph(size)
        directory.extend(struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image),
                                     6 + 16 * len(sizes) + len(data)))
        data.extend(image)
    (OUT / "JARVIS.ico").write_bytes(directory + data)


def build():
    OUT.mkdir(exist_ok=True)
    office = Path(os.environ["ProgramFiles"]) / "Microsoft Office/root/Office16/ADDINS/Microsoft Power Query for Excel Integrated/bin"
    sdk = Path(os.environ.get("WEBVIEW2_SDK", office))
    files = ["Microsoft.Web.WebView2.WinForms.dll", "Microsoft.Web.WebView2.Core.dll", "WebView2Loader.dll"]
    powershell = WINDOWS / "System32/WindowsPowerShell/v1.0/powershell.exe"
    for name in files:
        source = sdk / name
        if not source.is_file():
            raise FileNotFoundError(source)
        dest = OUT / name
        shutil.copyfile(source, dest)
        subprocess.run([powershell, "-NoProfile", "-NonInteractive", "-Command",
                        "$s=Get-AuthenticodeSignature -LiteralPath $env:JARVIS_DLL; "
                        "if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notlike "
                        "'CN=Microsoft Corporation,*') { exit 1 }"],
                       env=dict(os.environ, JARVIS_DLL=str(dest)), check=True)
    icon()
    compiler = WINDOWS / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/target:winexe", "/platform:x64", "/optimize+",
                    "/codepage:65001", "/win32icon:JARVIS.ico", "/out:JARVIS.exe",
                    "/reference:System.Windows.Forms.dll", "/reference:System.Drawing.dll",
                    *("/reference:" + f for f in files[:2]), str(HERE / "Jarvis.cs"),
                    str(HERE / "FloatingBall.cs")], cwd=OUT, check=True)
    print(OUT / "JARVIS.exe")


if __name__ == "__main__":
    build()
