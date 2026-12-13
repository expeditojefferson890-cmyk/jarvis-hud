Set WshShell = CreateObject("WScript.Shell")
Set fso = CreateObject("Scripting.FileSystemObject")
pastaAtual = fso.GetParentFolderName(WScript.ScriptFullName)
WshShell.CurrentDirectory = pastaAtual
' Inicia a HUD em segundo plano. Para o assistente de terminal, troque por "pythonw voz.py".
WshShell.Run "pythonw hud_jarvis.py", 0, False
