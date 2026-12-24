// Read type metadata only. REGKIND_NONE prevents registration.
int designer(const wchar_t* filter,unsigned offset){
    ITypeLib* lib=nullptr;
    HRESULT hr=LoadTypeLibEx(L"Grafexe.exe",REGKIND_NONE,&lib);
    if(FAILED(hr))return fail("LoadTypeLibEx");
    unsigned total=0,errors=0;
    cout<<"{\"items\":[";
    for(UINT i=0;i<lib->GetTypeInfoCount();i++){
        ITypeInfo* info=nullptr;
        if(FAILED(lib->GetTypeInfo(i,&info))){errors++;continue;}
        TYPEATTR* attr=nullptr;
        if(FAILED(info->GetTypeAttr(&attr))){info->Release();errors++;continue;}
        BSTR title=nullptr;
        info->GetDocumentation(MEMBERID_NIL,&title,nullptr,nullptr,nullptr);
        auto emit=[&](wstring member,int kind,INT id,INT args){
            wstring type=title?title:L"";
            if(*filter&&FindStringOrdinal(FIND_FROMSTART,(type+L"."+member).c_str(),-1,filter,-1,TRUE)<0)return;
            if(total++<offset||total-offset>100)return;
            if(total-offset>1)cout<<",";
            cout<<"{\"type\":"<<quote(type.c_str())<<",\"member\":"<<quote(member.c_str())
                <<",\"invoke\":"<<kind<<",\"dispid\":"<<id<<",\"parameters\":"<<args<<"}";
        };
        if(!attr->cFuncs)emit(L"",0,0,0);
        for(UINT f=0;f<attr->cFuncs;f++){
            FUNCDESC* desc=nullptr;
            if(FAILED(info->GetFuncDesc(f,&desc))){errors++;continue;}
            BSTR name=nullptr;
            if(SUCCEEDED(info->GetDocumentation(desc->memid,&name,nullptr,nullptr,nullptr))&&name)
                emit(name,desc->invkind,desc->memid,desc->cParams);
            SysFreeString(name);
            info->ReleaseFuncDesc(desc);
        }
        SysFreeString(title);
        info->ReleaseTypeAttr(attr);
        info->Release();
    }
    cout<<"],\"ok\":true,\"total\":"<<total<<",\"types\":"<<lib->GetTypeInfoCount()<<",\"errors\":"<<errors<<"}";
    lib->Release();
    return 0;
}
