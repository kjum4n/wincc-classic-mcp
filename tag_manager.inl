        if(mode.rfind(L"tm_",0)==0){
            if(projects.projects.size()!=1 || path.size()>=MAX_PATH)return fail("project_scope");
            wchar_t active[MAX_PATH+1]={};
            if(DMGetRuntimeProjectW(active,_countof(active),&err)||err.dwError1!=DM_E_NO_RT_PRJ)return fail("runtime_or_unknown");
            err={};
            if(mode==L"tm_catalog"){
                if(!DMEnumObjectW(DM_OBJECT_DRIVERUNIT,path.c_str(),nullptr,[](DWORD,void* raw,void* ctx){
                    auto d=(LPDM_ENUM_DRIVERUNIT_DATAW)raw;
                    ((Result*)ctx)->rows.push_back("{\"driver\":"+quote(d->szPath)+",\"unit\":"+quote(d->szUnitName)+"}");return TRUE;
                },&result,0,&err))return fail("driver_units",err);
                if(!DMEnumConnectionDataW(path.c_str(),nullptr,0,[](LPDM_CONNECTION_DATAW d,void* ctx){
                    wstring unit=d->szUnitName;
                    bool mb=unit==L"Modbus TCP/IP Unit #1" || unit==L"TCP/IP" || (unit==L"OPC Groups (OPCHN Unit #1)" && wstring(d->szSpecific).find(L"; <LOCAL>;")!=wstring::npos);
                    ((Result*)ctx)->rows.push_back("{\"connection\":"+quote(d->szConnection)+",\"unit\":"+quote(d->szUnitName)+",\"count\":"+to_string(d->dwVarNum)+",\"specific\":"+(mb?quote(d->szSpecific):"null")+"}");return TRUE;
                },&result,&err))return fail("connections",err);
                result.total=result.rows.size();result.print();return 0;
            }
            if(mode==L"tm_driver"){
                wstring f=argv[3];
                if(f!=L"Modbus TCPIP.chn" && f!=L"SIMATIC S7 Protocol Suite.chn" && f!=L"SIMATIC S7-1200, S7-1500 Channel.chn" && f!=L"OPC.chn" && f!=L"OPC UA WinCC Channel x64.chn" && f!=L"System Info.chn")return fail("driver_name");
                wchar_t bin[MAX_PATH]={};
                if(!GetModuleFileNameW(GetModuleHandleW(L"dmclient.dll"),bin,MAX_PATH))return fail("bin");
                wstring loc=wstring(bin).substr(0,wstring(bin).find_last_of(L"\\")+1)+f;
                MCP_NEWDRIVER_DATAW d={};d.dwSize=sizeof(d);
                if(loc.size()>=MAX_PATH||GetFileAttributesW(loc.c_str())==INVALID_FILE_ATTRIBUTES)return fail("driver_path");
                wcscpy_s(d.szPath,loc.c_str());
                if(!DMCreateObjectW(DM_OBJECT_DRIVER,path.c_str(),&d,0,0,&err))return fail("driver_create",err);
            }else if(mode==L"tm_group"){
                MCP_NEWGROUP_DATAW g={};g.dwSize=sizeof(g);
                if(wcslen(argv[3])>=_countof(g.szGroupName)||wcslen(argv[4])>=_countof(g.szConnection))return fail("group_length");
                wcscpy_s(g.szGroupName,argv[3]);wcscpy_s(g.szConnection,argv[4]);
                if(!DMCreateObjectW(DM_OBJECT_GROUP,path.c_str(),&g,0,0,&err))return fail("group_create",err);
            }else if(mode==L"tm_link"||mode==L"tm_s7"||mode==L"tm_da"){
                MCP_NEWCONNECTION_DATAW d={};
                if(wcslen(argv[3])>=_countof(d.szConnection)||wcslen(argv[4])>=_countof(d.szSpecific))return fail("connection_length");
                d.dwFlags=result.offset?MCP_NCON_FLAG_MODIFY:MCP_NCON_FLAG_CREATE;
                wcscpy_s(d.szProjectFile,path.c_str());wcscpy_s(d.szUnitName,mode==L"tm_s7"?L"TCP/IP":mode==L"tm_da"?L"OPC Groups (OPCHN Unit #1)":L"Modbus TCP/IP Unit #1");
                wcscpy_s(d.szConnection,argv[3]);wcscpy_s(d.szSpecific,argv[4]);
                if(!GAPICreateNewConnectionW(&d,&err))return fail("connection",err);
            }else if(mode==L"tm_read"){
                vector<DM_VARKEYW> keys;
                if(!DMEnumVariablesW(path.c_str(),nullptr,[](LPDM_VARKEYW k,void*ctx){((vector<DM_VARKEYW>*)ctx)->push_back(*k);return TRUE;},&keys,&err))return fail("list",err);
                for(size_t i=0;i<keys.size();i+=256){
                    DWORD count=(DWORD)min<size_t>(256,keys.size()-i);
                    for(size_t j=i;j<i+count;j++)keys[j].dwKeyType=DM_VARKEY_NAME;
                    if(!DMEnumVarDataW(path.c_str(),keys.data()+i,count,[](LPDM_VARKEYW k,LPDM_VARIABLE_DATAW d,void*ctx){
                        if(!d)return FALSE;
                        ((Result*)ctx)->rows.push_back("{\"name\":"+quote(k->szName)+",\"id\":"+to_string(k->dwID)+",\"type\":"+to_string(d->dmTypeRef.dwType)+",\"flags\":"+to_string(d->dwFlags)+",\"group\":"+quote(d->szGroup)+",\"connection\":"+quote(d->szConnection)+",\"address\":"+quote(d->szSpecific)+"}");return TRUE;
                    },&result,&err))return fail("read",err);
                }
                result.total=result.rows.size();result.print();return 0;
            }else if(mode==L"tm_remove"){
                MCP_DELETEVARIABLE_DATAW d={};d.dwFlags=MCP_DVAR_FLAG_DELETE;
                if(wcslen(argv[3])>=_countof(d.szVarName))return fail("tag_length");
                wcscpy_s(d.szProjectFile,path.c_str());wcscpy_s(d.szVarName,argv[3]);
                if(!GAPIDeleteVariableW(&d,&err))return fail("tag_delete",err);
            }else if(mode==L"tm_unlink"){
                MCP_DELETECONNECTION_DATAW d={};d.dwFlags=MCP_DCON_FLAG_DELETE;
                if(wcslen(argv[3])>=_countof(d.szConnection))return fail("connection_length");
                wcscpy_s(d.szProjectFile,path.c_str());wcscpy_s(d.szConnection,argv[3]);
                if(!GAPIDeleteConnectionW(&d,&err))return fail("link_delete",err);
            }else if(mode==L"tm_batch"){
                string line;unsigned done=0;
                while(getline(cin,line)){
                    if(line.empty())continue;
                    vector<wstring> fields;size_t a=0;
                    for(;;){size_t b=line.find('|',a);auto s=line.substr(a,b-a);int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.data(),(int)s.size(),nullptr,0);
                        if(!s.empty()&&!n)return fail("utf8");
                        fields.emplace_back(n,0);
                        if(n)MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,s.data(),(int)s.size(),fields.back().data(),n);
                        if(b==string::npos)break;a=b+1;}
                    MCP_NEWVARIABLE_DATAW d={};
                    if(fields.size()!=6 || fields[1].size()>=_countof(d.szVarName)||fields[2].size()>=_countof(d.szConnection)||fields[3].size()>=_countof(d.szSpecific)||fields[4].size()>=_countof(d.szGroupName))return fail("fields");
                    d.dwFlags=fields[0]==L"update"?MCP_NVAR_FLAG_MODIFY:MCP_NVAR_FLAG_CREATE;
                    wcscpy_s(d.szProjectFile,path.c_str());wcscpy_s(d.szVarName,fields[1].c_str());wcscpy_s(d.szConnection,fields[2].c_str());wcscpy_s(d.szSpecific,fields[3].c_str());wcscpy_s(d.szGroupName,fields[4].c_str());
                    d.Common.dwVarProperty=fields[2].empty()?DM_INTERNAL_VAR:DM_EXTERNAL_VAR;
                    d.Common.dwVarType=_wtoi(fields[5].c_str());
                    if(!GAPICreateNewVariableW(&d,&err)){cout<<"{\"ok\":false,\"done\":"<<done<<",\"code\":"<<err.dwError1<<",\"detail\":"<<quote(err.szErrorText)<<"}";return 0;}
                    ++done;
                }
                cout<<"{\"ok\":true,\"done\":"<<done<<"}";return 0;
            }else return fail("mode");
            cout<<"{\"ok\":true}";return 0;
        }
