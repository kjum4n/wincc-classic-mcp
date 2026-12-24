using System.ComponentModel;
using System.Diagnostics;
using System.Text;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic {
    static readonly object gatewayLock=new();
    static Process? gateway;
    [McpServerTool(Name="wincc_opc_probe",ReadOnly=true),Description("Разовое чтение OPC DA или UA по source с points. Без изменения проекта возвращает значения, качество и время источника.")]
    public static string OpcProbe(JsonElement source)=>DesignerWorker(new{probe=source},"device_io.py").GetRawText();
    [McpServerTool(Name="wincc_da_browse",ReadOnly=true),Description("Обзор ItemID локального OPC DA через OPC_FLAT. По 100 элементов. Укажите ProgID из wincc_device_local, разрядность и необязательный фильтр.")]
    public static string DaBrowse(string progId,int bits=32,string filter="",int offset=0){
        if(!System.Text.RegularExpressions.Regex.IsMatch(progId,@"\A[A-Za-z][A-Za-z0-9_.]{1,99}\z")||bits is not (32 or 64)||filter.Length>200||offset<0||offset>1000000)throw new McpException("Проверьте параметры DA");
        return DesignerWorker(new{progId,bits,filter,offset},"opc_client.py").GetRawText();
    }
    [McpServerTool(Name="wincc_device_profile",ReadOnly=true),Description("Синтетические карты comap-demo и comap-demo50. Пустой model перечисляет варианты. Доступны section telemetry, status, messages. Только для симулятора.")]
    public static string DeviceProfile(string model="",string prefix="",string section="")=>DesignerWorker(new{model,prefix,section},"device_views.py").GetRawText();
    [McpServerTool(Name="wincc_device_screen",Destructive=true),Description("Генерация нативного PDL из points карты устройств. До 10 строк на страницу. Пустой expectedHash возвращает план, NEW создаёт новый экран на открытой копии, имя файла укажите для каждой страницы отдельно.")]
    public static string DeviceScreen(string project,string screen,JsonElement[] points,string title,int page=1,string expectedHash=""){
        var plan=DesignerWorker(new{points,title,page},"device_views.py");
        if(expectedHash=="")return plan.GetRawText();
        if(expectedHash!="NEW")throw new McpException("Создание только нового PDL");
        return GraphicsEdit(project,screen,plan.GetProperty("operations").EnumerateArray().ToArray(),"NEW","",1049);
    }
    [McpServerTool(Name="wincc_device_command",Destructive=true),Description("Запись Modbus и OPC DA/UA только для разрешённых точек активного шлюза. Без token выдаёт просмотр. После согласования передайте тот же name, value и одноразовый token. При unknown проверьте устройство, не повторяйте автоматически.")]
    public static string DeviceCommand(string name,JsonElement value,string token=""){
        lock(gatewayLock){
            if(gateway==null || gateway.HasExited)throw new McpException("Шлюз не запущен");
            if(name.Length>32||token.Length>64||value.ValueKind is not (JsonValueKind.True or JsonValueKind.False or JsonValueKind.Number))throw new McpException("Проверьте команду");
            try{
                gateway.StandardInput.WriteLine(Json(new{name,value,token}));
                return gateway.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(9)).GetAwaiter().GetResult()??throw new IOException();
            }catch{
                if(!gateway.HasExited)gateway.Kill();
                gateway.Dispose();gateway=null;
                throw new McpException("Результат записи неизвестен. Проверьте оборудование до повтора.");
            }
        }
    }
    [McpServerTool(Name="wincc_device_map",ReadOnly=true),Description("Проверка и импорт локальной карты Modbus .xlsx/.csv или шаблона pump, fan, valve, conveyor, meter. Только подготовка точек без опроса. Параметры в wincc_tag_help.")]
    public static string DeviceMap(string prefix,string file="",string template="",string sheet="",string numbering="one",JsonElement? columns=null){
        if(file!="" && (!Path.IsPathFullyQualified(file)||file.StartsWith(@"\\")||Ext(file) is not (".xlsx" or ".csv")||new FileInfo(file).Attributes.HasFlag(FileAttributes.ReparsePoint)||new FileInfo(file).Length>4194304))
            throw new McpException("Нужна локальная карта CSV или Excel до 4 МиБ");
        return DesignerWorker(new{prefix,file,template,sheet,numbering,columns},"device_map.py").GetRawText();
    }
    [McpServerTool(Name="wincc_ua_browse",ReadOnly=true),Description("Чтение одного уровня дерева OPC UA. source содержит kind=ua, endpoint, для удалённого сервера identity и uri. По 100 элементов.")]
    public static string UaBrowse(JsonElement source,string node="ns=0;i=85",int offset=0)=>DesignerWorker(new{browseUA=source,node,offset},"device_io.py").GetRawText();
    [McpServerTool(Name="wincc_device_plan",ReadOnly=true),Description("Проверить профиль sources RTU/TCP/OPC DA/UA/S7 и получить changes для wincc_tag_import без подключения. Формат в wincc_tag_help.")]
    public static string DevicePlan(JsonElement profile){
        if(profile.ValueKind!=JsonValueKind.Object||profile.TryGetProperty("browseUA",out _)||profile.TryGetProperty("probe",out _))throw new McpException("Нужен профиль источников");
        return DesignerWorker(profile,"device_io.py").GetRawText();
    }
    [McpServerTool(Name="wincc_device_gateway"),Description("Локальный шлюз устройств, чтение по умолчанию. enableWrites=true в профиле разрешает команды для явно настроенных точек в текущем сеансе MCP. start с profile начинает реальный опрос, status показывает значения, возраст и ошибки, stop завершает опрос.")]
    public static string DeviceGateway(string action="status",JsonElement? profile=null){
        lock(gatewayLock){
            if(action is not ("start" or "status" or "stop"))throw new McpException("start/status/stop");
            if(gateway?.HasExited==true){gateway.Dispose();gateway=null;}
            if(action=="start"){
                if(gateway!=null||profile==null)throw new McpException("Нужны профиль и остановленный шлюз");
                DevicePlan(profile.Value);
                var dir=AppContext.BaseDirectory;
                var si=new ProcessStartInfo(File.ReadAllText(Path.Combine(dir,"python-path.txt")).Trim()){
                    WorkingDirectory=dir,CreateNoWindow=true,UseShellExecute=false,
                    RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
                    StandardInputEncoding=new UTF8Encoding(false),StandardOutputEncoding=Encoding.UTF8,StandardErrorEncoding=Encoding.UTF8,
                    ArgumentList={"-E","-P","-X","utf8",Path.Combine(dir,"device_io.py"),"--serve"}
                };
                gateway=Process.Start(si)!;
                gateway.BeginErrorReadLine();
            }
            if(gateway==null)return "{\"running\":false}";
            try{
                if(action=="stop"){
                    gateway.StandardInput.Close();
                    if(!gateway.WaitForExit(4000))gateway.Kill();
                    gateway.Dispose();gateway=null;
                    return "{\"running\":false}";
                }
                gateway.StandardInput.WriteLine(action=="start"?JsonSerializer.Serialize(profile):"status");
                return gateway.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(10)).GetAwaiter().GetResult()
                    ??throw new McpException("Шлюз завершился. Проверьте порт и зависимости.");
            }catch{
                if(gateway!=null && !gateway.HasExited)gateway.Kill();
                gateway?.Dispose();gateway=null;throw;
            }
        }
    }
}
