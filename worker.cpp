#define NOMINMAX
#include <windows.h>
#include <lm.h>
#pragma comment(lib,"netapi32.lib")
#include <iostream>
#include <string>
#include <vector>
#include "DMCLIENT.H"
#include "PDLCSAPI.H"

using namespace std;
string quote(const wchar_t* s) {
    string out="\"";
    for(;*s;s++){
        char b[8]; sprintf_s(b,"\\u%04x",unsigned(*s));out+=b;
    }
    return out+"\"";
}
struct Result {
    vector<wstring> projects;
    vector<string> rows;
    wstring filter;
    unsigned offset=0,total=0;
    void add(const wchar_t* name,DWORD id=0){
        if(!filter.empty() && FindStringOrdinal(FIND_FROMSTART,name,-1,filter.c_str(),-1,TRUE)<0)return;
        if(total++>=offset && rows.size()<100)
            rows.push_back("{\"name\":"+quote(name)+",\"id\":"+to_string(id)+"}");
    }
    void print(){
        cout<<"{\"ok\":true,\"total\":"<<total<<",\"items\":[";
        bool sep=false;
        for(auto &v:rows){if(sep)cout<<",";cout<<v;sep=true;}
        cout<<"]}";
    }
};
// WinCC returns a local project as \\HOST\WinCC_Project_name\name.mcp.
// Ask the local server for the actual share path. Never query a remote host.
#include "LocalProject.h"
BOOL projectCB(LPDM_PROJECT_INFOW p,void* ctx){
    auto &r=*(Result*)ctx;
    r.projects.emplace_back(p->szProjectFile);
    r.add(localProject(p->szProjectFile).c_str());return TRUE;
}
BOOL tagCB(LPDM_VARKEYW p,void* ctx){
    ((Result*)ctx)->add(p->szName,p->dwID);return TRUE;
}
BOOL CALLBACK objectCB(LPOBJECT_INFO_STRUCTW p,void* ctx){
    ((Result*)ctx)->add(p->szObjectName);return TRUE;
}
int fail(const char* api,CMN_ERRORW e={}){
    cout<<"{\"ok\":false,\"stage\":\""<<api<<"\",\"code\":"<<e.dwError1<<",\"secondary\":"<<e.dwError2<<",\"detail\":"<<quote(e.szErrorText)<<"}";
    return 0;
}
BOOL notifyCB(DWORD,DWORD,LPBYTE,DWORD,LPVOID){return TRUE;}
struct Apartment { HRESULT hr=CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED); ~Apartment(){if(SUCCEEDED(hr))CoUninitialize();} };
struct Session {
    ~Session(){CMN_ERRORW e={};DMDisConnectW(&e);}
};
#include "designer.inl"
int wmain(int argc,wchar_t** argv){
    SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX|SEM_NOOPENFILEERRORBOX);
    if(argc<2)return 2;
    wstring mode=argv[1];
    if(mode==L"probe"){
        cout<<"{\"ok\":true,\"sdk\":"<<ODK_TARGET<<",\"bits\":"<<sizeof(void*)*8<<",\"osCode\":"<<DMGetOSVersionW()
            <<",\"keyBytes\":"<<sizeof(DM_VARKEYW)<<",\"objectBytes\":"<<sizeof(OBJECT_INFO_STRUCTW)<<"}";
        return 0;
    }
    Apartment apartment;
    if(mode==L"designer" && argc==6)return designer(argv[4],wcstoul(argv[5],nullptr,10));
    CMN_ERRORW err={};
    wstring client=L"WinCC_MCP";
    if(!DMConnectW(client.c_str(),notifyCB,nullptr,&err))return fail("DMConnectW",err);
    Session session;
    DWORD count=0;
    Result projects;
    bool listed=DMEnumOpenedProjectsW(&count,projectCB,&projects,&err)!=0;
    if(argc==6 && (mode==L"create"||mode==L"open")){
        if(!listed && err.dwError1!=30)return fail("DMEnumOpenedProjectsW",err);
        if(!projects.projects.empty())return fail("another_project_open");
        if(wcslen(argv[2])>=MAX_PATH)return fail("path_too_long");
        err={};
        if(mode==L"create"){
            if(GetFileAttributesW(argv[2])!=INVALID_FILE_ATTRIBUTES)return fail("exists");
            MCP_NEWPROJECT_DATAW data={};
            data.dwFlags=MCP_NPRO_FLAG_CREATE;
            wcscpy_s(data.szProjectFile,argv[2]);
            SYSTEMTIME now{};
            GetLocalTime(&now);
            swprintf_s(data.szCreationDate,L"%04d-%02d-%02d %02d:%02d:%02d",
                now.wYear,now.wMonth,now.wDay,now.wHour,now.wMinute,now.wSecond);
            wcscpy_s(data.szLastMod,data.szCreationDate);
            wcscpy_s(data.szProducer,L"WinCC.Mcp");
            wcscpy_s(data.szEditor,L"WinCC.Mcp");
            wcscpy_s(data.szVersion,L"1.0");
            if(!GAPICreateNewProjectW(&data,&err))return fail("GAPICreateNewProjectW",err);
        }else if(!DMOpenProjectDocW(argv[2],&err))return fail("DMOpenProjectDocW",err);
        cout<<"{\"ok\":true,\"project\":"<<quote(argv[2])<<"}";
        return 0;
    }
    if(!listed){
        if(err.dwError1==30 && _wcsicmp(err.szErrorText,L"No project opened")==0){
            if(mode!=L"projects")return fail("project_not_open",err);
            cout<<R"({"ok":true,"total":0,"items":[],"state":"no_open_project","code":30,"detail":"No project opened"})";
            return 0;
        }
        return fail("DMEnumOpenedProjectsW",err);
    }
    if(mode==L"projects"){projects.print();return 0;}
    if(argc!=6)return 2;
    Result result;
    result.filter=argv[4];result.offset=wcstoul(argv[5],nullptr,10);
    for(auto& path:projects.projects){
        if(_wcsicmp(localProject(path).c_str(),argv[2]))continue;
        err={};
        if(mode==L"internal"||mode==L"close_lab"||mode==L"graphics_check"){
            if(projects.projects.size()!=1)return fail("multiple_projects");
            wchar_t active[MAX_PATH+1]={};
            if(DMGetRuntimeProjectW(active,_countof(active),&err) || err.dwError1!=DM_E_NO_RT_PRJ)
                return fail("runtime_or_unknown",err);
            if(mode==L"graphics_check"){
                cout<<"{\"ok\":true}";
                return 0;
            }
            if(mode==L"close_lab"){
                if(!DMExitWinCCExW(DM_SDMODE_WINCC))return fail("DMExitWinCCExW");
                cout<<"{\"ok\":true,\"requested\":true}";
                return 0;
            }
            MCP_NEWVARIABLE_DATAW data={};
            if(path.size()>=_countof(data.szProjectFile)||wcslen(argv[3])>=_countof(data.szVarName))return fail("name_length");
            data.dwFlags=MCP_NVAR_FLAG_CREATE;
            wcscpy_s(data.szProjectFile,path.c_str());
            wcscpy_s(data.szVarName,argv[3]);
            data.Common.dwVarProperty=DM_INTERNAL_VAR;
            wstring type=argv[4];
            if(type==L"bit")data.Common.dwVarType=DM_VARTYPE_BIT;
            else if(type==L"word")data.Common.dwVarType=DM_VARTYPE_WORD;
            else if(type==L"dword")data.Common.dwVarType=DM_VARTYPE_DWORD;
            else if(type==L"float")data.Common.dwVarType=DM_VARTYPE_FLOAT;
            else if(type==L"double")data.Common.dwVarType=DM_VARTYPE_DOUBLE;
            else return fail("unknown_type");
            err={};
            if(!GAPICreateNewVariableW(&data,&err))return fail("GAPICreateNewVariableW",err);
            cout<<"{\"ok\":true,\"created\":"<<quote(argv[3])<<"}";
            return 0;
        }
#include "tag_manager.inl"
        if(mode==L"command_word"){
            DM_VARKEYW key={};
            key.dwKeyType=DM_VARKEY_NAME;
            if(wcslen(argv[3])>=_countof(key.szName))return fail("tag_length");
            wcscpy_s(key.szName,argv[3]);
            bool valid=false;
            if(!DMEnumVarDataW(path.c_str(),&key,1,[](LPDM_VARKEYW k, LPDM_VARIABLE_DATAW d, void* ctx){
                *static_cast<bool*>(ctx)=d && (d->dwFlags & DM_INTERNAL_VAR) && !(d->dwFlags & DM_EXTERNAL_VAR)
                    && !d->szConnection[0] && d->dmTypeRef.dwType==DM_VARTYPE_WORD && d->dmTypeRef.dwSize==2;
                return TRUE;
            },&valid,&err))return fail("read_word",err);
            cout<<(valid?R"({"ok":true})":R"({"ok":false})");
            return 0;
        }
        if(mode==L"tags"){
            if(!DMEnumVariablesW(path.c_str(),nullptr,tagCB,&result,&err))return fail("DMEnumVariablesW",err);
        }else if(mode==L"objects"){
            if(!PDLCSEnumObjListW(path.c_str(),argv[3],objectCB,&result,&err))return fail("PDLCSEnumObjListW",err);
        }else return 2;
        result.print();return 0;
    }
    return fail("project_not_open");
}
