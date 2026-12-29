; Installer hooks for TEz (Task 73; Tauri runs these macros in its NSIS script).
;
; A per-user install, so everything goes under HKCU and needs no administrator:
; - `tez` on the user's PATH: only $INSTDIR\bin, which holds tez.exe, so TEz.exe and
;   tez-backend.exe stay off the PATH;
; - "Open with TEz" for PDF, BibTeX and RIS files. TEz is listed in the Open with menu
;   (OpenWithProgids) and never made the default program for them;
; - "Open with TEz" on folders (a library, or a folder of PDFs to import).
; The tez:// link is registered by Tauri itself (deep-link plugin).
; Uninstalling takes all of this away; the library folder is never touched.

!define TEZ_PROGID "TEz.File"
!define TEZ_CLASSES "Software\Classes"

!macro TEZ_PATH_EDIT ACTION
  ; The user's Path is read and written as it is stored: unexpanded (%USERPROFILE%\... stays so)
  ; and with its own value type. Adding inserts ";$INSTDIR\bin" before any trailing ";", and
  ; removing takes out exactly that (or deletes a Path that only ever held it), so uninstalling
  ; gives back the Path as it was, character for character.
  nsExec::Exec `powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "$$d = '$INSTDIR\bin'; $$k = [Microsoft.Win32.Registry]::CurrentUser.CreateSubKey('Environment'); $$kind = 'ExpandString'; if ($$k.GetValueNames() -contains 'Path') { $$kind = $$k.GetValueKind('Path') }; $$p = [string]$$k.GetValue('Path', '', 'DoNotExpandEnvironmentNames'); $$has = ($$p.Split(';') -contains $$d); if ('${ACTION}' -eq 'add') { if ($$has) { exit 0 }; if ($$p -eq '') { $$n = $$d } elseif ($$p.EndsWith(';')) { $$n = $$p.TrimEnd(';') + ';' + $$d + ';' } else { $$n = $$p + ';' + $$d } } else { if (-not $$has) { exit 0 }; if ($$p -eq $$d) { $$k.DeleteValue('Path'); exit 0 } elseif ($$p.StartsWith($$d + ';')) { $$n = $$p.Substring($$d.Length + 1) } else { $$i = $$p.IndexOf(';' + $$d); $$n = $$p.Remove($$i, $$d.Length + 1) } }; $$k.SetValue('Path', $$n, $$kind)"`
  Pop $0
  ; Running programs (Explorer, new terminals) pick up the change: WM_SETTINGCHANGE "Environment".
  SendMessage 0xFFFF 0x001A 0 "STR:Environment" /TIMEOUT=5000
!macroend

!macro TEZ_OPEN_WITH EXT
  WriteRegStr HKCU "${TEZ_CLASSES}\${EXT}\OpenWithProgids" "${TEZ_PROGID}" ""
  WriteRegStr HKCU "${TEZ_CLASSES}\Applications\TEz.exe\SupportedTypes" "${EXT}" ""
!macroend

!macro TEZ_FORGET EXT
  DeleteRegValue HKCU "${TEZ_CLASSES}\${EXT}\OpenWithProgids" "${TEZ_PROGID}"
!macroend

!macro NSIS_HOOK_POSTINSTALL
  !insertmacro TEZ_PATH_EDIT "add"

  WriteRegStr HKCU "${TEZ_CLASSES}\${TEZ_PROGID}" "" "TEz"
  WriteRegStr HKCU "${TEZ_CLASSES}\${TEZ_PROGID}\DefaultIcon" "" "$INSTDIR\TEz.exe,0"
  WriteRegStr HKCU "${TEZ_CLASSES}\${TEZ_PROGID}\shell\open\command" "" '"$INSTDIR\TEz.exe" "%1"'
  WriteRegStr HKCU "${TEZ_CLASSES}\Applications\TEz.exe\shell\open\command" "" '"$INSTDIR\TEz.exe" "%1"'
  !insertmacro TEZ_OPEN_WITH ".pdf"
  !insertmacro TEZ_OPEN_WITH ".bib"
  !insertmacro TEZ_OPEN_WITH ".ris"

  WriteRegStr HKCU "${TEZ_CLASSES}\Directory\shell\TEz" "" "Open with TEz"
  WriteRegStr HKCU "${TEZ_CLASSES}\Directory\shell\TEz" "Icon" "$INSTDIR\TEz.exe,0"
  WriteRegStr HKCU "${TEZ_CLASSES}\Directory\shell\TEz\command" "" '"$INSTDIR\TEz.exe" "%V"'

  ; Explorer picks up the new menu entries without a restart.
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
!macroend

!macro NSIS_HOOK_POSTUNINSTALL
  !insertmacro TEZ_PATH_EDIT "remove"

  !insertmacro TEZ_FORGET ".pdf"
  !insertmacro TEZ_FORGET ".bib"
  !insertmacro TEZ_FORGET ".ris"
  DeleteRegKey HKCU "${TEZ_CLASSES}\${TEZ_PROGID}"
  DeleteRegKey HKCU "${TEZ_CLASSES}\Applications\TEz.exe"
  DeleteRegKey HKCU "${TEZ_CLASSES}\Directory\shell\TEz"

  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
!macroend
