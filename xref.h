// Read back a staged VB script with the installed 32-bit WinCC XRef provider.
int inspectVb(wchar_t* path){
 CLSID cls{}; IDispatch *script=nullptr;
 if(FAILED(CLSIDFromProgID(L"CCXRefScriptingAccess.Script",&cls))||
    FAILED(CoCreateInstance(cls,nullptr,CLSCTX_INPROC_SERVER,__uuidof(IDispatch),reinterpret_cast<void**>(&script))))return fail("XRef");
 auto invoke=[&](const wchar_t* key,WORD flags,VARIANT* args,UINT n,VARIANT* out){
  DISPID id;auto name=const_cast<wchar_t*>(key);
  if(FAILED(script->GetIDsOfNames(IID_NULL,&name,1,LOCALE_USER_DEFAULT,&id)))return false;
  DISPPARAMS p{args,nullptr,n,0};
  return SUCCEEDED(script->Invoke(id,IID_NULL,LOCALE_USER_DEFAULT,flags,&p,out,nullptr,nullptr));
 };
 VARIANT args[2]{},out{};
 args[0].vt=VT_I4;args[0].lVal=3;
 args[1].vt=VT_BSTR;args[1].bstrVal=SysAllocString(path);
 if(!invoke(L"LoadScript",DISPATCH_METHOD,args,2,&out)||out.vt!=VT_BOOL||!out.boolVal)return fail("XRefLoad");
 string json="{\"ok\":true";
 for(auto key:{L"FunctionNames",L"ExternalTags",L"ExternalPics",L"TriggerTags"}){
  VariantClear(&out);
  if(!invoke(key,DISPATCH_PROPERTYGET,nullptr,0,&out))return fail("XRefRead");
  json+=","+quote(key)+":[";
  if((out.vt&VT_ARRAY)&&out.parray){
   auto ar=out.parray; LONG lo=0,hi=-1;
   if(SafeArrayGetDim(ar)!=1||FAILED(SafeArrayGetLBound(ar,1,&lo))||FAILED(SafeArrayGetUBound(ar,1,&hi))||hi-lo>10000)return fail("XRefBounds");
   for(LONG i=lo;i<=hi;i++){
    VARIANT val{};
    if(out.vt==(VT_ARRAY|VT_BSTR)){
     val.vt=VT_BSTR;
     if(FAILED(SafeArrayGetElement(ar,&i,&val.bstrVal)))return fail("XRefName");
    }else if(out.vt!=(VT_ARRAY|VT_VARIANT)||FAILED(SafeArrayGetElement(ar,&i,&val))||val.vt!=VT_BSTR)return fail("XRefVariant");
    if(i!=lo)json+=",";
    json+=quote(val.bstrVal);VariantClear(&val);
   }
  }
  json+="]";
 }
 VariantClear(&out);VariantClear(&args[1]);script->Release();
 cout<<json<<"}";return 0;
}
