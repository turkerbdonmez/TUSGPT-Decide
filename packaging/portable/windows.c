/* Tiny Unicode GUI entrypoint. It launches our isolated interpreter without a shell. */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>
static WCHAR root[32768], exe[32768], cmd[32768];
static int msg(const WCHAR *text){
    MessageBoxW(NULL,text,L"TUSGPT-Decide",MB_ICONERROR|MB_OK);
    return 1;
}
int WINAPI wWinMain(HINSTANCE app,HINSTANCE prev,LPWSTR args,int show){
    DWORD n=GetModuleFileNameW(NULL,root,32768);
    if(!n || n>16000) return msg(L"Uygulamanın konumu okunamadı.");
    WCHAR *end=wcsrchr(root,L'\\');
    if (!end) return 1;
    *end=L'\0';
    if(!SetCurrentDirectoryW(root)) return msg(L"Uygulama dizini açılamadı.");
    if(!SetEnvironmentVariableW(L"TUSGPT_APP_ROOT",root)) return 1;
    SetEnvironmentVariableW(L"PYTHONHOME",NULL);
    SetEnvironmentVariableW(L"PYTHONPATH",NULL);
    SetEnvironmentVariableW(L"PYTHONNOUSERSITE",L"1");
    SetEnvironmentVariableW(L"PYTHONUTF8",L"1");
    SetEnvironmentVariableW(L"PYTHONDONTWRITEBYTECODE",L"1");
    wcscpy(exe,root); wcscat(exe,L"\\python\\pythonw.exe");
    wcscpy(cmd,L"\"");wcscat(cmd,exe);
    wcscat(cmd,L"\" -I -B -X utf8 \"src\\bootstrap.py\"");
    if (GetFileAttributesW(L"src\\bootstrap.py")==INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(L"src\\app.py")==INVALID_FILE_ATTRIBUTES ||
        GetFileAttributesW(exe)==INVALID_FILE_ATTRIBUTES)
        return msg(L"Uygulama dosyaları eksik. ZIP dosyasının tümünü bir klasöre çıkarın.");
    STARTUPINFOW si={0}; PROCESS_INFORMATION pi={0};si.cb=sizeof(si);
    if(!CreateProcessW(exe,cmd,NULL,NULL,FALSE,0,NULL,root,&si,&pi))
        return msg(L"Başlatılamadı. ZIP dosyasının tümünü bir klasöre çıkarın ve Microsoft Visual C++ x64 bileşenlerini denetleyin.");
    CloseHandle(pi.hThread);
    CloseHandle(pi.hProcess);
    return 0;
}
