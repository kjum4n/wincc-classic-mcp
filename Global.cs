using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;
using System.Text.RegularExpressions;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_global_vbs_check",ReadOnly=true),Description("Проверка полного текста VBScript через ParseScriptText в состоянии Initialized, без исполнения и изменения BMO/BAC. Требует открытую копию.")]
    public static string GlobalVbsCheck(string project,string source)=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        if(string.IsNullOrWhiteSpace(source)||source.Length>250000||source.Contains((char)0))throw new McpException("Некорректный VBScript");
        var input=Path.Combine(lab,Guid.NewGuid().ToString("N")+".vbs.txt");
        try{
            File.WriteAllText(input,source.ReplaceLineEndings("\r\n"),new UTF8Encoding(false));
            return GRun("vb",project,lab,"test.vbs",input).GetRawText();
        }finally{File.Delete(input);}
    });
    [McpServerTool(Name="wincc_global_check",ReadOnly=true),Description("Пакетная проверка C и VBScript на копии. До 20 файлов за страницу. Компиляция без перезаписи файлов, диагностика для каждого.")]
    public static string GlobalCheck(string project,int offset=0,int limit=10)=>WithDesigner(()=>{
        if(offset<0||limit<1||limit>20)throw new McpException("offset>=0, limit=1..20");
        project=Path.GetFullPath(project); DesignerProject(project);
        var files=new List<string>();
        foreach(var ext in new[]{".fct",".pas",".bmo",".bac"}){
            var dir=Path.GetDirectoryName(GlobalPath(project,"x"+ext))!;
            if(!Directory.Exists(dir))continue;
            GuardGlobal(Path.Combine(dir,"probe"));
            files.AddRange(Directory.EnumerateFiles(dir).Where(f=>Ext(f)==ext).Select(f=>Path.GetFileName(f)).OrderBy(f=>f,StringComparer.OrdinalIgnoreCase));
        }
        var results=new List<object>();int failed=0;
        foreach(var file in files.Skip(offset).Take(limit)){
            try{
                var r=JsonSerializer.Deserialize<JsonElement>(GJob(project,file,"","",true,""));
                var c=r.GetProperty("compiler");
                if(!c.GetProperty("ok").GetBoolean())failed++;
                results.Add(r);
            }catch(Exception ex)when(ex is IOException or McpException or UnauthorizedAccessException){
                results.Add(new{file,error=ex.Message});failed++;
            }
        }
        return Json(new{total=files.Count,offset,checkedCount=results.Count,failed,results});
    });

    [McpServerTool(Name="wincc_global_vbs_draft",Destructive=true),Description("Исходники VBScript вне рабочего проекта, в каталоге сеанса. Без source чтение, с source проверка, для записи передайте expectedHash (NEW для создания). Не публикует .bmo/.bac.")]
    public static string GlobalVbsDraft(string project,string name,string? source=null,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        if(!Regex.IsMatch(name,@"\A[A-Za-z_][A-Za-z0-9_]{0,79}\z"))throw new McpException("Некорректное имя");
        var path=Path.Combine(lab,"Draft_"+name+".vbs.txt");
        string before=GHash(path);
        if(source==null)return Json(new{name,before,source=before=="NEW"?null:File.ReadAllText(path),published=false});
        if(before!=expectedHash&&expectedHash!="")throw new IOException("Черновик изменён");
        if(string.IsNullOrWhiteSpace(source)||source.Contains('\0')||source.Length>250000)throw new McpException("Некорректный исходный текст");
        var tmp=Path.Combine(lab,Guid.NewGuid().ToString("N")+".txt");
        try{
            File.WriteAllText(tmp,source.ReplaceLineEndings("\r\n"),new UTF8Encoding(false));
            var compiler=GRun("vb",project,lab,"test.vbs",tmp);
            if(!compiler.GetProperty("ok").GetBoolean()||expectedHash=="")return Json(new{name,before,saved=false,compiler,published=false});
            var after=FileDigest(tmp);
            if(before!=GHash(path))throw new IOException("Черновик изменён");
            string? backup=null;
            if(before=="NEW")File.Move(tmp,path);
            else{
                backup=path+"."+Guid.NewGuid().ToString("N")+".bak";
                File.Replace(tmp,path,backup);
            }
            if(after!=GHash(path))throw new IOException("Ошибка проверки");
            return Json(new{name,before,after,path,backup,saved=true,compiler,published=false});
        }finally{File.Delete(tmp);}
    });


    static string GlobalPath(string project,string file){
        if(!Regex.IsMatch(file,@"\A[A-Za-z_][A-Za-z0-9_]{0,79}\.(fct|pas|bac|bmo)\z",RegexOptions.IgnoreCase)||
           Regex.IsMatch(file,@"^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.",RegexOptions.IgnoreCase))throw new McpException("Ожидается имя .fct/.pas/.bmo/.bac без пути");
        var folder=Ext(file) switch {".bmo"=>"ScriptLib",".bac"=>"ScriptAct",".fct"=>"Library",_=>"PAS"};
        var path=Path.Combine(Path.GetDirectoryName(project)!,folder,file);
        if(IsVb(file)&&!Directory.Exists(Path.GetDirectoryName(path)))return path;
        GuardGlobal(path);
        return path;
    }
    static void GuardGlobal(string path){
        var dir=Path.GetDirectoryName(path)!;
        if(!Directory.Exists(dir)||File.GetAttributes(dir).HasFlag(FileAttributes.ReparsePoint)||
           File.Exists(path)&&(File.GetAttributes(path).HasFlag(FileAttributes.ReparsePoint)||new FileInfo(path).Length>8388608))
            throw new IOException("Недоступный каталог, ссылка или слишком большой файл");
    }
    static string GHash(string path){GuardGlobal(path);return File.Exists(path)?FileDigest(path):"NEW";}
    public record GTime(string name,int type,int hour=0,int minute=0,int second=0,int day=0,int cycle=0,string tag="",int cycleType=0,
        [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingDefault)] int dayOfMonth=0,
        [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingDefault)] int month=0,
        [property:JsonIgnore(Condition=JsonIgnoreCondition.WhenWritingDefault)] int year=0);
    static bool ValidDate(GTime t)=>t.type switch{
        512=>t.year==0&&t.month==0&&t.dayOfMonth is >=1 and <=31,
        1024=>t.year==0&&t.month is >=1 and <=12&&t.dayOfMonth>=1&&t.dayOfMonth<=DateTime.DaysInMonth(2000,t.month),
        12=>t.year is >=1971 and <=3000&&t.month is >=1 and <=12&&t.dayOfMonth>=1&&t.dayOfMonth<=DateTime.DaysInMonth(t.year,t.month),
        _=>t.year==0&&t.month==0&&t.dayOfMonth==0
    };
    static int CalendarOrdinal(int type)=>type switch{
        12=>12,64=>15,128=>16,256=>17,512=>18,1024=>19,_=>throw new IOException("Calendar type")
    };
    static DateTime CalendarDate(GTime t)=>new(t.year==0?2000:t.year,t.month==0?1:t.month,
        t.dayOfMonth==0?2+t.day:t.dayOfMonth);
    static GTime[] Times(JsonElement obj){
        var raw=obj.GetProperty("triggers");
        return raw.ValueKind==JsonValueKind.Null?throw new McpException("Неизвестный тип триггера, запись отменена"):raw.Deserialize<GTime[]>()!;
    }
    static JsonElement GRun(string mode,string project,string dir,string name,string input="-",string prior="-",GTime[]? triggers=null){
        var sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        var exe=Path.Combine(AppContext.BaseDirectory,$"global{sdk}.exe");
        if(sdk==0||!File.Exists(exe))throw new McpException("Нет совместимого адаптера Global Script");
        var si=new ProcessStartInfo(exe){WorkingDirectory=Bin,CreateNoWindow=true,UseShellExecute=false,
            RedirectStandardOutput=true,RedirectStandardError=true,ArgumentList={Bin,mode,project,dir,name,input,prior}};
        if(triggers!=null){
            if(Ext(name)!=".pas"||triggers.Length>16||triggers.Any(t=>t==null||string.IsNullOrWhiteSpace(t.name)||
                !Regex.IsMatch(t.name,@"\A[A-Za-z_][A-Za-z_0-9]{0,19}\z")||t.type is not (1 or 2 or 12 or 64 or 128 or 256 or 512 or 1024)||
                !ValidDate(t)||t.hour<0||t.hour>23||t.minute<0||t.minute>59||t.second<0||t.second>59||t.day<0||t.day>6||
                t.type!=256&&t.day!=0||t.type==64&&t.hour!=0||
                t.type<=2&&(t.hour+t.minute+t.second+t.day!=0||t.cycle<1||t.cycle>15||t.cycleType!=1||
                    t.type==1&&(string.IsNullOrWhiteSpace(t.tag)||t.tag.Length>128||t.tag.Any(char.IsControl))||t.type==2&&t.tag!="")||
                t.type>2&&(t.cycle!=0||t.tag!=""||t.cycleType!=0))||
                triggers.Select(t=>t.name).Distinct(StringComparer.OrdinalIgnoreCase).Count()!=triggers.Length)
                throw new McpException("Проверьте имена и расписание триггеров PAS");
            si.ArgumentList.Add("replace15");
            foreach(var t in triggers){
                var date=CalendarDate(t);
                foreach(var value in (t.type<=2?
                    new[]{t.name,t.type.ToString(),t.cycle.ToString(),t.type==1?t.tag:"-",t.cycleType.ToString(),"0","0","0","0"}:
                    new[]{t.name,CalendarOrdinal(t.type).ToString(),t.hour.ToString(),t.minute.ToString(),t.second.ToString(),
                        ((int)date.DayOfWeek).ToString(),date.Year.ToString(),date.Month.ToString(),date.Day.ToString()}))
                    si.ArgumentList.Add(value);
            }
        }
        using var p=Process.Start(si)!;
        var output=p.StandardOutput.ReadToEndAsync();
        var error=p.StandardError.ReadToEndAsync();
        if(!p.WaitForExit(45000)){p.Kill();p.WaitForExit();throw new McpException("Тайм-аут Global Script");}
        var txt=output.GetAwaiter().GetResult();
        if(txt.Length==0)throw new McpException("Сбой адаптера Global Script "+p.ExitCode);
        var data=JsonSerializer.Deserialize<JsonElement>(txt);
        if(!data.GetProperty("ok").GetBoolean()&&(!data.TryGetProperty("stage",out var v)||v.GetString()!="compile"))
            throw new McpException(txt);
        return data;
    }
    static string GRead(string project,string path)=>GRun("read",project,Path.GetDirectoryName(path)!,Path.GetFileName(path)).GetProperty("source").GetString()!;
    [McpServerTool(Name="wincc_global_list",ReadOnly=true),Description("Список функций и действий Global Script открытой копии. Для C показаны хеши для записи.")]
    public static string GlobalList(string project)=>WithDesigner(()=>{
        project=Path.GetFullPath(project); DesignerProject(project);
        var files=new List<object>();
        foreach(var folder in new[]{"Library","PAS","ScriptLib","ScriptAct"}){
            var dir=Path.Combine(Path.GetDirectoryName(project)!,folder);
            if(!Directory.Exists(dir))continue;
            GuardGlobal(Path.Combine(dir,"probe"));
            foreach(var f in Directory.EnumerateFiles(dir).Where(f=>Ext(f) is ".pas" or ".fct" or ".bac" or ".bmo"))
                files.Add(new{folder,file=Path.GetFileName(f),hash=GHash(f)});
        }
        return Json(new{files});
    });
    [McpServerTool(Name="wincc_global_read",ReadOnly=true),Description("Прочитать .fct/.pas через ODK либо открытые .bmo/.bac v4 с WinCC XRef в открытой копии.")]
    public static string GlobalRead(string project,string file)=>WithDesigner(()=>{
        project=Path.GetFullPath(project); DesignerProject(project);
        var path=GlobalPath(project,file);var hash=GHash(path);
        if(hash=="NEW")throw new IOException("Файл не найден");
        if(IsVb(file)){
            var code=VBText(path);
            var refs=VBRefs(project,path);
            if(hash!=GHash(path))throw new IOException("Изменился VBScript");
            if(Ext(file)==".bac"){
                var times=BacTimes(code,out var clean);
                bool legacy=times.Length>0;
                var actual=NativeFile(path,out bool oldEncoding);
                bool calendar=clean.Contains(CalendarMark);
                var schedule=legacy?times:ReadCalendar(file,code,actual,out clean);
                bool registered=Registered(IndexText(IndexPath(project)),file);
                return Json(new{file,hash,source=clean,xref=refs,triggers=schedule,storedTriggers=actual,calendarFilter=calendar,calendarMode=CalendarStatus(actual,calendar,oldEncoding),activity=legacy?"screenOnly":"globalScript",registered,requiresBinding=legacy});
            }
            return Json(new{file,hash,source=code,xref=refs});
        }
        var doc=GRun("read",project,Path.GetDirectoryName(path)!,file);
        var source=doc.GetProperty("source").GetString();
        if(hash!=GHash(path))throw new IOException("Файл изменён");
        return Json(new{file,hash,source,triggers=doc.GetProperty("triggers")});
    });
    [McpServerTool(Name="wincc_global_compile",ReadOnly=true),Description("C через GSCGenCompile2W или VBScript через ParseScriptText и WinCC XRef без записи. Без source проверяет файл проекта, с source проверяет предложенный полный текст.")]
    public static string GlobalCompile(string project,string file,string source="")=>WithDesigner(()=>GJob(project,file,source,"",true,""));
    [McpServerTool(Name="wincc_global_edit",Destructive=true),Description("Записать C .fct/.pas или экспериментальные .bmo/.bac v4 без защиты. Для BAC и PAS triggers задаёт расписание Global Script. Явное расписание BAC записывается нативно без фильтра VBS. Старые ScreenTrigger остаются экранными на копии после компиляции и сверки. Без expectedHash предпросмотр, для записи передайте before или NEW. Имя функции совпадает с именем .fct. Для PAS triggers заменяет расписание, пустой массив очищает, пропуск сохраняет. type 1 тег, 2 цикл (cycleType=1, cycle=1..15), 64 ежечасно, 128 ежедневно, 256 еженедельно, 512 ежемесячно (dayOfMonth), 1024 ежегодно (month и dayOfMonth), 12 однократно (year, month и dayOfMonth).")]
    public static string GlobalEdit(string project,string file,string source,string expectedHash="",GTime[]? triggers=null,bool nativeCalendar=false)=>WithDesigner(()=>GJob(project,file,source,expectedHash,false,"",triggers,nativeCalendar));
    [McpServerTool(Name="wincc_global_triggers",Destructive=true),Description("Расписание .pas либо .bac. Для BAC до 16 нативных триггеров Global Script с регистрацией в CVB. Календарь BAC записывается нативно без фильтра VBS. nativeCalendar=true требует календарное правило. Старые ScreenTrigger 0.11 остаются экранными. triggers содержит name, type (1 тег, 2 цикл, 64 ежечасно, 128 ежедневно, 256 еженедельно, 512 ежемесячно (dayOfMonth), 1024 ежегодно (month и dayOfMonth), 12 однократно (year, month и dayOfMonth)), hour, minute, second, day (0..6) либо cycleType=1, cycle=1..15, tag для типа 1. [] удаляет. Без expectedHash только проверка.")]
    public static string GlobalTriggers(string project,string file,GTime[] triggers,string expectedHash="",bool nativeCalendar=false)=>WithDesigner(()=>GJob(project,file,"",expectedHash,false,"",triggers??throw new McpException("triggers"),nativeCalendar));
    [McpServerTool(Name="wincc_global_restore",Destructive=true),Description("Отменить запись Global Script по backupId и after, включая создание нового файла. Проверяет текущие хеши файла и заголовка.")]
    public static string GlobalRestore(string project,string file,string backupId,string after)=>WithDesigner(()=>GJob(project,file,"",after,false,Guid.ParseExact(backupId,"N").ToString("N")));
    static string GJob(string project,string file,string source,string expected,bool check,string restore,GTime[]? triggers=null,bool nativeCalendar=false){
        if(nativeCalendar&&(Ext(file) is not (".bac" or ".pas")||triggers==null||!triggers.Any(t=>t!=null&&t.type>2)))
            throw new McpException("nativeCalendar требует BAC или PAS с календарным расписанием");
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        if(IsVb(file)){
            if(triggers!=null&&Ext(file)!=".bac")throw new McpException("Нужен .bac или .pas");
            return VBJob(project,file,source,expected,check,restore,triggers,nativeCalendar);
        }
        var path=GlobalPath(project,file);
        var before=GHash(path);
        if(expected!=""&&before!=expected)throw new IOException("Файл изменён, повторите чтение");
        bool fct=Ext(file)==".fct";
        var header=Path.Combine(Path.GetDirectoryName(path)!,"AP_PBIB.H");
        var hb=fct?GHash(header):"NEW";
        string id=Guid.NewGuid().ToString("N");
        string dir=Path.Combine(lab,"Gsc"+id);
        Directory.CreateDirectory(dir);
        var input=Path.Combine(dir,"source.txt");
        var staged=Path.Combine(dir,file);
        var stagedH=Path.Combine(dir,"AP_PBIB.H");
        var backup=Path.Combine(dir,"previous.bin");
        var backupH=Path.Combine(dir,"previous.h");
        var meta=Path.Combine(dir,"manifest.json");
        try{
            bool remove=false,removeH=false;
            JsonElement? compiler=null;
            if(restore!=""){
                var old=Path.Combine(lab,"Gsc"+restore);
                var m=Path.Combine(old,"manifest.json");GuardGlobal(m);
                var r=JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(m));
                string Get(string k)=>r.GetProperty(k).GetString()!;
                if(!path.Equals(Get("path"),StringComparison.OrdinalIgnoreCase)||before!=Get("after")||expected==""||hb!=Get("ha"))
                    throw new IOException("Конфликт версии при откате");
                void Copy(string leaf,string dest,string hash){
                    var src=Path.Combine(old,leaf);
                    if(GHash(src)!=hash||hash=="NEW")throw new IOException("Повреждена резервная копия");
                    File.Copy(src,dest);
                    if(GHash(dest)!=hash)throw new IOException("Ошибка копирования");
                }
                remove=Get("before")=="NEW";
                if(!remove)Copy("previous.bin",staged,Get("before"));
                removeH=Get("hb")=="NEW";
                if(fct&&!removeH)Copy("previous.h",stagedH,Get("hb"));
            }else{
                GTime[]? wanted=null;
                if(!fct&&!check){
                    var prior=before=="NEW"?Array.Empty<GTime>():Times(GRun("read",project,Path.GetDirectoryName(path)!,file));
                    if(triggers!=null&&prior.Any(t=>t.type is not (1 or 2 or 12 or 64 or 128 or 256 or 512 or 1024)))throw new McpException("Обнаружены неподдерживаемые триггеры");
                    wanted=triggers??prior;
                }
                if((check||triggers!=null)&&source=="")source=GRead(project,path);
                if(string.IsNullOrWhiteSpace(source)||source.Length>250000||source.Contains('\0'))throw new McpException("Некорректный исходный текст");
                var text=source.ReplaceLineEndings("\r\n").TrimEnd('\r','\n')+"\r\n";
                File.WriteAllText(input,text,new UTF8Encoding(false));
                var c=GRun(check?"compile":"write",project,dir,file,input,before=="NEW"?"-":path,triggers);
                if(check||!c.GetProperty("ok").GetBoolean())return Json(new{file,before,applied=false,compiler=c});
                compiler=c;
                var reopened=GRun("read",project,dir,file);
                if(wanted!=null&&!Times(reopened).SequenceEqual(wanted))throw new IOException("Расписание не совпало после сохранения");
                if(reopened.GetProperty("source").GetString()!.ReplaceLineEndings("\r\n").TrimEnd('\r','\n')!=text.TrimEnd('\r','\n'))
                    throw new IOException("Не совпал текст после чтения из ODK");
                if(fct){
                    GRun("headers",project,dir,file);
                    var fn=Path.GetFileNameWithoutExtension(file);
                    string marker="GSC_NAME:"+fn+"\t";
                    var line=File.ReadAllLines(stagedH,Encoding.Latin1).SingleOrDefault(s=>s.Contains(marker,StringComparison.Ordinal));
                    if(line==null||!line.EndsWith("\\"+file,StringComparison.OrdinalIgnoreCase))
                        throw new IOException("ODK не подтвердил прототип "+fn);
                    var lines=hb=="NEW"?new List<string>{"#include \"AP_GLOB.H\""}:File.ReadAllLines(header,Encoding.Latin1).ToList();
                    var ix=lines.FindIndex(x=>x.Contains(marker,StringComparison.OrdinalIgnoreCase));
                    if(ix<0)lines.Add(line);
                    else{
                        if(before=="NEW"||!lines[ix].EndsWith("\\"+file,StringComparison.OrdinalIgnoreCase))throw new IOException("Конфликт прототипа");
                        lines[ix]=line;
                    }
                    File.WriteAllLines(stagedH,lines,Encoding.Latin1);
                }else if(!Regex.IsMatch(source,@"(?m)^\s*int\s+gscAction\s*\(\s*(void)?\s*\)\s*\{"))
                    throw new IOException("Ожидается int gscAction(void)");
            }
            var after=remove?"NEW":GHash(staged);
            var ha=!fct||removeH?"NEW":GHash(stagedH);
            if(expected=="")return Json(new{file,before,after,preview=true,compiler,triggers});
            DesignerProject(project);
            if(GHash(path)!=before||fct&&GHash(header)!=hb)throw new IOException("Версия изменилась перед записью");
            File.WriteAllText(meta,Json(new{path,before,after,hb,ha}));
            void Put(string from,string to,string bak,string prev,string next){
                if(GHash(to)!=prev||next!="NEW"&&GHash(from)!=next)throw new IOException("Конфликт файлов");
                if(next=="NEW"){if(prev!="NEW")File.Move(to,bak);}
                else if(prev=="NEW")File.Move(from,to);
                else File.Replace(from,to,bak);
            }
            Put(staged,path,backup,before,after);
            try{if(fct)Put(stagedH,header,backupH,hb,ha);}
            catch{Put(backup,path,staged,after,before);throw;}
            if(GHash(path)!=after||fct&&GHash(header)!=ha)throw new IOException("Ошибка проверки "+id);
            return Json(new{file,before,after,verified=true,backupId=id,compiler,triggers});
        }finally{
            foreach(var temp in new[]{input,staged,stagedH,Path.Combine(dir,"APDEFAP.H")})File.Delete(temp);
            if(!Directory.EnumerateFileSystemEntries(dir).Any())Directory.Delete(dir);
        }
    }
}
