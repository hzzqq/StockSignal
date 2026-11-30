' StockSignal v2 autostart entry (Windows logon, hidden, no console window).
' Installed as a shortcut in the Windows Startup folder:
'   %APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\StockSignal v2 autostart.lnk
' Uninstall: delete that shortcut. This file can stay in the repo harmlessly.
'
' How it works:
'   1. Calls start_frontend_v2.bat with --worker, which SKIPS the visible status
'      window / pause and goes straight to the proven detached launcher.
'   2. scripts/start_v2_detached.py has a single-instance lock + port checks,
'      so re-running at every logon is idempotent (already-running ports are skipped).
'   3. Backend (default 5050) + Vite (default 5173) run with CREATE_NO_WINDOW,
'      independent of any console. All 6 backend schedulers start with the backend.
'
' Moving the project? Edit PROJECT below to the new StockSignal root.
Option Explicit
Dim sh, q, project, bat
project = "E:\project\ks\StockSignal"
bat = project & "\start_frontend_v2.bat"
Set sh = CreateObject("WScript.Shell")
q = Chr(34)
' 0 = hidden window, False = do not wait for the launcher to finish.
sh.Run "cmd.exe /d /c " & q & q & bat & q & " " & q & "--worker" & q, 0, False
