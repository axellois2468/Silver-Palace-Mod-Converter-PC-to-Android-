#include <windows.h>
#include <wchar.h>
int WINAPI wWinMain(HINSTANCE h, HINSTANCE p, PWSTR a, int n) {
  static wchar_t dir[32768], cmd[70000];
  GetModuleFileNameW(NULL, dir, 32768); *wcsrchr(dir, L'\\') = 0;
  _snwprintf(cmd, 69999, L"\"%ls\\python\\pythonw.exe\" -E -s -X utf8 \"%ls\\app\\gui.py\"", dir, dir);
  STARTUPINFOW si = { sizeof si }; PROCESS_INFORMATION pi;
  if (!CreateProcessW(NULL, cmd, NULL, NULL, FALSE, 0, NULL, dir, &si, &pi))
    MessageBoxW(NULL, L"Could not start. Extract the whole folder before running.", L"Silver Palace Converter", MB_ICONERROR);
  return 0;
}
