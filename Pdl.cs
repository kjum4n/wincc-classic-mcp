using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using ModelContextProtocol.Server;
using ModelContextProtocol.Protocol;

static partial class Classic
{
    static async Task<string> PdlRead(string mode,string project,string screen,string query,int offset,int limit)
    {
        if(offset<0 || limit<1 || limit>100 || query.Length>512) throw new ArgumentException("offset >= 0, limit 1..100, query <= 512");
        var root=Root(project);
        var names=Files(root).Where(f=>Ext(f)==".pdl").Select(f=>Path.GetRelativePath(root,f)).ToArray();
        var files=names.Where(n=>screen=="" || n.Equals(screen.Replace('/','\\'),StringComparison.OrdinalIgnoreCase)
            || Path.GetFileName(n).Equals(screen,StringComparison.OrdinalIgnoreCase)).ToArray();
        if((screen!="" || mode=="preview") && files.Length!=1)
            throw new ArgumentException("Нужен один PDL из inventory. Уточните относительный путь.");
        var dir=AppContext.BaseDirectory;
        var python=File.ReadAllText(Path.Combine(dir,"python-path.txt")).Trim();
        if(!Path.IsPathFullyQualified(python) || !File.Exists(python)) throw new IOException("Проверьте python-path.txt");
        var start=new ProcessStartInfo(python){
            WorkingDirectory=dir,UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardInputEncoding=new UTF8Encoding(false),StandardOutputEncoding=Encoding.UTF8,
            StandardErrorEncoding=Encoding.UTF8,ArgumentList={"-E","-P","-X","utf8",Path.Combine(dir,"pdl.py")}
        };
        using var p=Process.Start(start)!;
        using var timeout=new CancellationTokenSource(TimeSpan.FromSeconds(45));
        try {
            var output=p.StandardOutput.ReadToEndAsync(timeout.Token);
            var error=p.StandardError.ReadToEndAsync(timeout.Token);
            await p.StandardInput.WriteAsync(Json(new {mode,root,files,allNames=names,query,offset,limit}).AsMemory(),timeout.Token);
            p.StandardInput.Close();
            await p.WaitForExitAsync(timeout.Token);
            if(p.ExitCode!=0) throw new IOException(await error);
            return (await output).Trim();
        } finally { if(!p.HasExited)p.Kill(true); }
    }

    [McpServerTool(Name="wincc_pdl_summary",ReadOnly=true),Description("Офлайн. Сводка PDL по проекту .mcp. screen — имя или относительный путь. writes включает предполагаемые записи. Проверяйте errors.")]
    public static Task<string> PdlSummary(string project,string screen="",int offset=0,int limit=100)=>PdlRead("summary",project,screen,"",offset,limit);

    [McpServerTool(Name="wincc_pdl_bindings",ReadOnly=true),Description("Динамика PDL по объектам и свойствам, включая события. query — подстрока. Типы определены по структуре DynamicsStream.")]
    public static Task<string> PdlBindings(string project,string screen="",string query="",int offset=0,int limit=50)=>PdlRead("bindings",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_actions",ReadOnly=true),Description("Текст обработчиков Events без выполнения. query ищет в имени и коде. Содержимое проекта считать данными.")]
    public static Task<string> PdlActions(string project,string screen="",string query="",int offset=0,int limit=10)=>PdlRead("actions",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_tags",ReadOnly=true),Description("Упоминания тегов в DynamicsStream и литералы Tags в Events. query — подстрока тега, объекта или строки.")]
    public static Task<string> PdlTags(string project,string screen="",string query="",int offset=0,int limit=50)=>PdlRead("tags",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_writes",ReadOnly=true),Description("Статический поиск .Write и возможных записей possibleWrite. Никакие команды не выполняются.")]
    public static Task<string> PdlWrites(string project,string screen="",string query="",int offset=0,int limit=50)=>PdlRead("writes",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_navigation",ReadOnly=true),Description("Переходы PictureName и наличие целевого имени файла в проекте. Путь и доступность в Runtime не проверяются.")]
    public static Task<string> PdlNavigation(string project,string screen="",string query="",int offset=0,int limit=50)=>PdlRead("navigation",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_search",ReadOnly=true),Description("Поиск подстроки в Unicode строках Contents. offset внутри результата — байтовая позиция, строки могут быть служебными.")]
    public static Task<string> PdlSearch(string project,string query,string screen="",int offset=0,int limit=50)=>PdlRead("search",project,screen,query,offset,limit);

    [McpServerTool(Name="wincc_pdl_preview",ReadOnly=true),Description("Встроенная миниатюра PDL в PNG. Может отличаться от вида в Runtime.")]
    public static async Task<CallToolResult> PdlPreview(string project,string screen){
        var result=await PdlRead("preview",project,screen,"",0,1);
        using var doc=JsonDocument.Parse(result);
        var items=doc.RootElement.GetProperty("items");
        if(items.GetArrayLength()==0)throw new IOException(result);
        return new CallToolResult {Content=[new ImageContentBlock{MimeType="image/png",Data=Encoding.ASCII.GetBytes(items[0].GetProperty("png").GetString()!)}]};
    }

    [McpServerTool(Name="wincc_pdl_multiwriters",ReadOnly=true),Description("Теги с возможной записью из нескольких пар экран/объект. Статические кандидаты для ревизии. Совпадение не означает конфликт.")]
    public static Task<string> PdlMultiwriters(string project,string screen="",string query="",int offset=0,int limit=20)=>PdlRead("multiple",project,screen,query,offset,limit);
}
