Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
pastaAtual = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = pastaAtual
WshShell.Run "pythonw voz.py", 0, False
