using System.Text.Json;
using System.Text.RegularExpressions;
using ModelContextProtocol;

static partial class Classic {
    static string CalendarStatus(GTime[]? actual,bool filter,bool oldEncoding=false)=>filter?"vbsFilter":oldEncoding?"legacyUnverified":
        actual?.Any(t=>t.type>2)==true?"native":"none";
    const string CalendarMark="' @WinCC.Mcp.Calendar.v1 ";
    const string CalendarEnd="' @WinCC.Mcp.EndCalendar\r\n";
    static GTime[] CalendarTick()=>[new("McpCalendarTick",2,cycle:1,cycleType:1)];
    static string CalendarCode(string source,string file,GTime[] plan){
        CheckNative(plan);
        if(plan.Length==0||plan.Any(t=>t.type<=2))
            throw new McpException("Календарное расписание используйте в отдельном BAC");
        if(source.Contains(CalendarMark)||source.Contains(CalendarEnd)||source.Contains("mcpSched",StringComparison.OrdinalIgnoreCase))
            throw new McpException("Префикс mcpSched зарезервирован для календаря");
        var m=Regex.Match(source,@"(?im)^[ \t]*Function[ \t]+action[ \t]*(?:\([ \t]*\))?[ \t]*\r\n");
        if(!m.Success)throw new McpException("Нужна многострочная Function action()");
        string key="WinCC.Mcp.Calendar."+Path.GetFileNameWithoutExtension(file);
        var rules=plan.Select(t=>"(Minute(mcpSchedTime)="+t.minute+" And Second(mcpSchedTime)="+t.second+
            (t.type>=128?" And Hour(mcpSchedTime)="+t.hour:"")+
            (t.type==256?" And Weekday(mcpSchedTime,1)="+(1+t.day):"")+")");
        string lines=string.Join(" Or _\r\n    ",rules);
        var body=string.Join("\r\n",new[]{
            CalendarMark+Json(plan),
            "Dim mcpSchedTime, mcpSchedLast, mcpSchedKey",
            "mcpSchedTime = Now",
            "If Not ("+lines+") Then Exit Function",
            "mcpSchedKey = \""+key+"\"",
            "On Error Resume Next",
            "Err.Clear",
            "mcpSchedLast = HMIRuntime.DataSet(mcpSchedKey).Value",
            "If Err.Number <> 0 Then",
            " Err.Clear",
            " HMIRuntime.DataSet.Add mcpSchedKey, 0",
            "End If",
            "On Error GoTo 0",
            "If mcpSchedLast = CDbl(mcpSchedTime) Then Exit Function",
            "HMIRuntime.DataSet(mcpSchedKey).Value = CDbl(mcpSchedTime)",
            CalendarEnd});
        return source.Insert(m.Index+m.Length,body);
    }
    static GTime[] ReadCalendar(string file,string raw,GTime[] stored,out string source){
        source=raw;
        int i=raw.IndexOf(CalendarMark,StringComparison.Ordinal);
        if(i<0)return stored;
        int end=raw.IndexOf(CalendarEnd,i,StringComparison.Ordinal);
        if(end<0||!stored.SequenceEqual(CalendarTick()))throw new McpException("Повреждён календарь");
        var plan=JsonSerializer.Deserialize<GTime[]>(raw[(i+CalendarMark.Length)..raw.IndexOf('\n',i)])!;
        source=raw.Remove(i,end+CalendarEnd.Length-i);
        if(CalendarCode(source,file,plan)!=raw)throw new McpException("Проверка календарного кода не пройдена");
        return plan;
    }
}
