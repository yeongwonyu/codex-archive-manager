Option Explicit

Dim shell, fileSystem, scriptDirectory, command
Set shell = CreateObject("WScript.Shell")
Set fileSystem = CreateObject("Scripting.FileSystemObject")

scriptDirectory = fileSystem.GetParentFolderName(WScript.ScriptFullName)
command = "pythonw.exe """ & fileSystem.BuildPath(scriptDirectory, "launcher.pyw") & """"

' Window style 0 hides the console. False means the launcher does not wait.
shell.Run command, 0, False
