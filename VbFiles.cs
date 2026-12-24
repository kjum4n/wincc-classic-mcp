using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using ModelContextProtocol;

static partial class Classic {
    static readonly UnicodeEncoding VbUnicode=new(false,false,true);
    static bool IsVb(string file)=>Ext(file) is ".bmo" or ".bac";
    // Only clear WinCC v4 containers with a known, unextended trailer.
    static string VBText(string path){
        GuardGlobal(path);
        var raw=File.ReadAllBytes(path);
        int I(int at)=>BitConverter.ToInt32(raw,at);
        int end=raw.Length<24?0:checked(24+I(8));
        if(end<26||end>raw.Length-52||I(0)!=4||I(4)!=0||I(8)!=end-24||I(12)!=0||end%2!=0||
            I(end)!=unchecked((int)0x8000000a)||I(end+12)!=I(end)||I(end+24)!=1||
            I(end+28)!=0||I(end+32)!=0||I(end+36)!=0xfffeff||I(end+40)!=0xfffeff||
            I(end+44)!=0xfffeff||I(end+48)!=0||raw[end-1]!=0||raw[end-2]!=0)
            throw new McpException("Неизвестная версия, защита или дополнительные данные VBS. Изменение запрещено.");
        if(Ext(path)==".bac")ReadNative(raw,end+52);
        else if(end!=raw.Length-52)throw new McpException("Расширенный BMO");
        var code=VbUnicode.GetString(raw,24,end-26);
        if(code.Contains('\0')||code.Length>250000)throw new McpException("Неподдерживаемый текст VBScript");
        return code;
    }
    static void VBWrite(string target,string source,string? original,GTime[]? native,bool oldEncoding){
        var payload=VbUnicode.GetBytes(source+"\0");
        var time=DateTimeOffset.UtcNow.ToUnixTimeSeconds();
        var old=original==null?null:File.ReadAllBytes(original);
        var created=old==null?time:BitConverter.ToInt64(old,28+BitConverter.ToInt32(old,8));
        using var writer=new BinaryWriter(new FileStream(target,FileMode.CreateNew,FileAccess.Write));
        writer.Write(4);writer.Write(0);writer.Write(payload.Length);writer.Write(0);
        if(old==null){writer.Write(0);writer.Write(0);}else writer.Write(old,16,8);
        writer.Write(payload);
        writer.Write(0x8000000au);writer.Write(created);
        writer.Write(0x8000000au);writer.Write(time);
        writer.Write(1);writer.Write(0);writer.Write(0);
        for(int i=0;i<3;i++)writer.Write(0xfffeff);
        writer.Write(0);
        if(native!=null)WriteNative(writer,native,oldEncoding);
    }
    static JsonElement VBRefs(string project,string path)=>
        GRun("xref",project,Path.GetDirectoryName(path)!,Path.GetFileName(path),path);
    static string VBJob(string project,string file,string source,string expected,bool check,string restore,GTime[]? triggers,bool nativeCalendar){
        var lab=DesignerProject(project);
        var path=GlobalPath(project,file);
        var folder=Path.GetDirectoryName(path)!;
        var before=Directory.Exists(folder)?GHash(path):"NEW";
        if(expected!=""&&expected!=before)throw new IOException("Хеш VBScript изменился");
        if(!check&&File.Exists(Path.ChangeExtension(path,".json")))throw new IOException("Есть связанный JSON. Запись не поддерживается.");
        var existing=before=="NEW"?null:VBText(path);
        bool bac=Ext(file)==".bac";
        var cvb=IndexPath(project);
        var cvbBefore=bac&&Directory.Exists(Path.GetDirectoryName(cvb))?GHash(cvb):"NEW";
        string index=bac?IndexText(cvb):"";
        bool active=Registered(index,file),enable=active;
        bool originalIndexAbsent=false;
        string? previousIndex=null;
        GTime[]? native=null;
        bool oldEncoding=false;
        var id=Guid.NewGuid().ToString("N");
        var dir=Directory.CreateDirectory(Path.Combine(lab,"Vb"+id)).FullName;
        var staged=Path.Combine(dir,file);
        var input=Path.Combine(dir,"source.txt");
        var backup=Path.Combine(dir,"previous.bin");
        var meta=Path.Combine(dir,"manifest.json");
        try{
            bool remove=false;
            if(restore!=""){
                var last=Path.Combine(lab,"Vb"+restore);
                var m=Path.Combine(last,"manifest.json");GuardGlobal(m);
                var r=JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(m));
                if(expected==""||!path.Equals(r.GetProperty("path").GetString(),StringComparison.OrdinalIgnoreCase)||
                   r.GetProperty("after").GetString()!=before)throw new IOException("Версия не совпала");
                if(bac&&r.TryGetProperty("active",out var prev)){
                    enable=prev.GetBoolean();
                    var priorHash=r.GetProperty("cvbBefore").GetString();
                    originalIndexAbsent=priorHash=="NEW";
                    if(!originalIndexAbsent&&r.TryGetProperty("cvbAfter",out var changed)&&changed.GetString()==cvbBefore&&priorHash!=cvbBefore){
                        var priorFile=Path.Combine(last,"previous.cvb");
                        if(GHash(priorFile)!=priorHash)throw new IOException("Резервная копия CVB изменена");
                        previousIndex=IndexText(priorFile);
                    }
                }
                var hash=r.GetProperty("before").GetString();
                remove=hash=="NEW";
                if(!remove){
                    var from=Path.Combine(last,"previous.bin");
                    if(GHash(from)!=hash)throw new IOException("Резервная копия изменена");
                    File.Copy(from,staged);
                    if(GHash(staged)!=hash)throw new IOException("Ошибка копирования");
                    source=VBText(staged);if(bac)native=NativeFile(staged);
                }
            }else{
                if((check||triggers!=null)&&source=="")source=existing??throw new IOException("Файл не найден");
                if(Ext(file)==".bac"){
                    var prior=BacTimes(existing??"",out var previous);
                    if(nativeCalendar&&prior.Length!=0)throw new McpException("Сначала удалите экранную привязку");
                    if(source==existing)source=previous;
                    if(source.Contains(BacMark)||string.IsNullOrWhiteSpace(source))throw new McpException("Ожидается код action без служебного маркера");
                    if(prior.Length==0){
                        var stored=existing==null?Array.Empty<GTime>():NativeFile(path,out oldEncoding);
                        if(triggers!=null)oldEncoding=false;
                        var oldPlan=ReadCalendar(file,previous,stored,out var plain);
                        if(source==previous)source=plain;
                        if(source.Contains(CalendarMark))throw new McpException("Зарезервированный маркер календаря");
                        native=triggers??oldPlan;
                        CheckNative(native);
                        if(triggers==null&&previous.Contains(CalendarMark)){
                            source=CalendarCode(source.ReplaceLineEndings("\r\n"),file,native);
                            native=CalendarTick();
                        }
                        if(triggers!=null||existing==null)enable=native.Length!=0;
                    }
                    var schedule=prior.Length==0?Array.Empty<GTime>():triggers??prior;
                    CheckBac(schedule);
                    if(schedule.Length>0){
                        BacBody(source);
                        source=BacMark+Json(schedule[0])+"\r\n"+source;
                    }
                }
            }
            JsonElement? compiler=null,xref=null;
            if(!remove){
                if(string.IsNullOrWhiteSpace(source)||source.Length>250000||source.Contains('\0'))throw new McpException("Некорректный VBScript");
                source=source.ReplaceLineEndings("\r\n");
                File.WriteAllText(input,source,new UTF8Encoding(false));
                var result=GRun("vb",project,dir,file,input);
                if(!result.GetProperty("ok").GetBoolean())return Json(new{file,before,applied=false,compiler=result});
                compiler=result;
                if(restore=="")VBWrite(staged,source,existing==null?null:path,native,oldEncoding);
                if(VBText(staged)!=source)throw new IOException("Текст VBS не совпал");
                var refs=VBRefs(project,staged);
                var names=refs.GetProperty("FunctionNames").EnumerateArray().Select(v=>v.GetString()).ToArray();
                if(names.Length==0||Ext(file)==".bac"&&(names.Length!=1||!string.Equals(names[0],"action",StringComparison.OrdinalIgnoreCase)||
                    !Regex.IsMatch(source,@"(?im)^\s*Function\s+action\s*(?:\(\s*\))?\s*(?:'.*)?$")))
                    throw new McpException("WinCC не подтвердил процедуры. Для BAC нужна одна Function action без параметров.");
                if(native!=null){
                    if(!native.SequenceEqual(NativeFile(staged)))throw new IOException("Расписание не совпало");
                    var tags=refs.GetProperty("TriggerTags").EnumerateArray().Select(t=>t.GetString()).ToHashSet(StringComparer.OrdinalIgnoreCase);
                    if(!tags.SetEquals(native.Where(t=>t.type==1).Select(t=>t.tag)))throw new IOException("XRef не подтвердил теги триггеров");
                }
                xref=refs;
            }
            if(remove)enable=false;
            var revised=previousIndex??UpdateIndex(index,file,enable);
            var indexChanged=bac&&index!=revised;
            var after=remove?"NEW":GHash(staged);

            var calendarMode=CalendarStatus(native,!remove&&source.Contains(CalendarMark),oldEncoding);
            if(check||expected=="")return Json(new{file,before,after,preview=true,applied=false,compiler,xref,native,calendarMode,enable,indexChanged});
            DesignerProject(project);
            Directory.CreateDirectory(folder);
            if(GHash(path)!=before||File.Exists(Path.ChangeExtension(path,".json")))throw new IOException("Конфликт версии");
            var next=Path.Combine(dir,"index.next");
            var saved=Path.Combine(dir,"previous.cvb");
            var drop=indexChanged&&originalIndexAbsent&&revised=="";
            if(indexChanged&&!drop)File.WriteAllText(next,revised,Encoding.Unicode);
            var cvbAfter=!indexChanged?cvbBefore:drop?"NEW":GHash(next);
            File.WriteAllText(meta,Json(new{path,before,after,active,cvbBefore,cvbAfter}));
            bool committed=false;
            if(remove)File.Move(path,backup);
            else if(before=="NEW")File.Move(staged,path);
            else File.Replace(staged,path,backup);
            try{
                if(GHash(path)!=after||before!="NEW"&&GHash(backup)!=before)throw new IOException("Несовпадение SHA-256");
                if(!remove&&(VBText(path)!=source||VBRefs(project,path).GetRawText()!=xref!.Value.GetRawText()))
                    throw new IOException("Контрольное чтение WinCC не совпало");
                if(indexChanged){
                    Directory.CreateDirectory(Path.GetDirectoryName(cvb)!);
                    if(GHash(cvb)!=cvbBefore)throw new IOException("Изменился индекс CVB");
                    if(drop)File.Move(cvb,saved);
                    else if(cvbBefore=="NEW")File.Move(next,cvb);
                    else File.Replace(next,cvb,saved);
                    committed=true;
                    if(GHash(cvb)!=cvbAfter||IndexText(cvb)!=revised||cvbBefore!="NEW"&&GHash(saved)!=cvbBefore)
                        throw new IOException("Проверка CVB");
                }
            }catch{
                if(committed&&GHash(cvb)==cvbAfter){
                    if(drop)File.Move(saved,cvb);
                    else if(cvbBefore=="NEW")File.Move(cvb,next);
                    else File.Replace(saved,cvb,next);
                }
                if(remove)File.Move(backup,path);
                else if(GHash(path)==after){
                    if(before=="NEW")File.Move(path,staged);
                    else File.Replace(backup,path,staged);
                }
                throw;
            }
            return Json(new{file,before,after,verified=true,backupId=id,compiler,xref,requiresScreenBinding=bac&&native==null&&!remove,native,calendarMode,registered=enable,indexChanged});
        }finally{
            File.Delete(Path.Combine(dir,"index.next"));File.Delete(input);File.Delete(staged);
            if(!Directory.EnumerateFileSystemEntries(dir).Any())Directory.Delete(dir);
        }
    }
}
