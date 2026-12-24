using System.ComponentModel;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using ModelContextProtocol.Server;
static partial class Classic
{
    static string LabRoot=>Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),"WinCC.Mcp","Copies");
    static string FileDigest(string path){using var f=File.OpenRead(path);return Convert.ToHexString(SHA256.HashData(f));}
    static string LabProject(string project){
        var root=Root(project);
        var parent=Directory.GetParent(root)!;
        if(!string.Equals(parent.Parent?.FullName,LabRoot,StringComparison.OrdinalIgnoreCase) ||
           !Guid.TryParseExact(parent.Name,"N",out _) ||
           !File.Exists(Path.Combine(parent.FullName,"verified.json")) ||
           new FileInfo(project).Attributes.HasFlag(FileAttributes.ReparsePoint))
            throw new IOException("Для записи используйте копию wincc_clone_project");
        var manifest=Path.Combine(parent.FullName,"verified.json");
        if(new FileInfo(manifest).Attributes.HasFlag(FileAttributes.ReparsePoint))throw new IOException("Ссылка");
        var metadata=JsonSerializer.Deserialize<JsonElement>(File.ReadAllText(manifest));
        var recorded=metadata.TryGetProperty("copy",out var c)?c:metadata.GetProperty("project");
        if(!Path.GetFullPath(project).Equals(recorded.GetString(),StringComparison.OrdinalIgnoreCase))throw new IOException("Проверка пути проекта");
        return parent.FullName;
    }
    static readonly object WriteLock=new();
    [McpServerTool(Name="wincc_clone_project",Destructive=false),Description("Создать отдельную рабочую копию закрытого проекта .mcp. Проверка SHA-256 всех файлов. Ссылки и вложенные проекты запрещены.")]
    public static string CloneProject(string project){
        lock(WriteLock){
            RequireClosed();
            var root=Root(project);
            if(Path.GetRelativePath(root,LabRoot).Split(Path.DirectorySeparatorChar)[0]!=".." && Path.GetPathRoot(root)==Path.GetPathRoot(LabRoot))
                throw new IOException("Недопустимо копирование внутрь проекта");
            if(!File.Exists(Path.ChangeExtension(project,".mdf")) || !Directory.Exists(Path.Combine(root,"GraCS")))throw new IOException("Нет базы или GraCS");
            var entries=new List<string>();
            void Collect(string d){
                foreach(var e in Directory.EnumerateFileSystemEntries(d)){
                    var a=File.GetAttributes(e);
                    if(a.HasFlag(FileAttributes.ReparsePoint))throw new IOException("Ссылка в проекте");
                    if(entries.Count>=100000)throw new IOException("Более 100000 элементов");
                    entries.Add(e);
                    if(a.HasFlag(FileAttributes.Directory))Collect(e);
                }
            }
            Collect(root);
            if(entries.Count(f=>Ext(f)==".mcp")!=1)throw new IOException("Нужен один проект");
            var session=Path.Combine(LabRoot,Guid.NewGuid().ToString("N"));
            var target=Path.Combine(session,Path.GetFileName(root));
            Directory.CreateDirectory(target);
            var hashes=new Dictionary<string,string>();
            foreach(var item in entries){
                var rel=Path.GetRelativePath(root,item);
                var dest=Path.Combine(target,rel);
                if(Directory.Exists(item)){Directory.CreateDirectory(dest);continue;}
                File.Copy(item,dest,false);
                hashes.Add(rel,FileDigest(dest));
            }
            foreach(var pair in hashes)
                if(FileDigest(Path.Combine(root,pair.Key))!=pair.Value)throw new IOException("Источник изменился при копировании");
            var copy=Path.Combine(target,Path.GetFileName(project));
            File.WriteAllText(Path.Combine(session,"verified.json"),Json(new{project,copy,hashes}));
            return Json(new{project=copy,verified=hashes.Count,session});
        }
    }

    [McpServerTool(Name="wincc_edit_script",Destructive=false),Description("Точная замена уникального фрагмента текстового скрипта в копии. Без expectedHash выполняет предварительную проверку. Для сохранения передайте before как expectedHash. Код не исполняется.")]
    public static string EditScript(string project,string path,string find,string replacement,string expectedHash=""){
        lock(WriteLock){
            var lab=LabProject(project);
            if(string.IsNullOrWhiteSpace(find)||find==replacement||replacement.Length>100000||replacement.Any(c=>char.IsControl(c)&&!char.IsWhiteSpace(c)))throw new ArgumentException("Недопустимая замена");
            RequireClosed();
            var file=ScriptFile(project,path);
            var doc=Decode(file);
            var i=doc.Text.IndexOf(find,StringComparison.Ordinal);
            if(i<0 || doc.Text.LastIndexOf(find,StringComparison.Ordinal)!=i)throw new ArgumentException("Нужно ровно одно совпадение");
            byte[] bytes=[..doc.Bom,..doc.Codec.GetBytes(doc.Text[..i]+replacement+doc.Text[(i+find.Length)..])];
            if(bytes.Length>4194304)throw new IOException("Больше 4 МиБ");
            var before=Digest(doc.Raw);var after=Digest(bytes);
            if(expectedHash=="")return Json(new{preview=true,before,after,encoding=doc.Codec.WebName});
            if(before!=expectedHash)throw new IOException("Версия файла изменилась");
            var backup=Path.Combine(lab,Guid.NewGuid().ToString("N")+".bak");
            var tmp=backup+".tmp";
            File.WriteAllBytes(tmp,bytes);
            if(FileDigest(file)!=before)throw new IOException("Файл изменён извне");
            File.Replace(tmp,file,backup);
            if(FileDigest(backup)!=before||FileDigest(file)!=after)throw new IOException("Проверьте резервную копию "+backup);
            return Json(new{preview=false,before,after,backup,verified=true});
        }
    }
    static void CheckLabName(string name){
        if(!System.Text.RegularExpressions.Regex.IsMatch(name,@"\A[A-Za-z][A-Za-z0-9_]{0,39}\z") ||
            System.Text.RegularExpressions.Regex.IsMatch(name,@"^(CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])$",System.Text.RegularExpressions.RegexOptions.IgnoreCase))
            throw new ArgumentException("Имя из латинских букв, цифр и _, начиная с буквы");
    }
    [McpServerTool(Name="wincc_new_lab",Destructive=false),Description("Экспериментально. Создать пустой проект WinCC через GAPI в новой отдельной папке. Только при отсутствии открытого проекта. Без активации Runtime.")]
    public static async Task<string> NewLab(string name){
        CheckLabName(name);
        var session=Path.Combine(LabRoot,Guid.NewGuid().ToString("N"));
        var root=Path.Combine(session,name);
        Directory.CreateDirectory(root);
        var project=Path.Combine(root,name+".mcp");
        var result=await Request("create",project);
        bool files=File.Exists(project)&&File.Exists(Path.ChangeExtension(project,".mdf"));
        bool apiOk=result.GetProperty("ok").GetBoolean();
        bool verified=false;
        if(files && (apiOk || (result.TryGetProperty("stage",out var stage) && stage.GetString()=="GAPICreateNewProjectW"
            && result.TryGetProperty("code",out var code)&&code.GetInt32()==18))){
            var state=await Request("projects");
            if(state.TryGetProperty("items",out var list)&&list.GetArrayLength()==1&&
                project.Equals(list[0].GetProperty("name").GetString(),StringComparison.OrdinalIgnoreCase)){
                var tags=await Request("tags",project);
                verified=tags.GetProperty("ok").GetBoolean();
            }
        }
        if(verified)File.WriteAllText(Path.Combine(session,"verified.json"),Json(new{project,created=true}));
        return Json(new{project,verified,result,warning=verified&&!apiOk?"ODK вернул ошибку. Файлы проекта, открытый путь и чтение тегов проверены.":null});
    }
    [McpServerTool(Name="wincc_close_lab",Destructive=true),Description("Завершить WinCC для единственной открытой копии MCP, без выхода из Windows. Требует закрытых редакторов и неактивного Runtime.")]
    public static async Task<string> CloseLab(string project){
        LabProject(project);
        if(new[]{"WinCCExplorer","PDLRT","CCScriptEditor","CCProjectEditor","ScriptEditor","TagLogging","AlarmLogging"}.Any(n=>System.Diagnostics.Process.GetProcessesByName(n).Any(p=>!p.HasExited)))
            return Json(new{ok=false,stage="editor_or_runtime_running"});
        if(System.Diagnostics.Process.GetProcessesByName("Grafexe").Length>0)
            DesignerIdle(project);
        var result=await Request("close_lab",Path.GetFullPath(project));
        if(!result.GetProperty("ok").GetBoolean())return result.GetRawText();
        for(int n=0;n<15;n++){
            await Task.Delay(1000);
            var state=await Request("projects");
            if(state.TryGetProperty("state",out var s)&&s.GetString()=="no_open_project")
                return Json(new{ok=true,verified=true});
            if(!state.GetProperty("ok").GetBoolean())break;
        }
        return Json(new{ok=false,verified=false,stage="close_unconfirmed",result});
    }
    [McpServerTool(Name="wincc_open_lab",Destructive=false),Description("Открыть копию MCP через DMOpenProjectDocW и сверить путь по Data Manager. Не запускает Runtime.")]
    public static async Task<string> OpenLab(string project){
        LabProject(project);
        project=Path.GetFullPath(project);
        var result=await Request("open",project);
        if(!result.GetProperty("ok").GetBoolean())return result.GetRawText();
        var check=await Request("projects");
        return Json(new{result,check,verified=check.TryGetProperty("items",out var a)&&a.EnumerateArray().Any(x=>project.Equals(x.GetProperty("name").GetString(),StringComparison.OrdinalIgnoreCase))});
    }
    [McpServerTool(Name="wincc_create_internal_tag",Destructive=false),Description("Экспериментально. Создать один внутренний тег в открытой копии MCP и проверить перечислением тегов. bit, word, dword, float, double. Нет доступа к значениям.")]
    public static async Task<string> CreateInternalTag(string project,string name,string type){
        LabProject(project);
        CheckLabName(name);
        project=Path.GetFullPath(project);
        var result=await Request("internal",project,name,type);
        if(!result.GetProperty("ok").GetBoolean())return result.GetRawText();
        var check=await Request("tags",project,"",name);
        return Json(new{result,verified=check.TryGetProperty("items",out var a)&&a.EnumerateArray().Any(x=>name==x.GetProperty("name").GetString())});
    }
}
