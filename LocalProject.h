#include <lm.h>
#pragma comment(lib,"netapi32.lib")
static wstring localProject(const wstring& path){
    if(path.rfind(L"\\\\",0)!=0)return path;
    wchar_t host[MAX_COMPUTERNAME_LENGTH+1]{};
    DWORD len=_countof(host);
    auto a=path.find(L'\\',2);
    if(a==wstring::npos||!GetComputerNameW(host,&len)||_wcsicmp(host,path.substr(2,a-2).c_str()))return path;
    auto b=path.find(L'\\',a+1);
    if(b==wstring::npos)return path;
    auto share=path.substr(a+1,b-a-1),file=path.substr(b+1);
    if(_wcsnicmp(share.c_str(),L"WinCC_Project_",14)||file.empty()||
       file.find_first_of(L"\\/:")!=wstring::npos||file==L"."||file==L"..")return path;
    LPBYTE buf=nullptr;
    if(NetShareGetInfo(nullptr,share.data(),2,&buf)!=NERR_Success)return path;
    auto info=reinterpret_cast<SHARE_INFO_2*>(buf);
    wstring dir=info->shi2_path?info->shi2_path:L"";
    NetApiBufferFree(buf);
    if(dir.size()<3||dir[1]!=L':'||dir[2]!=L'\\')return path;
    return dir+(dir.back()==L'\\'?L"":L"\\")+file;
}
