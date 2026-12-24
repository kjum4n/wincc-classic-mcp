using System.ComponentModel;
using System.Text.Json;
using ModelContextProtocol;
using ModelContextProtocol.Server;
static partial class Classic {
    [McpServerTool(Name="wincc_picture_xml",Destructive=true),Description("Экспорт PDL или существующего FPT в XML с оригиналом и свойствами. action=export или import. При импорте file указывает XML из этой копии. Сначала без expectedHash, затем с planHash. screen — целевое имя.")]
    public static string PictureXml(string project,string screen,string action="export",string file="",string expectedHash="",int lcid=1033)=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var lab=DesignerProject(project);
        var source=GraphicPath(project,screen);
        if(action=="export")return DesignerWorker(new{project,lab,action,source,lcid},"picture_xml.py").GetRawText();
        if(action!="import"||!Path.IsPathFullyQualified(file)||file.StartsWith(@"\\")||file.IndexOf(':',2)>=0)throw new McpException("Нужен локальный XML");
        var stage=Path.Combine(lab,Guid.NewGuid().ToString("N")+Ext(screen));
        try{
            var spec=DesignerWorker(new{project,lab,source,file,stage,action},"picture_xml.py");
            var ops=spec.GetProperty("operations").EnumerateArray().ToArray();
            string before=File.Exists(source)?FileDigest(source):"NEW";
            var planHash=Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(Json(new{project,screen,before,spec}))));
            if(expectedHash!=""&&expectedHash!=planHash)throw new McpException("XML или цель изменились");
            var job=GraphicJob(project,screen,ops,expectedHash==""?"":before,"",lcid:spec.GetProperty("lcid").GetInt32(),snapshotFile:stage);
            return Json(new{planHash,count=ops.Length,result=JsonSerializer.Deserialize<JsonElement>(job)});
        }finally{File.Delete(stage);}
    });
    [McpServerTool(Name="wincc_project_library",Destructive=true),Description("Тексты, структурные теги и пользователи. request.action: languages, texts, text, newText, setText, runtimeText, session, users, structures, structure, instance, group, removeGroup, addUser, changePassword, removeUser. Пароли берутся из окружения процесса, не передавайте их в request. Изменения через preview и expectedHash=planHash.")]
    public static string ProjectLibrary(string project,JsonElement request,string expectedHash="")=>WithDesigner(()=>{
        project=Path.GetFullPath(project);
        var mode=request.GetProperty("action").GetString();
        var lab=mode is "runtimeText" or "session"?LabProject(project):DesignerProject(project);
        int sdk=SelectSdk(Product("dmclient.dll"),Product("PDLCSAPI.dll"));
        return DesignerWorker(new{project,lab,request,sdk,bin=Bin,expectedHash},"library_ops.py").GetRawText();
    });
}
