using System.ComponentModel;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_calendar_audit",ReadOnly=true),
     Description("Прочитать .bac или .pas открытой копии и перечислить месяцы, в которых календарная дата отсутствует. Не прогнозирует перенос или пропуск события в Runtime. year — год проверки, years — от 1 до 8 лет.")]
    public static string CalendarAudit(string project,string file,int year,int years=1){
        if(Ext(file) is not (".bac" or ".pas") || year is <1971 or >3000 || years is <1 or >8 || year+years>3001)
            throw new McpException("Укажите BAC или PAS и период от 1 до 8 лет в пределах 1971–3000.");
        var doc=JsonSerializer.Deserialize<JsonElement>(GlobalRead(project,file));
        var triggers=Times(doc);
        var issues=new List<object>();
        foreach(var t in triggers.Where(t=>t.type is 512 or 1024)){
            if(!ValidDate(t))throw new McpException("Неизвестная структура календарной даты");
            for(int y=year;y<year+years;y++)
                for(int m=1;m<=12;m++){
                    if(t.type==1024&&m!=t.month)continue;
                    int last=DateTime.DaysInMonth(y,m);
                    if(t.dayOfMonth<=last)continue;
                    issues.Add(new {trigger=t.name,t.type,year=y,month=m,requestedDay=t.dayOfMonth,lastDay=last,
                        overflowDays=t.dayOfMonth-last,t.hour,t.minute,t.second});
                }
        }
        return Json(new{file,hash=doc.GetProperty("hash").GetString(),year,years,triggers,issues,
            runtimeObserved=false,scope="missingCalendarDatesOnly"});
    }
}
