using System.ComponentModel;
using System.Text.Json;
using System.Text.RegularExpressions;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    // A comment in a clear BAC carries the schedule. The compiled copy lives on the selected PDL.
    const string BacMark="' @WinCC.Mcp.ScreenTrigger.v1 ";
    static GTime[] BacTimes(string code,out string body){
        body=code;
        if(!code.StartsWith(BacMark,StringComparison.Ordinal))return [];
        int end=code.IndexOf('\n');
        if(end<0)throw new McpException("Повреждена запись ScreenTrigger");
        var t=JsonSerializer.Deserialize<GTime>(code[BacMark.Length..end]);
        CheckBac([t!]);
        body=code[(end+1)..];
        return [t!];
    }
    static void CheckBac(GTime[] list){
        if(list.Length==0)return;
        if(list.Length!=1||list[0] is not {} t||t.name==null||!Regex.IsMatch(t.name,@"\A[A-Za-z_][A-Za-z_0-9]{0,19}\z")||
            !ValidDate(t)||t.type is not (1 or 2)||t.cycleType!=1||t.cycle is <1 or >15||t.hour!=0||t.minute!=0||t.second!=0||t.day!=0||
            t.tag==null||(t.type==2?t.tag!="":string.IsNullOrWhiteSpace(t.tag)||t.tag!=t.tag.Trim()||t.tag.Length>128||t.tag.Any(char.IsControl)))
            throw new McpException("BAC ScreenTrigger поддерживает один тег или цикл, cycleType=1. [] отключает.");
    }
    static string BacBody(string code){
        var match=Regex.Match(code,@"\A\s*(?:Option\s+Explicit[ \t]*\r?\n\s*)?Function[ \t]+action[ \t]*(?:\([ \t]*\))?[ \t]*\r?\n(?<body>[\s\S]*?)^[ \t]*End[ \t]+Function\s*\z",RegexOptions.IgnoreCase|RegexOptions.Multiline);
        if(!match.Success)throw new McpException("Для экрана нужна одна многострочная Function action() без внешнего кода.");
        return match.Groups["body"].Value;
    }
    [McpServerTool(Name="wincc_bac_bind_screen",Destructive=true),Description("Скомпилировать снимок тела .bac с расписанием ScreenTrigger на одном экране копии. Выполняется пока открыт PDL. После правки BAC повторите привязку. [] и повторная привязка отключают. Требует hash BAC. Без expectedHash только проверка, для записи передать SHA-256 PDL.")]
    public static string BacBindScreen(string project,string file,string screen,string bacHash,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);DesignerProject(project);
        if(Ext(file)!=".bac")throw new McpException("Нужен .bac");
        string path=GlobalPath(project,file);
        var times=BacTimes(VBText(path),out var body);
        if(NativeFile(path).Length>0)throw new McpException("Нативный BAC не требует привязки к экрану");
        if(GHash(path)!=bacHash)throw new McpException("Версия .bac изменилась");
        string name="McpBac_"+Path.GetFileNameWithoutExtension(file);
        object? trigger=null;
        string code="";
        if(times.Length==1){
            var t=times[0];
            trigger=t.type==1?(object)new{type=1,tags=new[]{new{tag=t.tag,cycle=t.cycle}}}:new{type=2,cycle=t.cycle};
            code="' MCP BAC "+name+" "+bacHash+"\r\nDim action\r\n"+BacBody(body)+"\r\nVisible_Trigger = False";
        }
        var op=JsonSerializer.SerializeToElement(new{op="bacScreen",name,code,trigger});
        var result=GraphicJob(project,screen,[op],expectedHash,"");
        return Json(new{file,activity="screenOnly",bacHash,name,triggers=times,graphics=JsonSerializer.Deserialize<JsonElement>(result)});
    });
}
