#include <windows.h>
#include <iostream>
#include <string>
#include <fstream>
#include <ctime>
#include "CAPIGSC.H"
#include "ap_def.h"
struct CStringA; struct CStringW;
#include "apgenapi.h"
using namespace std;
string quote(const wchar_t* s){
 string out="\"";
 for(;s && *s;s++){char b[8];sprintf_s(b,"\\u%04x",unsigned(*s));out+=b;}
 return out+"\"";
}
CMN_ERRORW e{};
int fail(const char* stage){
 cout<<"{\"ok\":false,\"stage\":\""<<stage<<"\",\"code\":"<<e.dwError1<<",\"message\":"<<quote(e.szErrorText)<<"}";
 return 1;
}
#include "vbcheck.h"
#include "xref.h"
LPVOID mem(size_t n){return calloc(1,n);}
BOOL notifyCB(DWORD,DWORD,LPBYTE,DWORD,LPVOID){return TRUE;}
BOOL apCB(DWORD,DWORD,DWORD,LPVOID,DWORD,DWORD,LPVOID){return TRUE;}
struct Session{bool ap=false;~Session(){CMN_ERRORW err{}; if(ap) APDisconnectW(apCB,nullptr,nullptr,&err);DMDisConnectW(&err);}};
#include "LocalProject.h"
BOOL projCB(LPDM_PROJECT_INFOW p,void* ctx){*(wstring*)ctx=p->szProjectFile;return TRUE;}
// Message-only endpoint for the compiler's WM_COPYDATA diagnostics.
string messages;
LRESULT CALLBACK receive(HWND h,UINT m,WPARAM w,LPARAM l){
 if(m==WM_COPYDATA && l){
  auto data=(COPYDATASTRUCT*)l;
  if(data->dwData==0 && data->lpData && data->cbData==sizeof(COMPILEMESSAGEW) && messages.size()<32000){
   auto rec=*(COMPILEMESSAGEW*)data->lpData;
   rec.text[127]=0;
   if(!messages.empty())messages+=",";
   messages+="{\"line\":"+to_string(rec.line)+",\"text\":"+quote(rec.text)+"}";
   return TRUE;
  }
 }
 return DefWindowProcW(h,m,w,l);
}
string dumpTriggers(LPACTION stream,HMODULE ap){
 auto get=(decltype(&AP_GEN_GetAllocTriggerW))GetProcAddress(ap,"AP_GEN_GetAllocTriggerW");
 auto release=(decltype(&AP_GEN_FreeTriggerW))GetProcAddress(ap,"AP_GEN_FreeTriggerW");
 if(!get||!release)return "null";
 LPTRIGGERW tr=nullptr;DWORD n=0;CMN_ERRORW er{};
 BOOL ok=get(stream,0,&n,&tr,&er);
 if(!ok&&n==0&&er.dwError1==0)return "[]";
 if(!ok||n>100||(!tr&&n))return "null";
 string result="[";
 for(DWORD i=0;i<n;++i){
  auto& t=tr[i];
  if(i)result+=",";
  result+="{\"name\":"+quote(t.psz_TriggerName);
  if(t.dwTriggerType==AP_TRIG_VAR||t.dwTriggerType==AP_TRIG_TIMER){
   result+=",\"type\":"+to_string(t.dwTriggerType)+",\"cycle\":"+to_string(t.dwCycle)+",\"tag\":"+quote(t.lpTriggerVar?t.lpTriggerVar->szName:L"")+",\"cycleType\":"+to_string(t.dwCycleType)+"}";
  }else{
   if(t.dwTriggerType!=AP_TRIG_UNKNOWN||!t.lpvTrigger||t.dwUserTriggerSize!=sizeof(PAS_TRIGGER_TIME))return "null";
   auto pt=(PAS_TRIGGER_TIME*)t.lpvTrigger;
   auto tm=pt->mtPASDateTime;
   DWORD code=pt->dwPASTriggerType;
   DWORD logical=(code>=15&&code<=19)?64u<<(code-15):code;
   result+=",\"type\":"+to_string(logical)+",\"hour\":"+to_string(tm.wHour)+",\"minute\":"+to_string(tm.wMinute)+",\"second\":"+to_string(tm.wSecond)+",\"day\":"+to_string(logical==256?tm.wDayOfWeek:0);
   if(code==12||code==18||code==19)result+=",\"dayOfMonth\":"+to_string(tm.wDay);
   if(code==12||code==19)result+=",\"month\":"+to_string(tm.wMonth);
   if(code==12)result+=",\"year\":"+to_string(tm.wYear);
   result+="}";
  }
 }
 if(tr)release(n,&tr,&er);
 return result+"]";
}

int wmain(int argc,wchar_t**v){
 if(argc<8)return 2;
 SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
 CoInitialize(nullptr);
 wstring client=L"MCP_GSC_"+to_wstring(GetCurrentProcessId());
 if(!DMConnectW(client.data(),notifyCB,nullptr,&e))return fail("connect");
 Session session;
 if(wstring(v[2])==L"xref")return inspectVb(v[6]);

 if(wstring(v[2])!=L"vb"&&!APConnectW(client.data(),apCB,nullptr,nullptr,&e))return fail("APConnect");
 session.ap=wstring(v[2])!=L"vb";
 auto lib=LoadLibraryW((wstring(v[1])+L"\\GSCGEN.dll").c_str());
 if(!lib)return fail("load");
 #define API(f) auto f##Ptr=reinterpret_cast<decltype(&f)>(GetProcAddress(lib,#f)); if(!f##Ptr)return fail(#f)
 API(GSCGenGetActionStreamW); API(GSCGenGetSourceCodeW); API(GSCGenInsertSourceCodeW);
 API(GSCGenCompile2W); API(GSCGenInsertFunctionW); API(GSCGenCreateActionW);
 wstring mode=v[2],dir=wstring(v[4])+L"\\",file=v[5],path=dir+file;
 DWORD type=file.size()>=4 && !_wcsicmp(file.c_str()+file.size()-4,L".pas")?GSC_AP_GSC:GSC_AP_PFCT;
 DWORD count=0;wstring project;
 if(!DMEnumOpenedProjectsW(&count,projCB,&project,&e)||count!=1||_wcsicmp(localProject(project).c_str(),v[3]))return fail("activeProject");
 if(mode==L"headers"){
  API(GSCGenHeaderFileW);
  wstring glob=wstring(v[1])+L"\\..\\aplib\\";
  wchar_t title[]=L"MCP";
  GENERATE_HEADER_FILESW h{v[3],glob.data(),dir.data(),CMHF_AP_PBIB,FALSE,title};
  if(!GSCGenHeaderFileWPtr(&h,nullptr,&e) && e.dwError1!=1)return fail("headers");
  cout<<"{\"ok\":true}";return 0;
 }
 HMODULE ap=LoadLibraryW((wstring(v[1])+L"\\ap_gen.dll").c_str());
 LPACTION stream=nullptr;
 if(mode==L"read"||wstring(v[7])!=L"-"){
  GET_ACTION_STREAMW req{mode==L"read"?path.data():v[7],type};
  stream=GSCGenGetActionStreamWPtr(&req,mem,&e);
  if(!stream)return fail("open");
  auto code=GSCGenGetSourceCodeWPtr(stream,mem,&e);
  if(!code)return fail("source");
  if(mode==L"read"){cout<<"{\"ok\":true,\"source\":"<<quote(code)<<",\"triggers\":"<<(type==GSC_AP_GSC?dumpTriggers(stream,ap):"[]")<<"}";return 0;}
 }
 ifstream in(v[6],ios::binary);
 if(!in)return fail("input");
 string bytes((istreambuf_iterator<char>(in)),{});in.close();
 wstring text(bytes.size(),0);
 int len=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,bytes.data(),(int)bytes.size(),text.data(),(int)text.size());
 if(!len)return fail("UTF8");
 text.resize(len);
 if(mode==L"vb")return checkVB(text);
 INSERT_SOURCE_CODEW insert{stream,text.data()};
 stream=GSCGenInsertSourceCodeWPtr(&insert,mem,&e);
 if(!stream)return fail("insert");

 GENERATE_COMPILEW comp{v[3],stream};
 unsigned long errors=ULONG_MAX,warnings=ULONG_MAX,size=0;
 WNDCLASSW wc{};wc.lpfnWndProc=receive;wc.hInstance=GetModuleHandleW(nullptr);wc.lpszClassName=L"McpGscLog";
 RegisterClassW(&wc);
 HWND log=CreateWindowW(wc.lpszClassName,L"",0,0,0,0,0,HWND_MESSAGE,nullptr,wc.hInstance,nullptr);
 stream=GSCGenCompile2WPtr(&comp,log,&errors,&warnings,&size,mem,&e);
 if(log)DestroyWindow(log);
 if(errors==ULONG_MAX||warnings==ULONG_MAX)return fail("unconfirmed");
 if(!stream||errors||!size){cout<<"{\"ok\":false,\"stage\":\"compile\",\"errors\":"<<errors<<",\"warnings\":"<<warnings<<",\"diagnostics\":["<<messages<<"],\"code\":"<<e.dwError1<<",\"message\":"<<quote(errors?L"Compilation failed":e.szErrorText)<<"}";return 1;}
 if(argc>8){
  if(type!=GSC_AP_GSC||wstring(v[8])!=L"replace15"||(argc-9)%9!=0)return fail("triggerArguments");
  API(GSCGenDeleteAllTriggerW);
  API(GSCGenAddTriggerW);
  if(wstring(v[7])!=L"-"){
   stream=GSCGenDeleteAllTriggerWPtr(stream,mem,&e);
   if(!stream)return fail("clearTriggers");
  }
  for(int i=9;i<argc;i+=9){
   int kind=_wtoi(v[i+1]);
   if(kind==AP_TRIG_VAR||kind==AP_TRIG_TIMER){
    auto add=(decltype(&AP_GEN_AddTriggerW))GetProcAddress(ap,"AP_GEN_AddTriggerW");
    if(!add)return fail("AP_GEN_AddTriggerW");
    DM_VARKEYW var{};var.dwKeyType=DM_VARKEY_NAME;
    if(wcslen(v[i+3])>=_countof(var.szName))return fail("tagLength");
    wcscpy_s(var.szName,v[i+3]);
    TRIGGERW info{};info.psz_TriggerName=v[i];info.dwTriggerType=kind;
    info.dwCycleType=_wtoi(v[i+4]);info.dwCycle=_wtoi(v[i+2]);
    if(kind==AP_TRIG_VAR)info.lpTriggerVar=&var;
    LPACTION updated=nullptr;DWORD bytes=0;
    if(!add(stream,&updated,&bytes,1,&info,&e)||!updated||!bytes)return fail("AP_GEN_AddTriggerW");
    stream=updated;
    continue;
   }
   SYSTEMTIME st{};
   st.wHour=_wtoi(v[i+2]);st.wMinute=_wtoi(v[i+3]);st.wSecond=_wtoi(v[i+4]);st.wDayOfWeek=_wtoi(v[i+5]);
   st.wYear=_wtoi(v[i+6]);st.wMonth=_wtoi(v[i+7]);st.wDay=_wtoi(v[i+8]);
   GSC_TRIGGERW gt{stream,v[i],(DWORD)_wtoi(v[i+1]),&st};
   stream=GSCGenAddTriggerWPtr(&gt,mem,&e);
   if(!stream)return fail("addTrigger");
  }
 }
 if(mode==L"write"){
  if(type==GSC_AP_PFCT){
   INSERT_FUNCTIONW f{stream,dir.data(),dir.data(),file.data(),type};
   if(!GSCGenInsertFunctionWPtr(&f,&e))return fail("function");
  }else{
   wchar_t empty[]=L"";
   INSERT_ACTIONW a{stream,dir.data(),file.data(),0,empty};
   if(!GSCGenCreateActionWPtr(&a,&e))return fail("action");
  }
 }
 cout<<"{\"ok\":true,\"errors\":"<<errors<<",\"warnings\":"<<warnings<<",\"streamBytes\":"<<size<<",\"diagnostics\":["<<messages<<"]}";
}
