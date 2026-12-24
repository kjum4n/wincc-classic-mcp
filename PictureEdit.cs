using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using ModelContextProtocol.Server;
static partial class Classic
{
    static string ScreenPath(string project,string screen){
        if(string.IsNullOrWhiteSpace(screen)||screen.IndexOfAny(Path.GetInvalidFileNameChars())>=0||
           Ext(screen)!=".pdl"||screen.Length>128)throw new ArgumentException("Имя PDL без пути");
        var root=Root(project);
        return Files(root).Single(f=>Path.GetRelativePath(root,f).Equals(@"GraCS\"+screen,StringComparison.OrdinalIgnoreCase));
    }
    static void RequireClosed(){
        var state=Request("projects").GetAwaiter().GetResult();
        if(!state.TryGetProperty("state",out _) && state.TryGetProperty("stage",out var failure)){
            var detail=failure.GetString() switch {
                "missing_mixed_or_unsupported"=>"Проверьте наличие и версии dmclient.dll и PDLCSAPI.dll в WinCC 8.0 или 8.1.",
                "worker_missing"=>"Отсутствует исполняемый модуль ODK в каталоге MCP.",
                "timeout"=>"Data Manager не ответил вовремя.",
                _=>"Выполните wincc_odk_status."
            };
            throw new ModelContextProtocol.McpException($"Не удалось проверить, закрыт ли проект ({failure}). {detail} Изменения заблокированы.");
        }
        if(!state.TryGetProperty("state",out var s)||s.GetString()!="no_open_project" ||
            new[]{"WinCCExplorer","Grafexe","PDLRT"}.Any(n=>Process.GetProcessesByName(n).Length!=0))
            throw new ModelContextProtocol.McpException("Для офлайн-правки закройте проект, Explorer, Designer и Runtime");
    }
    [McpServerTool(Name="wincc_duplicate_picture",Destructive=false),Description("Копировать PDL под новым именем в GraCS закрытой копии. Внутренние ссылки остаются прежними. Не перезаписывает файлы.")]
    public static string DuplicatePicture(string project,string screen,string newName){
        lock(WriteLock){
            LabProject(project);
            CheckLabName(newName);
            RequireClosed();
            var file=ScreenPath(project,screen);
            var dest=Path.Combine(Path.GetDirectoryName(file)!,newName+".pdl");
            File.Copy(file,dest,false);
            return Json(new{screen=Path.GetFileName(dest),sha256=FileDigest(dest),verified=FileDigest(file)==FileDigest(dest)});
        }
    }

    [McpServerTool(Name="wincc_patch_picture",Destructive=false),Description("Экспериментальная точечная правка PDL в закрытой копии. mode direct для одной прямой привязки, navigation для PictureName или event для фрагмента Events. Равная длина UTF-16. Без expectedHash только предварительный просмотр. Передайте before для записи. Не компилирует WinCC.")]
    public static async Task<string> PatchPicture(string project,string screen,string mode,string find,string replacement,string expectedHash=""){
        var lab=LabProject(project);
        var file=ScreenPath(project,screen);
        if(mode=="navigation")ScreenPath(project,replacement);
        if(mode is not ("direct" or "event" or "navigation")||find.Length>240||find.Length!=replacement.Length)throw new ArgumentException("Режим или длина");
        if(new FileInfo(file).Length>64*1024*1024) throw new IOException("PDL > 64 MiB");
        var before=FileDigest(file);
        if(expectedHash!=""&&expectedHash!=before)throw new IOException("Обновите предварительный просмотр");
        var id=Guid.NewGuid().ToString("N");
        var tmp=Path.Combine(lab,id+".tmp");
        var backup=Path.Combine(lab,id+".bak");
        var dir=AppContext.BaseDirectory;
        var start=new ProcessStartInfo(File.ReadAllText(Path.Combine(dir,"python-path.txt")).Trim()){
            WorkingDirectory=dir,CreateNoWindow=true,UseShellExecute=false,RedirectStandardInput=true,
            RedirectStandardError=true,RedirectStandardOutput=true,StandardInputEncoding=new UTF8Encoding(false),
            StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8,
            ArgumentList={"-E","-P","-X","utf8",Path.Combine(dir,"patch_pdl.py")}
        };
        File.Copy(file,tmp,false);
        try{
            if(FileDigest(tmp)!=before)throw new IOException("Источник изменился");
            using var p=Process.Start(start)!;
            using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(30));
            var stdout=p.StandardOutput.ReadToEndAsync();
            var stderr=p.StandardError.ReadToEndAsync();
            try{
                await p.StandardInput.WriteAsync(Json(new{file=tmp,mode,old=find,value=replacement}));
                p.StandardInput.Close();
                await p.WaitForExitAsync(limit.Token);
                if(p.ExitCode!=0)throw new IOException((await stderr).Trim().Split('\n').Last());
            }finally{if(!p.HasExited)p.Kill(true);}
            var detail=JsonSerializer.Deserialize<JsonElement>(await stdout);
            var after=FileDigest(tmp);
            if(after!=detail.GetProperty("sha256").GetString()||before==after)throw new IOException("Проверка SHA-256 не пройдена");
            if(expectedHash=="")return Json(new{preview=true,before,after,detail});
            lock(WriteLock){
                RequireClosed();
                if(FileDigest(ScreenPath(project,screen))!=expectedHash)throw new IOException("Файл изменился");
                File.Replace(tmp,file,backup);
                if(FileDigest(file)!=after||FileDigest(backup)!=before)throw new IOException("Проверьте "+backup);
                return Json(new{preview=false,verified=true,before,after,backupId=id,detail,winccValidated=false});
            }
        }finally{if(File.Exists(tmp))File.Delete(tmp);}
    }
    [McpServerTool(Name="wincc_restore_picture",Destructive=false),Description("Восстановить PDL в копии по backupId из patch_picture и контрольным суммам before и after. Текущая версия сохраняется.")]
    public static string RestorePicture(string project,string screen,string backupId,string before,string after){
        lock(WriteLock){
            var lab=LabProject(project);
            if(!Guid.TryParseExact(backupId,"N",out _))throw new ArgumentException("backupId");
            var file=ScreenPath(project,screen);
            var backup=Path.Combine(lab,backupId+".bak");
            var undo=Guid.NewGuid().ToString("N");
            RequireClosed();
            if(new FileInfo(backup).Attributes.HasFlag(FileAttributes.ReparsePoint)||FileDigest(file)!=after||FileDigest(backup)!=before)throw new IOException("Версия не совпала");
            using(var fs=File.OpenRead(backup)){
                Span<byte> sig=stackalloc byte[8];fs.ReadExactly(sig);
                if(Convert.ToHexString(sig)!="D0CF11E0A1B11AE1")throw new IOException("Не PDL");
            }
            File.Replace(backup,file,Path.Combine(lab,undo+".bak"));
            return Json(new{verified=FileDigest(file)==before,backupId=undo,before=after,after=before});
        }
    }
}
