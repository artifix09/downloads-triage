; Downloads Triage: the uninstaller's one hook (M9, D71).
;
; Uninstalling offers to put the files in quarantine back in Downloads, and
; does nothing else to the person's files: the tidy-up is not undone, the
; category folders and their files stay, and the journal in
; %LOCALAPPDATA%\Triage is kept. The restore is the engine's own undo
; (`--restore-quarantine`), with its hash checks; nothing here moves a file.
;
; Not asked, and nothing done, when one version replaces another (/UPDATE),
; or on a silent or passive uninstall: no answer means no action.

!macro NSIS_HOOK_PREUNINSTALL
  StrCmp $UpdateMode 1 triage_restore_done
  IfSilent triage_restore_done
  StrCmp $PassiveMode 1 triage_restore_done
  ; Close the app first, so its engine is not running while this one restores.
  !insertmacro CheckIfAppIsRunning "$INSTDIR\${MAINBINARYNAME}.exe" "${PRODUCTNAME}"
  MessageBox MB_YESNO|MB_ICONQUESTION "Put the files in quarantine back in Downloads?$\r$\n$\r$\nFiles the app sorted into folders stay where they are. Nothing is deleted." IDNO triage_restore_done
  nsExec::ExecToLog '"$INSTDIR\engine-runtime\python.exe" -I -m engine.api.server --restore-quarantine --data "$LOCALAPPDATA\Triage"'
  Pop $0
  StrCmp $0 "0" triage_restore_done
  StrCmp $0 "2" 0 triage_restore_failed
  MessageBox MB_OK|MB_ICONINFORMATION "Some files in quarantine were changed or moved since, so they were left in Downloads\_Quarantine."
  Goto triage_restore_done
  triage_restore_failed:
  MessageBox MB_OK|MB_ICONEXCLAMATION "The files in quarantine could not be put back. They are still in Downloads\_Quarantine."
  triage_restore_done:
!macroend
