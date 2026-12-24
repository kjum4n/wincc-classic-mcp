using System.ComponentModel;
using System.Diagnostics;
using System.Text.Json;
using System.Security.Principal;
using ModelContextProtocol.Server;

static partial class Classic
{
    static readonly string Bin=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),"Siemens","WinCC","bin");
    static readonly SemaphoreSlim Gate=new(1,1);

    static async Task<JsonElement> Request(string mode,string project="",string picture="",string filter="",int offset=0)
    {
        ArgumentOutOfRangeException.ThrowIfNegative(offset);
        if(filter.Length>512||filter.Contains('\0'))throw new ArgumentException("Недопустимый фильтр");
        var dm=Product("dmclient.dll");
        var pdl=Product("PDLCSAPI.dll");
        var designer=Product("grafexe.exe");
        int sdk=mode=="designer"||mode=="objects"?SelectSdk(dm,pdl,designer):SelectSdk(dm,pdl);
        if(sdk==0)return JsonSerializer.SerializeToElement(new{ok=false,stage="missing_mixed_or_unsupported",dm,pdl,designer});
        var exe=Path.Combine(AppContext.BaseDirectory,$"wincc{sdk}.exe");
        if(!File.Exists(exe))return JsonSerializer.SerializeToElement(new{ok=false,stage="worker_missing",sdk});
        var start=new ProcessStartInfo(exe){
            WorkingDirectory=Bin,CreateNoWindow=true,UseShellExecute=false,
            RedirectStandardOutput=true,RedirectStandardError=true
        };
        var common=Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.CommonProgramFilesX86),"Siemens");
        start.Environment["PATH"]=string.Join(";",Bin,Environment.SystemDirectory,Environment.GetFolderPath(Environment.SpecialFolder.Windows),Path.Combine(common,"Bin"),Path.Combine(common,"ACE","Bin"),Path.Combine(common,"CommonArchiving"));
        foreach(var arg in new[]{mode,project,picture,filter,offset.ToString()})start.ArgumentList.Add(arg);
        if(!await Gate.WaitAsync(15000))return JsonSerializer.SerializeToElement(new{ok=false,stage="busy"});
        try{
            using var process=Process.Start(start)!;
            var output=process.StandardOutput.ReadToEndAsync();
            var errors=process.StandardError.ReadToEndAsync();
            using var limit=new CancellationTokenSource(TimeSpan.FromSeconds(mode is "create" or "open" or "close_lab" ? 120 : 20));
            try{await process.WaitForExitAsync(limit.Token);}
            catch(OperationCanceledException){
                if(!process.HasExited)process.Kill();
                return JsonSerializer.SerializeToElement(new{ok=false,stage="timeout",mode});
            }
            await errors;
            if(process.ExitCode!=0)return JsonSerializer.SerializeToElement(new{ok=false,stage="worker_exit",code=process.ExitCode.ToString("X8")});
            return JsonSerializer.Deserialize<JsonElement>(await output);
        }finally{Gate.Release();}
    }

    [McpServerTool(Name="wincc_odk_status",ReadOnly=true),Description("Проверить WinCC Classic 8.0/8.1, загрузку x86 ODK, членство в группе и соединение Data Manager. Не открывает проект.")]
    public static async Task<string> OdkStatus(){
        using var me=WindowsIdentity.GetCurrent();
        bool? hmi=null;
        try{hmi=new WindowsPrincipal(me).IsInRole((SecurityIdentifier)new NTAccount(Environment.MachineName,"SIMATIC HMI").Translate(typeof(SecurityIdentifier)));}
        catch(IdentityNotMappedException){}
        var modules=new[]{"dmclient.dll","PDLCSAPI.dll","WinCCExplorer.exe","grafexe.exe"}.Select(n=>Path.Combine(Bin,n)).Select(f=>new{file=f,version=File.Exists(f)?FileVersionInfo.GetVersionInfo(f).FileVersion:null});
        var probe=await Request("probe");
        JsonElement? connection=probe.GetProperty("ok").GetBoolean()?await Request("projects"):null;
        return Json(new{selectedSdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll")),modules,hmi,explorerRunning=Process.GetProcessesByName("WinCCExplorer").Length>0,designerRunning=Process.GetProcessesByName("grafexe").Length>0,probe,connection});
    }

    [McpServerTool(Name="wincc_designer_api",ReadOnly=true),Description("Справочник COM из установленного Grafexe.exe. Поиск по типу и члену. invoke 1 метод, 2 чтение, 4/8 запись, 0 тип. Страницы по 100. Не открывает WinCC.")]
    public static async Task<string> DesignerApi(string filter="",int offset=0)=>(await Request("designer",filter:filter,offset:offset)).GetRawText();

    [McpServerTool(Name="wincc_open_projects",ReadOnly=true),Description("Перечислить уже открытые проекты WinCC 8.0/8.1 через DMEnumOpenedProjectsW. Не запускает Runtime.")]
    public static async Task<string> OpenProjects()=> (await Request("projects")).GetRawText();

    [McpServerTool(Name="wincc_project_tags",ReadOnly=true),Description("Имена и ID тегов открытого проекта через DMEnumVariablesW. project — локальный полный путь .mcp из wincc_open_projects. По 100 записей. Без чтения значений.")]
    public static async Task<string> ProjectTags(string project,string filter="",int offset=0){
        Root(project);
        return (await Request("tags",Path.GetFullPath(project),"",filter,offset)).GetRawText();
    }

    [McpServerTool(Name="wincc_picture_objects",ReadOnly=true),Description("Экспериментально. Имена объектов уже открытого экрана Graphics Designer через PDLCSEnumObjListW. picture — имя с .pdl, без каталогов. Поле id не применяется.")]
    public static async Task<string> PictureObjects(string project,string picture,string filter="",int offset=0){
        Root(project);
        if(string.IsNullOrWhiteSpace(picture)||picture.IndexOfAny(Path.GetInvalidFileNameChars())>=0||Ext(picture)!=".pdl"||picture.Length>250)
            throw new ArgumentException("Укажите имя экрана, например Overview.pdl");
        if(Process.GetProcessesByName("grafexe").Length==0)return Json(new{ok=false,stage="designer_not_running"});
        return (await Request("objects",Path.GetFullPath(project),picture,filter,offset)).GetRawText();
    }
}
