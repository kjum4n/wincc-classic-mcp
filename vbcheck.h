#include <activscp.h>
// Parse only. The engine never transitions to STARTED or CONNECTED.
class VbSite final:public IActiveScriptSite {
 LONG refs=1;
 public:
 wstring detail;
 ULONG line=0;
 LONG column=0;
 STDMETHODIMP QueryInterface(REFIID iid,void** obj) override {
  if(!obj)return E_POINTER;
  *obj=nullptr;
  if(iid!=__uuidof(IUnknown)&&iid!=__uuidof(IActiveScriptSite))return E_NOINTERFACE;
  *obj=(IActiveScriptSite*)this;AddRef();return S_OK;
 }
 STDMETHODIMP_(ULONG) AddRef()override{return InterlockedIncrement(&refs);}
 STDMETHODIMP_(ULONG) Release()override{return InterlockedDecrement(&refs);}
 STDMETHODIMP GetLCID(LCID* l)override{*l=GetUserDefaultLCID();return S_OK;}
 STDMETHODIMP GetItemInfo(LPCOLESTR,DWORD,IUnknown**,ITypeInfo**)override{return TYPE_E_ELEMENTNOTFOUND;}
 STDMETHODIMP GetDocVersionString(BSTR* s)override{*s=SysAllocString(L"1");return S_OK;}
 STDMETHODIMP OnScriptTerminate(const VARIANT*,const EXCEPINFO*)override{return S_OK;}
 STDMETHODIMP OnStateChange(SCRIPTSTATE)override{return S_OK;}
 STDMETHODIMP OnEnterScript()override{return S_OK;}
 STDMETHODIMP OnLeaveScript()override{return S_OK;}
 STDMETHODIMP OnScriptError(IActiveScriptError* error)override{
  DWORD ctx=0;EXCEPINFO info{};
  error->GetSourcePosition(&ctx,&line,&column);
  error->GetExceptionInfo(&info);
  if(info.bstrDescription)detail=info.bstrDescription;
  SysFreeString(info.bstrDescription);SysFreeString(info.bstrSource);SysFreeString(info.bstrHelpFile);
  return S_OK;
 }
};
int checkVB(const wstring& text){
 VbSite site;CLSID cls{};
 IActiveScript *engine=nullptr;IActiveScriptParse* parse=nullptr;
 if(FAILED(CLSIDFromProgID(L"VBScript",&cls))||FAILED(CoCreateInstance(cls,nullptr,CLSCTX_INPROC_SERVER,__uuidof(IActiveScript),(void**)&engine))||
 FAILED(engine->SetScriptSite(&site))||FAILED(engine->QueryInterface(__uuidof(IActiveScriptParse),(void**)&parse))||FAILED(parse->InitNew()))return fail("VBScript unavailable");
 EXCEPINFO ex{};
 HRESULT hr=parse->ParseScriptText(text.c_str(),nullptr,nullptr,nullptr,0,0,0,nullptr,&ex);
 bool ok=SUCCEEDED(hr)&&site.detail.empty();
 parse->Release();engine->Close();engine->Release();
 cout<<"{\"ok\":"<<(ok?"true":"false")<<",\"stage\":\"compile\",\"engine\":\"VBScript.ParseScriptText\",\"executed\":false,\"diagnostics\":[";
 if(!ok)cout<<"{\"line\":"<<site.line+1<<",\"column\":"<<site.column+1<<",\"text\":"<<quote(site.detail.c_str())<<"}";
 cout<<"]}";return ok?0:1;
}
