#define NOMINMAX
#include <windows.h>
#include <lm.h>
#pragma comment(lib,"netapi32.lib")
#include <iostream>
#include <string>
#include <vector>
#include <iomanip>
#include "DMCLIENT.H"
#include "mscsapi.h"
#include "msrtapi.h"
#include "text_cs.h"
#include "text_rt.h"
#include "PWRT_API.H"
#include "USEGENAP.H"
#include "pdecscli.h"
#include "pdertcli.h"
using namespace std;
#include "LocalProject.h"
string quote(const wchar_t* s){
 string out="\"";for(;*s;s++){char b[8];sprintf_s(b,"\\u%04x",unsigned(*s));out+=b;}return out+"\"";
}
int fail(const char* api,CMN_ERRORW e={}){
 cout<<"{\"ok\":false,\"stage\":\""<<api<<"\",\"code\":"<<e.dwError1<<",\"secondary\":"<<e.dwError2<<",\"detail\":"<<quote(e.szErrorText)<<"}";return 0;
}
BOOL notifyCB(DWORD,DWORD,LPBYTE,DWORD,LPVOID){return TRUE;}
struct Session {~Session(){CMN_ERRORW e={};DMDisConnectW(&e);CoUninitialize();}};
struct TL {HANDLE h=nullptr;~TL(){CMN_ERRORW e={};if(h)TLGCloseProjectW(h,&e);TLGCSDisConnectW(&e);}};
struct MS {HANDLE h=nullptr;~MS(){CMN_ERRORW e={};if(h)MSCSCloseProjectW(h,&e);}};
int wmain(int argc,wchar_t** argv){
 SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX|SEM_NOOPENFILEERRORBOX);
 if(argc<4)return 2;
 CoInitializeEx(nullptr,COINIT_APARTMENTTHREADED);CMN_ERRORW e={};
 if(!DMConnectW(L"McpLogging",notifyCB,nullptr,&e))return fail("connect",e);
 Session session;
 static wstring dsn;vector<wstring> paths;DWORD count=0;
 if(!DMEnumOpenedProjectsW(&count,[](LPDM_PROJECT_INFOW p,void* ctx)->BOOL{
  dsn=p->szDSNName;((vector<wstring>*)ctx)->emplace_back(p->szProjectFile);return TRUE;
 },&paths,&e)||paths.size()!=1||_wcsicmp(localProject(paths[0]).c_str(),argv[2]))return fail("project",e);
 wstring mode=argv[1];auto path=paths[0].data();
 wchar_t active[MAX_PATH+1]={};bool running=DMGetRuntimeProjectW(active,_countof(active),&e);
 if((running&&_wcsicmp(localProject(active).c_str(),argv[2]))||(!running&&e.dwError1!=DM_E_NO_RT_PRJ))return fail("runtime",e);
 e={};
#include "library.inl"
 if(mode==L"ack"||mode==L"pending"){
  if(!running)return fail("inactive");
  struct Item {DWORD id;SYSTEMTIME stamp{};int count=0;DWORD state=0;} item{DWORD(_wtoi(argv[3]))};
  DWORD service=0;
  if(!MSRTStartMsgServiceW(&service,[](DWORD what,LPBYTE data,DWORD n,LPVOID ctx)->BOOL{
   if(what==MSG_NOTIFY_MSGENUM&&data){
    auto& r=*(Item*)ctx;auto t=(MSG_RTDATA_STRUCTW*)data;
    for(DWORD i=0;i<n;i++,t++)if(t->dwMsgNr==r.id){
     r.count++;r.stamp=t->stMsgTime;r.state=t->dwMsgState;
    }
   }
   return TRUE;
  },nullptr,0,&item,&e))return fail("service",e);
  struct Stop {DWORD id;~Stop(){CMN_ERRORW z={};MSRTStopMsgServiceW(id,&z);}} stop{service};
  if(!MSRTEnumMsgRTDataW(service,&e))return fail("enumerate",e);
  FILETIME ft{};SystemTimeToFileTime(&item.stamp,&ft);
  wstring key=to_wstring(ft.dwHighDateTime)+L"-"+to_wstring(ft.dwLowDateTime);
  if(mode==L"ack"){
   if(argc!=5||item.count!=1||item.state!=MSG_STATE_COME||key!=argv[4]||key==L"0-0")return fail("changed");
   MSG_RTCREATE_STRUCTW msg{};msg.dwMsgNr=item.id;msg.dwMsgState=MSG_STATE_QUIT;
   if(!MSRTCreateMsgW(service,&msg,&e))return fail("ack",e);
  }
  cout<<"{\"ok\":true,\"count\":"<<item.count<<",\"state\":"<<item.state<<",\"key\":"<<quote(key.c_str())<<"}";
  return 0;
 }
 if(mode==L"history"||mode==L"events"){
  if(!running)return fail("inactive");
  struct Rows{
   int n=0;DWORD id=0;
   void stamp(SYSTEMTIME a){
    if(n++)cout<<",";
    char buf[48];sprintf_s(buf,"%04u-%02u-%02uT%02u:%02u:%02u.%03u",a.wYear,a.wMonth,a.wDay,a.wHour,a.wMinute,a.wSecond,a.wMilliseconds);
    cout<<"{\"time\":\""<<buf<<"\"";
   }
  } rows;
  if(mode==L"history"){
   if(argc!=6||!TLGConnectW(nullptr,&e))return fail("tlg_rt",e);
   FILETIME f;SYSTEMTIME from,to;GetLocalTime(&to);SystemTimeToFileTime(&to,&f);
   ULARGE_INTEGER u;u.LowPart=f.dwLowDateTime;u.HighPart=f.dwHighDateTime;u.QuadPart-=10000000ULL*_wtoi(argv[5]);
   f.dwLowDateTime=u.LowPart;f.dwHighDateTime=u.HighPart;FileTimeToSystemTime(&f,&from);
   cout<<"{\"rows\":[";
   BOOL ok=TLGGetArchivDataW(argv[3],argv[4],from,to,[](PTLG_GETARCHIVDATAW t,PVOID p)->BOOL{
    auto& r=*(Rows*)p;if(r.n>=2000)return FALSE;r.stamp(t->stTime);
    cout<<",\"flags\":"<<t->dwFlags<<",\"value\":";
    if(isfinite(t->doValue))cout<<setprecision(17)<<t->doValue;else cout<<"null";cout<<"}";return TRUE;
   },&rows,0,&e);
   CMN_ERRORW z={};TLGDisconnectW(&z);
   cout<<"],\"ok\":"<<(ok?"true":"false")<<",\"code\":"<<e.dwError1<<"}";
  }else{
   DWORD service=0;rows.id=_wtoi(argv[3]);
   if(!MSRTStartMsgServiceW(&service,[](DWORD what,LPBYTE data,DWORD n,LPVOID ctx)->BOOL{
    if(what==MSG_NOTIFY_ARCHIVENUM&&data){
     auto& r=*(Rows*)ctx;auto t=(MSG_RTARCHIV_STRUCTW*)data;
     for(DWORD i=0;i<n;i++,t++)if(!r.id||r.id==t->dwMsgNr){
      r.stamp(t->stMsgTime);cout<<",\"id\":"<<t->dwMsgNr<<",\"state\":"<<t->dwMsgState<<",\"diff\":"<<t->dwTimeDiff<<"}";
     }
    }
    return TRUE;
   },nullptr,0,&rows,&e))return fail("ms_rt",e);
   cout<<"{\"rows\":[";
   BOOL ok=MSRTEnumArchivDataW(service,FALSE,1000,1,&e);
   CMN_ERRORW z={};MSRTStopMsgServiceW(service,&z);
   cout<<"],\"ok\":"<<(ok?"true":"false")<<",\"code\":"<<e.dwError1<<"}";
  }
  return 0;
 }
 if(running)return fail("stop runtime");
 if(mode.find(L"archive")==0||mode.find(L"tag")==0){
  if(!TLGCSConnectW(nullptr,&e))return fail("tlg_connect",e);
  TL a;
  if(!TLGOpenProjectW(&a.h,path,nullptr,&e))return fail("tlg_open",e);
  if(mode.find(L"archive")==0){
   PDE_ARCHIV_STR6W arc{};
   int children=0;
   if(mode==L"archive_delete"||mode==L"archive_get"){
    if(!TLGReadArchiv6W(a.h,argv[3],&arc,&e))return fail("archive_read",e);
    if(!TLGEnumVariablesW(a.h,argv[3],[](LPWSTR,void* p)->BOOL{(*(int*)p)++;return TRUE;},&children,&e)&&e.dwError1!=268435464)return fail("children",e);e={};
    if(mode==L"archive_delete"){
     if(children)return fail("not_empty");
     if(!TLGDeleteArchivW(a.h,argv[3],&e)||!TLGSaveProjectW(a.h,&e))return fail("archive_delete",e);
     cout<<"{\"ok\":true}";return 0;
    }
   }
   if(mode==L"archive_edit"&&argc==6){
    if(!TLGReadArchiv6W(a.h,argv[3],&arc,&e))return fail("archive_read",e);
    wcscpy_s(arc.szComment,argv[4]);arc.dwRecordSize=_wtoi(argv[5]);
    if(!TLGWriteArchiv6W(a.h,argv[3],&arc,&e)||!TLGSaveProjectW(a.h,&e))return fail("archive_edit",e);
   }
   if(mode==L"archive"){
    wcscpy_s(arc.szName,argv[3]);arc.dwTyp=PDE_ARCHIV_TYP_PROCESS;
    arc.dwRecordTyp=PDE_RECORD_TYP_CIRCULAR;arc.dwStorage=PDE_STORAGE_HD;arc.dwRecordSize=10000;
    if(!TLGCreateArchiv6W(a.h,&arc,&e))return fail("archive",e);
    if(!TLGSaveProjectW(a.h,&e))return fail("save",e);
   }
   if(!TLGReadArchiv6W(a.h,argv[3],&arc,&e))return fail("archive_read",e);
   cout<<"{\"ok\":true,\"name\":"<<quote(arc.szName)<<",\"type\":"<<arc.dwTyp<<",\"storage\":"<<arc.dwStorage<<",\"comment\":"<<quote(arc.szComment)<<",\"records\":"<<arc.dwRecordSize<<",\"children\":"<<children<<"}";
  }else{
   if(argc<5)return 2;
   TLG_VAR_STR6W t{};
   if(mode==L"tag_delete"){
    if(!TLGDeleteVariableW(a.h,argv[3],argv[4],&e)||!TLGSaveProjectW(a.h,&e))return fail("tag_delete",e);
    cout<<"{\"ok\":true}";return 0;
   }
   if(mode==L"tag_edit"&&argc==8){
    if(!TLGReadVariable6W(a.h,argv[3],argv[4],&t,&e))return fail("tag_read",e);
    wcscpy_s(t.szProcName,argv[5]);wcscpy_s(t.szRecordCycle,argv[6]);wcscpy_s(t.szArchivCycle,argv[6]);t.dwMultiple=_wtoi(argv[7]);
    if(!TLGWriteVariable6W(a.h,argv[3],argv[4],&t,&e)||!TLGSaveProjectW(a.h,&e))return fail("tag_edit",e);
   }
   if(mode==L"tag"&&argc==8){
    wcscpy_s(t.szVarName,argv[4]);wcscpy_s(t.szProcName,argv[5]);
    wcscpy_s(t.szRecordCycle,argv[6]);wcscpy_s(t.szArchivCycle,argv[6]);
    t.dwVarType=PDE_VAR_TYP_ANALOG;t.dwArchivStyle=PDE_STY_CYCLIC_CON;t.dwSupply=PDE_SUPPLY_BY_SYSTEM;
    t.dwMultiple=_wtoi(argv[7]);t.dwArchivTrigger=PDE_TRIG_ALLWAYS;t.dwValProcess=PDE_VAL_ACTUAL;
    if(!TLGCreateVariable6W(a.h,argv[3],&t,&e))return fail("tag",e);
    if(!TLGSaveProjectW(a.h,&e))return fail("save_tag",e);
   }
   if(!TLGReadVariable6W(a.h,argv[3],argv[4],&t,&e))return fail("tag_read",e);
   cout<<"{\"ok\":true,\"name\":"<<quote(t.szVarName)<<",\"source\":"<<quote(t.szProcName)<<",\"cycle\":"<<quote(t.szArchivCycle)<<",\"multiple\":"<<t.dwMultiple<<"}";
  }
 }else if(mode.find(L"alarm")==0){
  MS a;if(!MSCSOpenProjectW(&a.h,path,&e))return fail("ms_open",e);
  if(mode==L"alarm_conflict"&&argc==6){
   struct Test{LPCWSTR name;int bit;DWORD id,other=0;} test{argv[4],_wtoi(argv[5]),DWORD(_wtoi(argv[3]))};
   if(!MSCSEnumSingleMessageExW(a.h,[](LPBYTE buf,DWORD n,LPVOID ctx)->BOOL{
    auto &v=*(Test*)ctx;auto t=(MSG_CSSINGLE_MESSAGE_EXW*)buf;
    for(DWORD i=0;i<n;i++,t++)if(t->dwMsgNr!=v.id&&t->wMsgBit==v.bit&&!_wcsicmp(t->MsgVar.szVarName,v.name))v.other=t->dwMsgNr;
    return TRUE;
   },&test,&e))return fail("alarm_enum",e);
   cout<<"{\"ok\":true,\"conflict\":"<<test.other<<"}";return 0;
  }
  MSG_CSSINGLE_MESSAGE_EXW m{};m.dwMsgNr=_wtoi(argv[3]);
  if(mode==L"alarm_edit"||mode==L"alarm_delete"){
   if(!MSCSGetSingleMessageDataW(a.h,&m,&e))return fail("alarm_get",e);
   if(mode==L"alarm_delete"){
    m.dwFlags=MSG_GENERIC_DELETE;
    if(!MSCSGenSingleMessageExW(a.h,&m,&e))return fail("alarm_delete",e);
    cout<<"{\"ok\":true}";return 0;
   }
  }
  if((mode==L"alarm"||mode==L"alarm_edit")&&argc==9){
   m.dwFlags=mode==L"alarm"?MSG_GENERIC_APPEND:MSG_GENERIC_OVERWRITE;
   if(mode==L"alarm")m.dwStatus=MSG_PARAMS_ARCHIV;
   m.wClass=_wtoi(argv[4]);m.wTyp=_wtoi(argv[5]);m.wMsgBit=_wtoi(argv[7]);
   if(wcscmp(m.szText[0],argv[8]))m.dwTextID[0]=0;m.MsgVar.wMode=MSG_CS_VARNAME_SET;wcscpy_s(m.MsgVar.szVarName,argv[6]);wcscpy_s(m.szText[0],argv[8]);
   if(!MSCSGenSingleMessageExW(a.h,&m,&e))return fail("alarm",e);
  }
  m={};m.dwMsgNr=_wtoi(argv[3]);
  if(!MSCSGetSingleMessageDataW(a.h,&m,&e))return fail("alarm_get",e);
  cout<<"{\"ok\":true,\"id\":"<<m.dwMsgNr<<",\"source\":"<<quote(m.MsgVar.szVarName)<<",\"bit\":"<<m.wMsgBit<<",\"classId\":"<<m.wClass<<",\"typeId\":"<<m.wTyp<<",\"text\":"<<quote(m.szText[0])<<",\"status\":"<<m.dwStatus<<"}";
 }else return fail("mode");
 return 0;
}
