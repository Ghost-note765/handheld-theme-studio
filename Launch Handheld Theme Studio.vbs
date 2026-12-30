' Silent double-click launcher for Windows (no lingering CMD window)
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
dir = fso.GetParentFolderName(WScript.ScriptFullName)
bat = """" & dir & "\Launch Handheld Theme Studio.bat"""
sh.Run "cmd.exe /c " & bat, 0, False
