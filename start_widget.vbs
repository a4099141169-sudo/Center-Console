Option Explicit

Dim fso, shell, scriptDir, mainPy, pythonwPath, cmd
Dim venvPyw, uvPyw, storePyw
Set fso = CreateObject("Scripting.FileSystemObject")
Set shell = CreateObject("WScript.Shell")

scriptDir = fso.GetParentFolderName(WScript.ScriptFullName)
mainPy = fso.BuildPath(scriptDir, "main.py")

venvPyw = fso.BuildPath(scriptDir, ".venv\Scripts\pythonw.exe")
uvPyw = shell.ExpandEnvironmentStrings("%APPDATA%\uv\python\cpython-3.12.14-windows-x86_64-none\pythonw.exe")
storePyw = shell.ExpandEnvironmentStrings("%LOCALAPPDATA%\Microsoft\WindowsApps\pythonw.exe")

If fso.FileExists(venvPyw) Then
    pythonwPath = venvPyw
ElseIf fso.FileExists(uvPyw) Then
    pythonwPath = uvPyw
ElseIf fso.FileExists(storePyw) Then
    pythonwPath = storePyw
Else
    pythonwPath = "pythonw.exe"
End If

shell.CurrentDirectory = scriptDir
cmd = """" & pythonwPath & """ """ & mainPy & """"

On Error Resume Next
shell.Run cmd, 0, False
If Err.Number <> 0 Then
    MsgBox "Center Console failed to start: " & Err.Description & vbCrLf & "Path: " & pythonwPath, vbCritical, "Center Console"
End If
On Error GoTo 0
