"""Writes version_info.txt for PyInstaller (--version-file), so Trailmark.exe carries a name, publisher and
version in its properties. Usage: python version_info.py 0.4.1"""
import sys

v = (sys.argv[1] if len(sys.argv) > 1 else "0.0.0").lstrip("v")
nums = tuple((list(map(int, v.split("-")[0].split(".")[:3])) + [0, 0, 0])[:3]) + (0,)
fields = {"CompanyName": "Trailmark", "FileDescription": "Trailmark recorder", "FileVersion": v,
          "InternalName": "Trailmark", "OriginalFilename": "Trailmark.exe", "ProductName": "Trailmark",
          "ProductVersion": v, "LegalCopyright": "Trailmark contributors"}
strings = ",\n".join(f"          StringStruct('{k}', '{val}')" for k, val in fields.items())
open("version_info.txt", "w", encoding="utf-8").write(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={nums}, prodvers={nums}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0),
  kids=[
    StringFileInfo([StringTable('040904B0', [
{strings}])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""")
