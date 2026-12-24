 if(mode==L"user_add"||mode==L"user_remove"||mode==L"user_password"){
  if(running||dsn.empty())return fail("project");
  if(!PWGENConnectW(dsn.c_str(),&e))return fail("user_connect",e);
  struct Disconnect{~Disconnect(){CMN_ERRORW z={};PWGENDisconnectW(&z);}} disconnect;
  BOOL ok=FALSE;
  if(mode==L"user_remove")ok=PWGENDeleteUserW(argv[3],TRUE,&e);
  else{
   wchar_t pass[128]={},old[128]={};
   auto secret=[](wchar_t *dst){
    char buf[512]={};cin.getline(buf,512);
    int n=MultiByteToWideChar(CP_UTF8,MB_ERR_INVALID_CHARS,buf,-1,dst,128);
    SecureZeroMemory(buf,sizeof(buf));return n>1;
   };
   if(secret(pass)){
    if(mode==L"user_add"&&argc==6)ok=PWGENAddUserExW(argv[3],pass,argv[4],_wtoi(argv[5]),FALSE,&e);
    if(mode==L"user_password"&&secret(old))ok=PWGENChangePasswordW(argv[3],old,pass,&e);
   }
   SecureZeroMemory(pass,sizeof(pass));SecureZeroMemory(old,sizeof(old));
  }
  cout<<"{\"ok\":"<<(ok?"true":"false")<<",\"code\":"<<e.dwError1<<"}";return 0;
 }
 if(mode==L"session"){
  if(!running)return fail("inactive");
  wchar_t user[512]={};
  BOOL known=PWRTGetCurrentUserW(user,256) && user[0];
  cout<<"{\"ok\":true,\"known\":"<<(known?"true":"false")<<",\"user\":"<<quote(user)<<",\"level\":"<<_wtoi(argv[3])<<",\"allowed\":"<<(known && PWRTCheckPermission(_wtoi(argv[3]),TRUE)?"true":"false")<<"}";
  return 0;
 }
 if(mode==L"text_rt"){
  if(!running||!TXTRTConnectW())return fail("inactive");
  wchar_t text[8192]={};DWORD size=8192;
  BOOL ok=TXTRTGetInfoTextExW(_wtoi(argv[3]),text,&size,&e);
  TXTRTDisconnectW();
  if(!ok)return fail("runtime_text",e);
  cout<<"{\"ok\":true,\"text\":"<<quote(text)<<"}";return 0;
 }
 if(mode.find(L"text_")==0){
  if(running||argc<5)return fail("stopped copy required");
  if(!TXTOpenProjectW(path,nullptr,FALSE,&e))return fail("text_open",e);
  struct Close {LPWSTR p;~Close(){CMN_ERRORW z={};TXTCloseProjectW(p,&z);}} close{path};
  DWORD id=_wtoi(argv[3]),lcid=_wtoi(argv[4]),count=0;
  struct List{vector<pair<DWORD,wstring>> entries;DWORD offset;DWORD seen=0;};
  List list{{},id};
  auto collect=[](DWORD k,LPCWSTR v,LPVOID ctx)->BOOL{
   auto &l=*(List*)ctx;
   if(l.seen++>=l.offset&&l.entries.size()<100)l.entries.emplace_back(k,v?v:L"");
   return TRUE;
  };
  if(mode==L"text_list"||mode==L"text_languages"){
   if(!(mode==L"text_list"?TXTEnumInfoTextW(path,lcid,&count,nullptr,collect,&list,&e):TXTEnumLanguagesW(path,&count,collect,&list,&e)))return fail("text_enum",e);
   cout<<"{\"ok\":true,\"total\":"<<list.seen<<",\"rows\":[";bool first=true;
   for(auto &x:list.entries){if(!first)cout<<",";first=false;cout<<"{\"id\":"<<x.first<<",\"text\":"<<quote(x.second.c_str())<<"}";}
   cout<<"]}";return 0;
  }
  if(mode==L"text_new"&&argc==6&&!TXTNewInfoTextW(path,nullptr,&id,lcid,argv[5],TRUE,&e))return fail("text_new",e);
  if(mode==L"text_set"&&argc==6&&!TXTSetInfoTextW(path,nullptr,id,lcid,argv[5],&e))return fail("text_set",e);
  wchar_t text[8192]={};DWORD size=8192;
  if(!TXTGetInfoTextW(path,id,lcid,text,&size,&e))return fail("text_get",e);
  cout<<"{\"ok\":true,\"id\":"<<id<<",\"text\":"<<quote(text)<<"}";return 0;
 }
