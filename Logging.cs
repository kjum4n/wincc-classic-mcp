using System.ComponentModel;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_comap_runtime",ReadOnly=true),Description("Прочитать MessageCount и все пять строк Msg* в Runtime на открытой копии. Требуются два совпадающих снимка. Без записи.")]
    public static async Task<string> ComapRuntime(string project,string model,string prefix="",string encoding="cp1251"){
        using var schema=JsonDocument.Parse(ComapDecode(model,prefix,null,[],encoding));
        var names=schema.RootElement.GetProperty("points").EnumerateArray().Select(x=>x.GetProperty("name").GetString()!).ToArray();
        async Task<Dictionary<string,JsonElement>> Read(){
            var data=new Dictionary<string,JsonElement>();
            foreach(var batch in names.Chunk(32)){
                using var snapshot=JsonDocument.Parse(await RuntimeObserve(project,tags:batch,direct:true));
                var values=snapshot.RootElement.GetProperty("samples")[0].GetProperty("tags");
                foreach(var n in batch)data[n]=values.GetProperty(n).Clone();
            }
            return data;
        }
        var first=await Read();
        var second=await Read();
        if(names.Any(n=>first[n].GetRawText()!=second[n].GetRawText()))
            throw new McpException("Снимки ComAp различаются, повторите чтение.");
        return ComapDecode(model,prefix,JsonSerializer.SerializeToElement(second),null,encoding);
    }

    [McpServerTool(Name="wincc_comap_decode",ReadOnly=true),Description("Расшифровка пяти строк симулятора. values содержит MessageCount и Msg* из gateway или runtime_observe с префиксом. Для симулятора вместо values передайте messages и получите points.")]
    public static string ComapDecode(string model,string prefix="",JsonElement? values=null,string[]? messages=null,string encoding="cp1251"){
        if((values==null)==(messages==null))throw new McpException("Укажите либо values, либо messages");
        return DesignerWorker(new{model,prefix,values,messages,encoding},"simulation.py").GetRawText();
    }
    [McpServerTool(Name="wincc_simulator_plan",ReadOnly=true),Description("Виртуальные группы kind=sim с constant, sine, ramp, triangle, square, sequence и outages. Возвращает changes для tag_import. Запуск через device_gateway start с тем же profile.")]
    public static string SimulatorPlan(JsonElement profile){
        if(profile.GetProperty("sources").EnumerateArray().Any(s=>s.GetProperty("kind").GetString()!="sim")||profile.TryGetProperty("enableWrites",out _))throw new McpException("Только виртуальные источники без команд");
        return DevicePlan(profile);
    }
    [McpServerTool(Name="wincc_logging_import"),Description("Проверка и добавление архивов, циклических тегов и битовых сообщений ODK на остановленной копии. plan содержит archives, tags, alarms. Сначала без expectedHash, затем с planHash. Конфликты блокируют создание.")]
    public static string LoggingImport(string project,JsonElement plan,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        return DesignerWorker(new{project,lab,sdk,bin=Bin,plan,expectedHash},"logging_ops.py").GetRawText();
    });
    [McpServerTool(Name="wincc_logging_history",ReadOnly=true),Description("ODK Runtime. Для Tag Logging задайте archive, tag, seconds (1–600). Без пары имён возвращает события Alarm Logging из последней тысячи записей, alarmId=0 для всех. Время местное.")]
    public static string LoggingHistory(string project,string archive="",string tag="",int seconds=60,int alarmId=0){
        project=Path.GetFullPath(project);
        LabProject(project);
        int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        return DesignerWorker(new{project,sdk,bin=Bin,archive,tag,seconds,alarmId},"logging_ops.py").GetRawText();
    }
}
