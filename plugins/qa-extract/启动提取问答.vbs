Option Explicit
' 「提取问答」插件 启动脚本（无黑窗；双击即可）
' 复用 归墟桌面端 里的 Electron 运行时；启动前请确保归墟服务已在本机运行（默认 127.0.0.1:8765）。
Dim fso, sh, base, exe
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh = CreateObject("WScript.Shell")
base = fso.GetParentFolderName(WScript.ScriptFullName)
exe = base & "\..\..\归墟桌面端\node_modules\electron\dist\electron.exe"
If Not fso.FileExists(exe) Then
  MsgBox "没找到 Electron 运行环境：" & vbCrLf & exe & vbCrLf & "请先确认 归墟桌面端\node_modules 已安装（或执行 npm install）。", vbExclamation, "提取问答"
  WScript.Quit 1
End If
On Error Resume Next
sh.Environment("Process").Remove "ELECTRON_RUN_AS_NODE"
sh.Environment("Process").Remove "NODE_PATH"
On Error GoTo 0
sh.CurrentDirectory = base
sh.Run """" & exe & """ .", 1, False
