using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_runtime_observe",ReadOnly=true),Description("objects — имена объектов активного экрана или Window/Child для проверки геометрии и анимаций. Снимки работающей копии WinCC, без активации. для чтения только тегов screen можно опустить, для контролов укажите имя активного экрана без .pdl, tags — теги, table — OnlineTable, controls — OnlineTrend/OnlineTable. Последние 12 строк, текущие индексы серий, качество тегов. По умолчанию кэш, direct=true запрашивает актуальное значение через Read(1). Без записи.")]
    public static async Task<string> RuntimeObserve(string project,string screen="",string[]? tags=null,string table="",string[]? controls=null,int samples=1,int intervalMs=1000,string[]? objects=null,bool direct=false){
        objects??=[];
        project=Path.GetFullPath(project);
        LabProject(project);
        tags??=[];controls??=[];
        if(samples<1||samples>12||intervalMs<200||intervalMs>10000||(samples-1)*intervalMs>20000||
           objects.Length>20||objects.Length>0&&screen==""||tags.Length>32||controls.Length>8||(screen==""&&(controls.Length!=0||table!=""||tags.Length==0))||
           objects.Concat(tags).Concat(controls).Append(screen==""?"project":screen).Append(table==""?"table":table).Any(x=>string.IsNullOrWhiteSpace(x)||x.Length>128||x.Contains('|')||x.Any(char.IsControl)))
            throw new ArgumentException("Проверьте имена и интервалы. До 32 тегов, 8 контролов, 12 снимков за 20 с.");
        var si=new ProcessStartInfo(Path.Combine(AppContext.BaseDirectory,"RuntimeRead.exe")){
            WorkingDirectory=Bin,UseShellExecute=false,CreateNoWindow=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=Encoding.UTF8,
            ArgumentList={project,screen,table==""?"-":table,samples.ToString(),intervalMs.ToString(),string.Join("|",controls),string.Join("|",objects)}
        };
        si.Environment["WINCC_MCP_DIRECT"]=direct?"1":"0";
        foreach(var t in tags)si.ArgumentList.Add(t);
        using var p=Process.Start(si)!;
        var data=p.StandardOutput.ReadToEndAsync();var error=p.StandardError.ReadToEndAsync();
        using var timeout=new CancellationTokenSource(35000);
        try{await p.WaitForExitAsync(timeout.Token);}
        catch(OperationCanceledException){if(!p.HasExited)p.Kill();throw new TimeoutException("Runtime COM");}
        if(p.ExitCode!=0)throw new IOException(await error);
        return JsonSerializer.Deserialize<JsonElement>(await data).GetRawText();
    }
}
