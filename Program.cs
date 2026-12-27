using System.ComponentModel;
using System.Text;
using System.Text.RegularExpressions;
using System.Text.Json;
using Microsoft.Win32;
using ModelContextProtocol.Server;

Encoding.RegisterProvider(CodePagesEncodingProvider.Instance);
if(args is ["--test-router"]){Classic.TestRouter();return;}
Classic.AuditOnly = args is ["--ssh-audit"];
if(args.Length != 0 && !Classic.AuditOnly) throw new ArgumentException("Unknown profile");
var options = new McpServerOptions {
    ServerInfo = new() { Name="wincc-classic", Version="0.30.0" },
    ToolCollection = new()
};
foreach (var method in typeof(Classic).GetMethods().Where(m=>m.IsDefined(typeof(McpServerToolAttribute),false)))
{
    var tool = McpServerTool.Create(method);
    if(!Classic.AuditOnly || Classic.RemoteTools.Contains(tool.ProtocolTool.Name))
        options.ToolCollection.Add(tool);
}
await using var server = McpServer.Create(new StdioServerTransport("wincc-classic"), options);
await server.RunAsync();

static partial class Classic
{
    static string Json(object value)=>JsonSerializer.Serialize(value);
    static readonly string[] scripts = [".vbs",".bmo",".bac",".fct",".pas",".c",".h",".bas"];
    static readonly string[] types = [..scripts,".pdl",".fpt",".mcp",".emf",".bmp",".wmf",".png"];
    static string Ext(string file)=>Path.GetExtension(file).ToLowerInvariant();
    static string Root(string project)
    {
        if (!Path.IsPathFullyQualified(project) || project.StartsWith(@"\\") ||
            Ext(project)!=".mcp" || !File.Exists(project) || project[2..].Contains(':'))
            throw new ArgumentException("Укажите полный локальный путь к файлу проекта WinCC .mcp");
        var dir = new FileInfo(project).Directory!;
        if(dir.Parent==null || new DriveInfo(dir.Root.FullName).DriveType!=DriveType.Fixed)
            throw new ArgumentException("Нужна папка проекта на локальном диске");
        for(var d=dir;d!=null;d=d.Parent)
            if(d.Attributes.HasFlag(FileAttributes.ReparsePoint)) throw new IOException("Ссылка в пути проекта");
        return dir.FullName;
    }
    static IEnumerable<string> Files(string root)=>Directory.EnumerateFiles(root,"*",new EnumerationOptions {
        RecurseSubdirectories=true, AttributesToSkip=FileAttributes.ReparsePoint, IgnoreInaccessible=false
    }).Where(f=>types.Contains(Ext(f))).OrderBy(f=>f,StringComparer.OrdinalIgnoreCase);
    [McpServerTool(Name="wincc_environment",ReadOnly=true), Description("Проверить локальные компоненты WinCC и COM в обеих ветвях реестра без запуска программ.")]
    public static string EnvironmentInfo()=>Json(new[]{RegistryView.Registry32,RegistryView.Registry64}.Select(view=>{
        using var cr=RegistryKey.OpenBaseKey(RegistryHive.ClassesRoot,view);
        using var lm=RegistryKey.OpenBaseKey(RegistryHive.LocalMachine,view);
        using var key=lm.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall");
        var products=key?.GetSubKeyNames().Select(id=>{
            using var app=key.OpenSubKey(id);
            return app?.GetValue("DisplayName") as string;
        }).Where(n=>n!=null && Regex.IsMatch(n,"WinCC|Siemens.*ODK",RegexOptions.IgnoreCase)).ToArray();
        return new {view=view.ToString(),products,libraries=DesignerDiscovery.Libraries(cr).ToArray(),progIds=cr.GetSubKeyNames().Where(n=>Regex.IsMatch(n,@"^(WinCC|HMIGO|GraCS|GraphicsDesigner|CCProject|HMIProject)",RegexOptions.IgnoreCase)).ToArray()};
    }));

    [McpServerTool(Name="wincc_inventory",ReadOnly=true), Description("Состав папки проекта. project — полный путь к .mcp, extension — например .pdl. По 100 файлов.")]
    public static string Inventory(string project,string extension="",int offset=0)
    {
        var root=Root(project);
        var all=Files(root).Where(f=>extension==""||Ext(f)==extension.ToLowerInvariant()).ToArray();
        return Json(new {total=all.Length,counts=all.GroupBy(Ext).ToDictionary(g=>g.Key,g=>g.Count()),
            files=all.Skip(offset).Take(100).Select(f=>new {path=Path.GetRelativePath(root,f),size=new FileInfo(f).Length})});
    }

    [McpServerTool(Name="wincc_read_script",ReadOnly=true), Description("Прочитать текст скрипта из проекта .mcp по относительному пути. Нумерация с 1.")]
    public static string Script(string project,string path,int startLine=1)
    {
        ArgumentOutOfRangeException.ThrowIfLessThan(startLine,1); var lines=Read(ScriptFile(project,path)).ReplaceLineEndings("\n").Split('\n');
        return Json(new {total=lines.Length,startLine,lines=lines.Skip(Math.Max(1,startLine)-1).Take(100).Select(l=>l[..Math.Min(l.Length,500)])});
    }
    static string Read(string file)=>Decode(file).Text;
}
