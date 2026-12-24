using System.ComponentModel;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    [McpServerTool(Name="wincc_simulator_model",ReadOnly=true),Description("Создать источник sim для профиля шлюза. model=genset или pump. Мощность в кВт, расход в м³/ч, давление в барах. limits задаёт пороговые выходы.")]
    public static string SimulatorModel(string model,string prefix,string group,double ratedPower,double rampSeconds=3,double ratedFlow=100,double ratedPressure=6,JsonElement[]? limits=null){
        var source=DesignerWorker(new{model,prefix,group,ratedPower,rampSeconds,ratedFlow,ratedPressure,limits=limits??[],pollMs=100},"models.py");
        DevicePlan(JsonSerializer.SerializeToElement(new{connection="CheckModel",port=15537,sources=new[]{source}}));
        return source.GetRawText();
    }
    [McpServerTool(Name="wincc_simulator_command"),Description("Только для виртуальной модели в активном локальном шлюзе. start, stop, trip, block, unblock, reset, target (value 0–100%), close и open для выключателя ДГУ.")]
    public static string SimulatorCommand(string group,string action,double? value=null){
        lock(gatewayLock){
            if(gateway==null||gateway.HasExited)throw new McpException("Запустите модель через device_gateway");
            try{
                gateway.StandardInput.WriteLine(Json(new{simulationGroup=group,action,value}));
                return gateway.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(6)).GetAwaiter().GetResult()??throw new IOException();
            }catch{
                if(!gateway.HasExited)gateway.Kill();
                gateway.Dispose();gateway=null;
                throw new McpException("Нет ответа симулятора");
            }
        }
    }
    [McpServerTool(Name="wincc_logging_change",Destructive=true),Description("На остановленной копии edit/delete для kind alarm (alarmId), archive (archive), tag (archive,tag). fields содержит только изменяемые поля. Сначала получите planHash, повторите с expectedHash. Архив должен быть пустым для удаления.")]
    public static string LoggingChange(string project,string action,string kind,int alarmId=0,string archive="",string tag="",JsonElement? fields=null,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        return DesignerWorker(new{project,lab,sdk,bin=Bin,action,kind,alarmId,archive,tag,fields,expectedHash},"logging_ops.py").GetRawText();
    });
    [McpServerTool(Name="wincc_alarm_ack",Destructive=true),Description("Квитирование одного активного сообщения на работающей копии. Сначала просмотр, затем expectedHash=planHash для того же события. Повторный запрос после неизвестного результата только после проверки истории.")]
    public static string AlarmAck(string project,int alarmId,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=LabProject(project);
        int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        return DesignerWorker(new{project,lab,sdk,bin=Bin,action="ack",alarmId,expectedHash},"logging_ops.py").GetRawText();
    });
}
