' Silent double-click launcher for Windows (zero console window)
' Prioritizes bundled embedded python\pythonw.exe directly so no CMD/Terminal flashes.
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
pyw = dir & "\python\pythonw.exe"
launcher = dir & "\scripts\launch_windows.py"

If fso.FileExists(pyw) And fso.FileExists(launcher) Then
  sh.CurrentDirectory = dir
  sh.Run """" & pyw & """ """ & launcher & """", 0, False
Else
  bat = """" & dir & "\Launch Shadow Cube.bat"""
  sh.Run "cmd.exe /c " & bat, 0, False
End If
