using System.ComponentModel;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;

static partial class Classic
{
    static string TagWork(string project,string mode,string workbook="",JsonElement? changes=null,string expectedHash="",string filter="",int offset=0){
        return WithDesigner(()=>{
            project=Path.GetFullPath(project);
            string lab=DesignerProject(project);
            int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
            if(sdk==0||offset<0||filter.Length>100)throw new McpException("Проверьте версию WinCC, смещение и фильтр");
            if(workbook!=""){
                if(!Path.IsPathFullyQualified(workbook)||workbook.StartsWith(@"\\")||Ext(workbook)!=".xlsx"||
                    new FileInfo(workbook).Attributes.HasFlag(FileAttributes.ReparsePoint)||new FileInfo(workbook).Length>8388608)
                    throw new McpException("Укажите локальный файл .xlsx до 8 МиБ");
            }
            if(changes!=null&&Json(changes).Length>2000000)throw new McpException("Большие пакеты передайте в Excel");
            return DesignerWorker(new{mode,project,lab,sdk,bin=Bin,workbook,changes,expectedHash,filter,offset},"tag_ops.py").GetRawText();
        });
    }
    [McpServerTool(Name="wincc_tag_catalog",ReadOnly=true),Description("Каналы, модули, соединения и теги из ODK на открытой копии при остановленном Runtime. По 100 тегов, filter ищет имя, группу, соединение или адрес.")]
    public static string TagCatalog(string project,string filter="",int offset=0)=>TagWork(project,"catalog",filter:filter,offset:offset);
    [McpServerTool(Name="wincc_tag_export"),Description("Сохранить настройки Tag Management в новой книге Excel рядом с копией проекта. Шаблон Modbus и внутренних тегов при template=true. Лист Inventory справочный.")]
    public static string TagExport(string project,bool template=false)=>TagWork(project,template?"template":"export");
    [McpServerTool(Name="wincc_tag_import",Destructive=true),Description("Импорт .xlsx по полному пути или changes с массивами Channels, Connections, S7, OPCDA, Tags. Сначала предпросмотр, затем повторить с expectedHash=planHash. Только копия и остановленный Runtime. Правила wincc_tag_help.")]
    public static string TagImport(string project,string workbook="",JsonElement? changes=null,string expectedHash=""){
        if((changes==null)==(workbook==""))throw new McpException("Нужен ровно один источник");
        return TagWork(project,"import",workbook,changes,expectedHash);
    }
    [McpServerTool(Name="wincc_tag_maintenance",Destructive=true),Description("На открытой остановленной копии удалить пользовательский тег (remove) или удалить пустое соединение Modbus, S7 или OPC DA (unlink). Ссылки не обновляются. Для применения укажите expectedHash из planHash предпросмотра.")]
    public static string TagMaintenance(string project,string action,string name,string expectedHash="")
        =>TagWork(project,"maintenance",changes:JsonSerializer.SerializeToElement(new{action,name}),expectedHash:expectedHash);
    [McpServerTool(Name="wincc_tag_help",ReadOnly=true),Description("Структура Excel и JSON, типы, адресация, ограничения и правила применения Tag Management.")]
    public static string TagHelp()=>File.ReadAllText(Path.Combine(AppContext.BaseDirectory,"tag_management.md"));
}
