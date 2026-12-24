using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic
{
    static string WithDesigner(Func<string> work){
        lock(WriteLock){
            using var mutex=new Mutex(false,@"Local\WinCC.Mcp.Graphics");
            try{if(!mutex.WaitOne(0))throw new McpException("Graphics Designer занят другой операцией MCP");}
            catch(AbandonedMutexException){}
            try{return work();}
            catch(McpException){throw;}
            catch(Exception ex) when(ex is IOException or ArgumentException or UnauthorizedAccessException){
                throw new McpException(ex.Message);
            }finally{mutex.ReleaseMutex();}
        }
    }
    static string DesignerProject(string project){
        var lab=LabProject(project);
        var state=Request("graphics_check",project).GetAwaiter().GetResult();
        if(!state.TryGetProperty("ok",out var ok)||!ok.GetBoolean())
            throw new McpException("Откройте одну копию через wincc_open_lab с остановленным Runtime. "+state.GetRawText());
        var folder=Path.Combine(Path.GetDirectoryName(project)!,"GraCS");
        if(!Directory.Exists(folder)||File.GetAttributes(folder).HasFlag(FileAttributes.ReparsePoint))
            throw new IOException("Недоступный каталог GraCS");
        return lab;
    }
    [McpServerTool(Name="wincc_faceplate_types",ReadOnly=true),Description("Нативные типы .fpt и резервные .saf в GraCS текущей копии, с SHA256. Без изменения файлов.")]
    public static string FaceplateTypes(string project)=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        DesignerProject(project);
        var root=Path.Combine(Path.GetDirectoryName(project)!,"GraCS");
        var opts=new EnumerationOptions{RecurseSubdirectories=true,AttributesToSkip=FileAttributes.ReparsePoint,IgnoreInaccessible=false};
        var types=Directory.EnumerateFiles(root,"*",opts).Where(x=>Ext(x) is ".fpt" or ".saf")
            .OrderBy(x=>x).Select(x=>new{file=Path.GetRelativePath(root,x),backup=Ext(x)==".saf",
                rootLevel=Path.GetDirectoryName(x)==root,sha256=FileDigest(x)}).ToArray();
        return Json(new{types});
    });
    static string GraphicPath(string project,string screen){
        if(string.IsNullOrWhiteSpace(screen)||screen.Length>120||screen.StartsWith('@')||screen.StartsWith('.')||
           screen!=screen.Trim()||screen.IndexOfAny(Path.GetInvalidFileNameChars())>=0||Ext(screen) is not (".pdl" or ".fpt")||
           System.Text.RegularExpressions.Regex.IsMatch(screen,@"^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])\.",System.Text.RegularExpressions.RegexOptions.IgnoreCase))
            throw new ArgumentException("Нужно имя пользовательского файла .pdl или .fpt без пути");
        var file=Path.Combine(Path.GetDirectoryName(project)!,"GraCS",screen);
        if(File.Exists(file)&&File.GetAttributes(file).HasFlag(FileAttributes.ReparsePoint))throw new IOException("Ссылка PDL");
        return file;
    }
    static JsonElement DesignerWorker(object data,string script="graphics.py"){
        var dir=AppContext.BaseDirectory;
        var si=new ProcessStartInfo(File.ReadAllText(Path.Combine(dir,"python-path.txt")).Trim()){
            WorkingDirectory=dir,CreateNoWindow=true,UseShellExecute=false,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardInputEncoding=new UTF8Encoding(false),StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8,
            ArgumentList={"-E","-P","-X","utf8",Path.Combine(dir,script)}
        };
        using var proc=Process.Start(si)!;
        var stdout=proc.StandardOutput.ReadToEndAsync();
        var stderr=proc.StandardError.ReadToEndAsync();
        proc.StandardInput.Write(Json(data));
        proc.StandardInput.Close();
        if(!proc.WaitForExit((script=="tag_ops.py"||script=="logging_ops.py")?360000:120000)){
            if(!proc.HasExited)proc.Kill();
            if((script=="tag_ops.py"||script=="logging_ops.py"))throw new McpException("Тайм-аут ODK. Проверьте каталог перед повтором.");
            throw new McpException("Тайм-аут Designer. Проверьте открытые документы. Целевой PDL не заменён.");
        }
        if(proc.ExitCode!=0)throw new McpException(stderr.GetAwaiter().GetResult().Trim());
        return JsonSerializer.Deserialize<JsonElement>(stdout.GetAwaiter().GetResult());
    }
    static void DesignerIdle(string project){
        if(Process.GetProcessesByName("Grafexe").Length!=1)throw new McpException("Ожидается один экземпляр Designer");
        DesignerWorker(new{mode="idle",project=Path.GetFullPath(project)});
    }
    [McpServerTool(Name="wincc_archive_tags",ReadOnly=true),Description("Прочитать архивы и теги открытой копии WinCC 8.0 через локальный sqlcmd в режиме SELECT с проверкой пути MDF.")]
    public static string ArchiveTags(string project)=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        DesignerProject(project);
        return DesignerWorker(new{mode="archives",project}).GetRawText();
    });
    static string GraphicJob(string project,string screen,JsonElement[]? ops,string expectedHash,string source,
        string name="",string filter="",int offset=0,string restore="",bool export=false,int lcid=0,bool audit=false,bool recompile=false,string snapshotFile=""){
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        var target=GraphicPath(project,screen);
        bool existing=File.Exists(target);
        var suffix=Ext(screen);
        if(suffix==".fpt" && !existing)
            throw new McpException("Нужен существующий тип .fpt из GraCS. Создание типа через SaveAs даёт PDL.");
        if(source!="" && (suffix!=".pdl"||Ext(source)!=".pdl"))
            throw new McpException("Копирование доступно только для PDL");
        bool read=ops==null&&restore=="";
        if(existing&&source!="")throw new IOException("Целевой экран уже существует");
        if(read&&!existing)throw new IOException("Экран не найден");
        if(lcid<0||lcid>=64000||offset<0||filter.Length>256||name.Length>128)throw new ArgumentException("Параметры выборки");
        if(ops!=null&&(ops.Length>100||Json(ops).Length>262144||ops.Any(x=>x.ValueKind!=JsonValueKind.Object)))
            throw new ArgumentException("Не более 100 операций и 256 КиБ JSON");
        if(ops!=null)foreach(var op in ops){
            if(!op.TryGetProperty("op",out var kind)||kind.GetString()!="commandPanel")continue;
            foreach(string field in new[]{"stateTag","permitTag","requestTag"}){
                if(!op.TryGetProperty(field,out var tag)||tag.ValueKind!=JsonValueKind.String)
                    throw new McpException("Для панели требуется "+field);
                var key=tag.GetString()!;
                CheckLabName(key);
                var test=Request("command_word",project,key).GetAwaiter().GetResult();
                if(!test.TryGetProperty("ok",out var ok)||!ok.GetBoolean())
                    throw new McpException("Нужен внутренний тег WORD "+key);
            }
        }
        var origin=source==""?target:GraphicPath(project,source);
        var before=existing||source!=""?FileDigest(origin):"NEW";
        if(expectedHash!=""&&!String.Equals(expectedHash,before,StringComparison.OrdinalIgnoreCase))
            throw new IOException("Файл изменён. Повторите чтение или предпросмотр");
        var id=Guid.NewGuid().ToString("N");
        var tmp=Path.Combine(lab,"Mcp"+id+suffix);
        var backup=Path.Combine(lab,id+".bak");
        if(restore!=""){
            if(!existing||!Guid.TryParseExact(restore,"N",out _)||expectedHash=="")throw new IOException("Некорректный запрос восстановления");
            var meta=Path.Combine(lab,restore+".graphics.json");
            if(File.GetAttributes(meta).HasFlag(FileAttributes.ReparsePoint))throw new IOException("Ссылка");
            var info=JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(meta));
            origin=Path.Combine(lab,restore+".bak");
            if(File.GetAttributes(origin).HasFlag(FileAttributes.ReparsePoint)||
               !target.Equals(info.GetProperty("target").GetString(),StringComparison.OrdinalIgnoreCase)||
               before!=info.GetProperty("after").GetString()||FileDigest(origin)!=info.GetProperty("before").GetString())
                throw new IOException("Резервная копия или версия не совпадает");
        }
        try{
            if(snapshotFile!=""){File.Copy(snapshotFile,tmp,false);}else if(existing||source!=""){
                File.Copy(origin,tmp,false);
                if(FileDigest(tmp)!=(restore==""?before:FileDigest(origin)))throw new IOException("Ошибка копирования");
            }
            bool intact=snapshotFile!="" && ops?.Length==0;
            var result=DesignerWorker(new{mode=intact?"read":audit?"audit":export?"export":ops==null?"read":"edit",file=tmp,project,screen,name,filter,offset,lcid,recompile,operations=ops});
            if(intact)File.Copy(snapshotFile,tmp,true);
            if(read)return Json(new{screen,sha256=before,result});
            // Designer can mark a disposable verification copy dirty just by changing
            // the active vertex. Always commit the exact validated backup bytes.
            if(restore!=""){
                var manifest=JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(Path.Combine(lab,restore+".graphics.json")));
                File.Copy(origin,tmp,true);
                if(FileDigest(tmp)!=manifest.GetProperty("before").GetString())
                    throw new IOException("Контрольная сумма резервной копии изменилась");
            }
            var after=FileDigest(tmp);
            if(expectedHash=="")return Json(new{preview=true,screen,before,after,result});
            DesignerProject(project);
            DesignerIdle(project);
            if(GraphicPath(project,screen)!=target||File.Exists(target)!=existing||
                (existing&&FileDigest(target)!=before)||(source!=""&&FileDigest(GraphicPath(project,source))!=before)||
                FileDigest(tmp)!=after)throw new IOException("Конфликт версий перед сохранением");
            if(existing){
                File.WriteAllText(Path.Combine(lab,id+".graphics.json"),Json(new{target,before,after}));
                File.Replace(tmp,target,backup);
                if(FileDigest(backup)!=before)throw new IOException("Проверьте резервную копию "+backup);
            }else File.Move(tmp,target,false);
            if(FileDigest(target)!=after)throw new IOException("Контрольная сумма PDL не совпала");
            return Json(new{preview=false,verified=true,screen,before,after,backupId=existing?id:null,result});
        }finally{foreach(var ext in new[]{".pdl",".verify.pdl",".sav",".verify.sav",".fpt",".verify.fpt",".saf",".verify.saf",".fpt.pdl",".verify.fpt.pdl"}) File.Delete(Path.ChangeExtension(tmp,ext));}
    }
    [McpServerTool(Name="wincc_graphics_read",ReadOnly=true),Description("Открытая копия MCP, Runtime выключен. Прочитать экран .pdl или существующий тип .fpt (экспериментально) через скрытый Graphics Designer. Без name список до 100 объектов и свойства экрана, с точным name свойства, динамика и события объекта.")]
    public static string GraphicsRead(string project,string screen,string name="",string filter="",int offset=0,int lcid=0)
        =>WithDesigner(()=>GraphicJob(project,screen,null,"","",name,filter,offset,lcid:lcid));
    [McpServerTool(Name="wincc_graphics_edit",Destructive=true),Description("Для существующего .fpt экспериментально, только при поддержке COM. Пакет до 100 операций через Graphics Designer на открытой копии. Без expectedHash предпросмотр, для записи передайте before (NEW для пустого экрана). source — имя исходного PDL для нового дубликата. Пример [{\"op\":\"add\",\"name\":\"Box\",\"type\":\"HMIRectangle\",\"values\":{\"Left\":50,\"Top\":40}},{\"op\":\"set\",\"name\":\"Box\",\"values\":{\"Width\":100}}]. commandPanel (name,stateTag,permitTag,requestTag,x,y) запросы 1/2/4 только на внутренних WORD. status (name,stateTag,x,y,cycle,masks run=1 fault=2 blocked=4 remote=8), faceplate (name,picture=имя.pdl,prefix,x,y,width,height,update), nativeFaceplate (name,update,typeFile,values,unbind,bindings) для HMIFaceplateObject. equipment (stateTag,masks,kind pump/valve/fan/conveyor/pipe, name,tag,x,y,scale,step,cycle,color,runTag, для pipe points). svg (name,svg,x,y,scale) импортирует разметку в объекты. animate (name,tag,mode,step,start,span,cycle,pivot) задаёт rotate, moveX, moveY, blink, fill, width, height. Также series, alarmFilter, activeX, expression с result, dynamicScript, screen, move, arrange, bind, unbind, expression, script, link, unlink, duplicate, rename, group, ungroup, delete. Справка wincc_graphics_help.")]
    public static string GraphicsEdit(string project,string screen,JsonElement[] operations,string expectedHash="",string source="",int lcid=0)
        =>WithDesigner(()=>GraphicJob(project,screen,operations??throw new ArgumentException("operations"),expectedHash,source,lcid:lcid));
    [McpServerTool(Name="wincc_graphics_restore",Destructive=true),Description("Восстановить предыдущий PDL открытой копии по backupId и after из graphics_edit. Текущая версия также сохраняется.")]
    public static string GraphicsRestore(string project,string screen,string backupId,string after)
        =>WithDesigner(()=>GraphicJob(project,screen,null,after,"",restore:Guid.ParseExact(backupId,"N").ToString("N")));
    [McpServerTool(Name="wincc_graphics_check",ReadOnly=true),Description("Проверить сохранённый флаг Compiled C/VBS и CheckSyntax выражений на копии PDL. Весь экран с группами либо name. Код не запускается. recompile=true повторно передаёт код компилятору на временной копии. ")]
    public static string GraphicsCheck(string project,string screen,string name="",bool recompile=false)
        =>WithDesigner(()=>GraphicJob(project,screen,null,"","",name,audit:true,recompile:recompile));
    [McpServerTool(Name="wincc_graphics_help",ReadOnly=true),Description("Справка по полям и примерам операций Graphics Designer.")]
    public static string GraphicsHelp()=>File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"graphics.md"));
    [McpServerTool(Name="wincc_graphics_export",Destructive=false),Description("Экспортировать экран открытой копии как EMF из Graphics Designer и PNG рядом с папкой проекта. Без Runtime.")]
    public static string GraphicsExport(string project,string screen,int lcid=0)
        =>WithDesigner(()=>GraphicJob(project,screen,null,"","",export:true,lcid:lcid));
}
